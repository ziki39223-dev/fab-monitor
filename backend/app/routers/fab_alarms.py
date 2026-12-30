"""厂务告警闭环与派单工单路由。

告警状态机：ACTIVE -> ACKNOWLEDGED -> DISPATCHED -> RESOLVED -> REVIEWED
派单时自动创建工单；工单状态 OPEN -> IN_PROGRESS -> DONE。
"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.models.models import FabAlarm, FabNotification, FabWorkOrder
from app.schemas.fab_schemas import (
    AlarmAckRequest,
    AlarmDispatchRequest,
    AlarmResolveRequest,
    AlarmReviewRequest,
    FabAlarmResponse,
    FabNotificationResponse,
    WorkOrderResponse,
    WorkOrderUpdate,
)
from app.services.fab_service import gen_no, scan_sla_overdue

router = APIRouter(prefix="/fab", tags=["fab-alarms"])

WORK_ORDER_FLOW = {"OPEN": {"IN_PROGRESS"}, "IN_PROGRESS": {"DONE"}, "DONE": set()}


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _get_alarm(db: AsyncSession, alarm_id: int) -> FabAlarm:
    alarm = await db.get(FabAlarm, alarm_id)
    if alarm is None:
        raise HTTPException(status_code=404, detail="告警不存在")
    return alarm


# ── SLA 自动升级与通知记录 ────────────────────────────────
@router.post("/alarms/sla/scan")
async def scan_sla_alarms(db: AsyncSession = Depends(get_db)):
    """扫描超过确认 SLA 仍未确认的 ACTIVE 告警：升级为 critical、写日志并发送通知。"""
    escalated = await scan_sla_overdue(db)
    return {
        "scanned_at": _now().isoformat(),
        "sla_minutes": settings.FAB_ACK_SLA_MINUTES,
        "count": len(escalated),
        "escalated": escalated,
    }


@router.get("/notifications", response_model=list[FabNotificationResponse])
async def list_notifications(
    alarm_id: int | None = None,
    status: str | None = None,
    limit: int = Query(100, ge=1, le=500),
    db: AsyncSession = Depends(get_db),
):
    query = select(FabNotification).order_by(
        FabNotification.created_at.desc(), FabNotification.id.desc()
    )
    if alarm_id is not None:
        query = query.where(FabNotification.alarm_id == alarm_id)
    if status:
        query = query.where(FabNotification.status == status)
    return (await db.execute(query.limit(limit))).scalars().all()


@router.get("/alarms", response_model=list[FabAlarmResponse])
async def list_alarms(
    status: str | None = None,
    severity: str | None = None,
    device_code: str | None = None,
    limit: int = 200,
    db: AsyncSession = Depends(get_db),
):
    query = select(FabAlarm).order_by(FabAlarm.created_at.desc(), FabAlarm.id.desc())
    if status:
        query = query.where(FabAlarm.status == status)
    if severity:
        query = query.where(FabAlarm.severity == severity)
    if device_code:
        query = query.where(FabAlarm.device_code == device_code)
    query = query.limit(limit)
    return (await db.execute(query)).scalars().all()


@router.post("/alarms/{alarm_id}/ack", response_model=FabAlarmResponse)
async def ack_alarm(
    alarm_id: int,
    payload: AlarmAckRequest | None = None,
    db: AsyncSession = Depends(get_db),
):
    alarm = await _get_alarm(db, alarm_id)
    if alarm.status != "ACTIVE":
        raise HTTPException(status_code=409, detail=f"当前状态 {alarm.status} 不可确认")
    alarm.status = "ACKNOWLEDGED"
    alarm.acknowledged_by = payload.operator if payload else "运维值班"
    alarm.acknowledged_at = _now()
    await db.flush()
    await db.refresh(alarm)
    return alarm


@router.post("/alarms/{alarm_id}/dispatch", response_model=FabAlarmResponse)
async def dispatch_alarm(
    alarm_id: int,
    payload: AlarmDispatchRequest,
    db: AsyncSession = Depends(get_db),
):
    alarm = await _get_alarm(db, alarm_id)
    if alarm.status != "ACKNOWLEDGED":
        raise HTTPException(status_code=409, detail=f"当前状态 {alarm.status} 不可派单，请先确认告警")
    work_order = FabWorkOrder(
        order_no=gen_no("WO"),
        alarm_id=alarm.id,
        title=payload.title or f"处理告警：{alarm.title}",
        device_code=alarm.device_code,
        assignee=payload.assignee,
        priority=payload.priority,
        status="OPEN",
        description=payload.description or alarm.message,
    )
    db.add(work_order)
    await db.flush()
    alarm.status = "DISPATCHED"
    alarm.dispatched_to = payload.assignee
    alarm.dispatched_at = _now()
    alarm.work_order_id = work_order.id
    await db.flush()
    await db.refresh(alarm)
    return alarm


@router.post("/alarms/{alarm_id}/resolve", response_model=FabAlarmResponse)
async def resolve_alarm(
    alarm_id: int,
    payload: AlarmResolveRequest,
    db: AsyncSession = Depends(get_db),
):
    alarm = await _get_alarm(db, alarm_id)
    if alarm.status != "DISPATCHED":
        raise HTTPException(status_code=409, detail=f"当前状态 {alarm.status} 不可解决，请先派单")
    now = _now()
    alarm.status = "RESOLVED"
    alarm.resolution = payload.resolution
    alarm.resolved_by = payload.operator
    alarm.resolved_at = now
    if alarm.work_order_id is not None:
        work_order = await db.get(FabWorkOrder, alarm.work_order_id)
        if work_order is not None and work_order.status != "DONE":
            work_order.status = "DONE"
            work_order.resolution = payload.resolution
            work_order.closed_at = now
    await db.flush()
    await db.refresh(alarm)
    return alarm


@router.post("/alarms/{alarm_id}/review", response_model=FabAlarmResponse)
async def review_alarm(
    alarm_id: int,
    payload: AlarmReviewRequest,
    db: AsyncSession = Depends(get_db),
):
    """复盘归档（闭环最后一步）。"""
    alarm = await _get_alarm(db, alarm_id)
    if alarm.status != "RESOLVED":
        raise HTTPException(status_code=409, detail=f"当前状态 {alarm.status} 不可复盘，请先解决告警")
    alarm.status = "REVIEWED"
    alarm.reviewed_by = payload.reviewer
    alarm.review_note = payload.review_note
    alarm.reviewed_at = _now()
    await db.flush()
    await db.refresh(alarm)
    return alarm


# ── Work orders ──────────────────────────────────────────
@router.get("/work-orders", response_model=list[WorkOrderResponse])
async def list_work_orders(
    status: str | None = None,
    assignee: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    query = select(FabWorkOrder).order_by(FabWorkOrder.created_at.desc(), FabWorkOrder.id.desc())
    if status:
        query = query.where(FabWorkOrder.status == status)
    if assignee:
        query = query.where(FabWorkOrder.assignee == assignee)
    return (await db.execute(query)).scalars().all()


@router.patch("/work-orders/{order_id}", response_model=WorkOrderResponse)
async def update_work_order(
    order_id: int, payload: WorkOrderUpdate, db: AsyncSession = Depends(get_db)
):
    work_order = await db.get(FabWorkOrder, order_id)
    if work_order is None:
        raise HTTPException(status_code=404, detail="工单不存在")
    if payload.status == work_order.status:
        return work_order
    if payload.status not in WORK_ORDER_FLOW.get(work_order.status, set()):
        raise HTTPException(
            status_code=409,
            detail=f"工单状态不允许从 {work_order.status} 变更为 {payload.status}",
        )
    work_order.status = payload.status
    if payload.resolution:
        work_order.resolution = payload.resolution
    if payload.status == "DONE":
        work_order.closed_at = _now()
    await db.flush()
    await db.refresh(work_order)
    return work_order
