"""Fab 设备状态、动环指标与阈值规则路由。"""
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.models import EnvMetric, FabAlarm, FabEquipment, LogEntry, ThresholdRule
from app.schemas.fab_schemas import (
    EquipmentCreate,
    EquipmentResponse,
    EquipmentStateUpdate,
    MetricIngest,
    MetricResponse,
    SimulateMetricsRequest,
    ThresholdRuleCreate,
    ThresholdRuleResponse,
)
from app.services.fab_notify import notify_alarm
from app.services.fab_service import build_metric_trend, gen_no, simulate_metrics

router = APIRouter(prefix="/fab", tags=["fab-equipment"])


async def _build_alarm_response(alarm: FabAlarm) -> dict:
    from app.schemas.fab_schemas import FabAlarmResponse

    return FabAlarmResponse.model_validate(alarm).model_dump(mode="json")


# ── Equipment ────────────────────────────────────────────
@router.get("/equipment", response_model=list[EquipmentResponse])
async def list_equipment(
    state: str | None = None,
    area: str | None = None,
    db: AsyncSession = Depends(get_db),
):
    query = select(FabEquipment).order_by(FabEquipment.equipment_code)
    if state:
        query = query.where(FabEquipment.state == state)
    if area:
        query = query.where(FabEquipment.area == area)
    return (await db.execute(query)).scalars().all()


@router.post("/equipment", response_model=EquipmentResponse, status_code=201)
async def create_equipment(data: EquipmentCreate, db: AsyncSession = Depends(get_db)):
    dup = await db.execute(
        select(FabEquipment).where(FabEquipment.equipment_code == data.equipment_code)
    )
    if dup.scalars().first() is not None:
        raise HTTPException(status_code=409, detail=f"设备编号 {data.equipment_code} 已存在")
    equipment = FabEquipment(**data.model_dump())
    db.add(equipment)
    await db.flush()
    await db.refresh(equipment)
    return equipment


@router.patch("/equipment/{equipment_id}/state", response_model=EquipmentResponse)
async def change_equipment_state(
    equipment_id: int, data: EquipmentStateUpdate, db: AsyncSession = Depends(get_db)
):
    equipment = await db.get(FabEquipment, equipment_id)
    if equipment is None:
        raise HTTPException(status_code=404, detail="设备不存在")
    if equipment.state == data.state:
        return equipment
    previous = equipment.state
    equipment.state = data.state
    equipment.last_state_change = datetime.now(timezone.utc)
    db.add(
        LogEntry(
            level="WARN" if data.state == "DOWN" else "INFO",
            message=f"设备 {equipment.equipment_code} 状态变更 {previous} -> {data.state}",
            source="fab-equipment",
        )
    )
    if data.state == "DOWN":
        alarm = FabAlarm(
            alarm_no=gen_no("ALM"),
            device_code=equipment.equipment_code,
            metric="equipment_state",
            title=f"设备 {equipment.equipment_code} 宕机（DOWN）",
            message=f"设备 {equipment.equipment_code}（{equipment.name}）状态由 {previous} 变为 DOWN，请立即排查。",
            severity="critical",
            status="ACTIVE",
        )
        db.add(alarm)
        await db.flush()
        await notify_alarm(db, alarm, "ALARM_CREATED")
    await db.flush()
    await db.refresh(equipment)
    return equipment


@router.delete("/equipment/{equipment_id}", status_code=204)
async def delete_equipment(equipment_id: int, db: AsyncSession = Depends(get_db)):
    equipment = await db.get(FabEquipment, equipment_id)
    if equipment is None:
        raise HTTPException(status_code=404, detail="设备不存在")
    await db.delete(equipment)
    await db.flush()


# ── Metrics ──────────────────────────────────────────────
@router.get("/metrics", response_model=list[MetricResponse])
async def list_metrics(
    device_code: str | None = None,
    metric: str | None = None,
    limit: int = Query(100, ge=1, le=1000),
    db: AsyncSession = Depends(get_db),
):
    query = select(EnvMetric).order_by(EnvMetric.collected_at.desc(), EnvMetric.id.desc())
    if device_code:
        query = query.where(EnvMetric.device_code == device_code)
    if metric:
        query = query.where(EnvMetric.metric == metric)
    query = query.limit(limit)
    return (await db.execute(query)).scalars().all()


@router.post("/metrics", status_code=201)
async def ingest_metric_api(data: MetricIngest, db: AsyncSession = Depends(get_db)):
    from app.services.fab_service import ingest_metric

    record, alarm = await ingest_metric(db, data.device_code, data.metric, data.value, data.unit)
    return {
        "metric": MetricResponse.model_validate(record).model_dump(mode="json"),
        "alarm": await _build_alarm_response(alarm) if alarm is not None else None,
    }


@router.get("/metrics/trend")
async def metric_trend(
    device_code: str | None = None,
    metric: str | None = None,
    hours: int = Query(24, ge=1, le=168),
    bucket: str = Query("hour", description="5min / 15min / hour"),
    db: AsyncSession = Depends(get_db),
):
    """动环指标趋势聚合：按时间分桶返回 avg/min/max/count 与阈值线。"""
    try:
        return await build_metric_trend(
            db, device_code=device_code, metric=metric, hours=hours, bucket=bucket
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))


# ── Thresholds ───────────────────────────────────────────
@router.get("/thresholds", response_model=list[ThresholdRuleResponse])
async def list_thresholds(db: AsyncSession = Depends(get_db)):
    return (await db.execute(select(ThresholdRule).order_by(ThresholdRule.id))).scalars().all()


@router.post("/thresholds", response_model=ThresholdRuleResponse, status_code=201)
async def create_threshold(data: ThresholdRuleCreate, db: AsyncSession = Depends(get_db)):
    if data.min_value is None and data.max_value is None:
        raise HTTPException(status_code=422, detail="min_value 与 max_value 至少提供一个")
    if (
        data.min_value is not None
        and data.max_value is not None
        and data.min_value >= data.max_value
    ):
        raise HTTPException(status_code=422, detail="min_value 必须小于 max_value")
    rule = ThresholdRule(**data.model_dump())
    db.add(rule)
    await db.flush()
    await db.refresh(rule)
    return rule


@router.delete("/thresholds/{rule_id}", status_code=204)
async def delete_threshold(rule_id: int, db: AsyncSession = Depends(get_db)):
    rule = await db.get(ThresholdRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="阈值规则不存在")
    await db.delete(rule)
    await db.flush()


# ── Simulation ───────────────────────────────────────────
@router.post("/simulate/metrics")
async def simulate_metrics_api(
    payload: SimulateMetricsRequest | None = None, db: AsyncSession = Depends(get_db)
):
    """触发一轮模拟动环采样（inject_breach=true 时强制首项越限，用于演示告警）。"""
    payload = payload or SimulateMetricsRequest()
    results = await simulate_metrics(db, inject_breach=payload.inject_breach)
    return {"simulated": True, "count": len(results), "readings": results}
