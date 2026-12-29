"""巡检 SOP 报告与厂务总览路由。"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.models import (
    EnvMetric,
    FabAlarm,
    FabAsset,
    FabEquipment,
    FabWorkOrder,
    InspectionReport,
)
from app.schemas.fab_schemas import (
    FabOverview,
    InspectionGenerateRequest,
    InspectionResponse,
    MetricResponse,
)
from app.services.fab_service import (
    OPEN_ALARM_STATUSES,
    OPEN_WORK_ORDER_STATUSES,
    build_inspection_report,
)

router = APIRouter(prefix="/fab", tags=["fab-inspections"])


@router.get("/overview", response_model=FabOverview)
async def overview(db: AsyncSession = Depends(get_db)):
    equipment_total = (
        await db.execute(select(func.count(FabEquipment.id)))
    ).scalar_one()
    state_rows = (
        await db.execute(
            select(FabEquipment.state, func.count(FabEquipment.id)).group_by(FabEquipment.state)
        )
    ).all()
    equipment_states = {state: count for state, count in state_rows}

    open_alarms = (
        await db.execute(
            select(func.count(FabAlarm.id)).where(FabAlarm.status.in_(OPEN_ALARM_STATUSES))
        )
    ).scalar_one()
    critical_open = (
        await db.execute(
            select(func.count(FabAlarm.id)).where(
                FabAlarm.status.in_(OPEN_ALARM_STATUSES), FabAlarm.severity == "critical"
            )
        )
    ).scalar_one()
    open_orders = (
        await db.execute(
            select(func.count(FabWorkOrder.id)).where(
                FabWorkOrder.status.in_(OPEN_WORK_ORDER_STATUSES)
            )
        )
    ).scalar_one()
    asset_total = (await db.execute(select(func.count(FabAsset.id)))).scalar_one()
    asset_rows = (
        await db.execute(
            select(FabAsset.asset_type, func.count(FabAsset.id)).group_by(FabAsset.asset_type)
        )
    ).all()
    assets_by_type = {asset_type: count for asset_type, count in asset_rows}

    recent_metrics = (
        await db.execute(
            select(EnvMetric).order_by(EnvMetric.collected_at.desc(), EnvMetric.id.desc()).limit(200)
        )
    ).scalars().all()
    latest: dict[tuple[str, str], EnvMetric] = {}
    for m in recent_metrics:
        latest.setdefault((m.device_code, m.metric), m)
    latest_metrics = [
        MetricResponse.model_validate(m) for _, m in sorted(latest.items())
    ]

    last_report = (
        await db.execute(
            select(InspectionReport).order_by(InspectionReport.created_at.desc(), InspectionReport.id.desc()).limit(1)
        )
    ).scalars().first()

    return FabOverview(
        equipment_total=equipment_total,
        equipment_states={
            "RUN": equipment_states.get("RUN", 0),
            "IDLE": equipment_states.get("IDLE", 0),
            "DOWN": equipment_states.get("DOWN", 0),
            "PM": equipment_states.get("PM", 0),
        },
        open_alarms=open_alarms,
        critical_open_alarms=critical_open,
        open_work_orders=open_orders,
        asset_total=asset_total,
        assets_by_type=assets_by_type,
        latest_metrics=latest_metrics,
        last_report=InspectionResponse.model_validate(last_report) if last_report else None,
    )


@router.post("/inspections/generate", response_model=InspectionResponse, status_code=201)
async def generate_inspection(
    payload: InspectionGenerateRequest | None = None, db: AsyncSession = Depends(get_db)
):
    payload = payload or InspectionGenerateRequest()
    report = await build_inspection_report(
        db, inspector=payload.inspector, shift=payload.shift, title=payload.title
    )
    return report


@router.get("/inspections", response_model=list[InspectionResponse])
async def list_inspections(limit: int = 50, db: AsyncSession = Depends(get_db)):
    query = (
        select(InspectionReport)
        .order_by(InspectionReport.created_at.desc(), InspectionReport.id.desc())
        .limit(limit)
    )
    return (await db.execute(query)).scalars().all()


@router.get("/inspections/{report_id}", response_model=InspectionResponse)
async def get_inspection(report_id: int, db: AsyncSession = Depends(get_db)):
    report = await db.get(InspectionReport, report_id)
    if report is None:
        raise HTTPException(status_code=404, detail="巡检报告不存在")
    return report
