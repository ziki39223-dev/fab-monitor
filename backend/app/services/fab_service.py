"""Fab 动环服务：指标阈值评估、模拟采集、巡检 SOP 报告生成。"""
from __future__ import annotations

import asyncio
import logging
import random
import uuid
from collections import defaultdict
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    EnvMetric,
    FabAlarm,
    FabAsset,
    FabEquipment,
    FabWorkOrder,
    InspectionReport,
    LogEntry,
    ThresholdRule,
)

logger = logging.getLogger(__name__)

# 未闭环告警状态（去重范围）
OPEN_ALARM_STATUSES = ("ACTIVE", "ACKNOWLEDGED", "DISPATCHED")
OPEN_WORK_ORDER_STATUSES = ("OPEN", "IN_PROGRESS")

# 模拟动环设备目录：(device_code, metric, unit, 正常基线, 正常波动, 模拟越限值)
ENV_SIM_DEVICES: list[tuple[str, str, str, float, float, float]] = [
    ("TH-01", "temperature", "℃", 22.0, 0.8, 27.5),
    ("TH-01", "humidity", "%RH", 45.0, 2.0, 65.0),
    ("UPS-01", "load_percent", "%", 52.0, 4.0, 88.0),
    ("UPS-01", "battery_voltage", "V", 220.0, 1.5, 190.0),
    ("CRAC-01", "supply_temp", "℃", 18.0, 0.6, 25.5),
    ("CRAC-01", "return_temp", "℃", 25.0, 0.8, 32.0),
]

DEFAULT_THRESHOLD_RULES: list[dict] = [
    {"metric": "temperature", "label": "机房温度", "min_value": 18.0, "max_value": 26.0, "severity": "critical"},
    {"metric": "humidity", "label": "机房湿度", "min_value": 35.0, "max_value": 60.0, "severity": "warning"},
    {"metric": "load_percent", "label": "UPS 负载率", "min_value": None, "max_value": 80.0, "severity": "warning"},
    {"metric": "battery_voltage", "label": "UPS 电池电压", "min_value": 196.0, "max_value": None, "severity": "critical"},
    {"metric": "supply_temp", "label": "精密空调送风温度", "min_value": 16.0, "max_value": 24.0, "severity": "critical"},
    {"metric": "return_temp", "label": "精密空调回风温度", "min_value": None, "max_value": 30.0, "severity": "warning"},
]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def gen_no(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex[:8].upper()}"


async def evaluate_metric(
    db: AsyncSession, device_code: str, metric: str, value: float, unit: str = ""
) -> FabAlarm | None:
    """按阈值规则评估一个采样值；越限则生成告警（同设备同指标未闭环时去重）。"""
    rules = (
        await db.execute(
            select(ThresholdRule).where(
                ThresholdRule.metric == metric, ThresholdRule.enabled == True  # noqa: E712
            )
        )
    ).scalars().all()
    for rule in rules:
        too_low = rule.min_value is not None and value < rule.min_value
        too_high = rule.max_value is not None and value > rule.max_value
        if not (too_low or too_high):
            continue
        existing = (
            await db.execute(
                select(FabAlarm).where(
                    FabAlarm.device_code == device_code,
                    FabAlarm.metric == metric,
                    FabAlarm.status.in_(OPEN_ALARM_STATUSES),
                )
            )
        ).scalars().first()
        if existing is not None:
            return None
        label = rule.label or metric
        bounds = f"[{rule.min_value if rule.min_value is not None else '-∞'}, {rule.max_value if rule.max_value is not None else '+∞'}]"
        alarm = FabAlarm(
            alarm_no=gen_no("ALM"),
            device_code=device_code,
            metric=metric,
            title=f"{device_code} {label}越限",
            message=(
                f"设备 {device_code} 指标 {label}({metric}) 当前值 {value}{unit}，"
                f"超出阈值 {bounds}{unit}（规则等级 {rule.severity}）"
            ),
            value=value,
            threshold_min=rule.min_value,
            threshold_max=rule.max_value,
            severity=rule.severity,
            status="ACTIVE",
        )
        db.add(alarm)
        db.add(
            LogEntry(
                level="ERROR" if rule.severity == "critical" else "WARN",
                message=alarm.message,
                source="fab-metric",
            )
        )
        await db.flush()
        return alarm
    return None


async def ingest_metric(
    db: AsyncSession,
    device_code: str,
    metric: str,
    value: float,
    unit: str = "",
) -> tuple[EnvMetric, FabAlarm | None]:
    record = EnvMetric(device_code=device_code, metric=metric, value=value, unit=unit)
    db.add(record)
    alarm = await evaluate_metric(db, device_code, metric, value, unit)
    await db.flush()
    await db.refresh(record)
    if alarm is not None:
        await db.refresh(alarm)
    return record, alarm


async def simulate_metrics(
    db: AsyncSession, inject_breach: bool = False
) -> list[dict]:
    """生成一轮模拟动环采样并评估阈值。inject_breach=True 时让首个设备越限。"""
    results: list[dict] = []
    for idx, (device_code, metric, unit, base, jitter, breach_value) in enumerate(ENV_SIM_DEVICES):
        if inject_breach and idx == 0:
            value = breach_value
        else:
            value = round(random.uniform(base - jitter, base + jitter), 2)
        record, alarm = await ingest_metric(db, device_code, metric, value, unit)
        results.append(
            {
                "device_code": device_code,
                "metric": metric,
                "value": value,
                "unit": unit,
                "collected_at": record.collected_at.isoformat(),
                "alarm_id": alarm.id if alarm else None,
                "alarm_no": alarm.alarm_no if alarm else None,
            }
        )
    return results


async def build_inspection_report(
    db: AsyncSession, inspector: str, shift: str, title: str | None = None
) -> InspectionReport:
    """基于当前设备状态、动环指标、未闭环告警与 CMDB 生成巡检 SOP 报告（Markdown）。"""
    ts = now_utc()
    report_no = gen_no("RPT")
    equipment = (
        await db.execute(select(FabEquipment).order_by(FabEquipment.equipment_code))
    ).scalars().all()
    open_alarms = (
        await db.execute(
            select(FabAlarm)
            .where(FabAlarm.status.in_(OPEN_ALARM_STATUSES))
            .order_by(FabAlarm.created_at.desc())
        )
    ).scalars().all()
    open_orders = (
        await db.execute(
            select(FabWorkOrder).where(FabWorkOrder.status.in_(OPEN_WORK_ORDER_STATUSES))
        )
    ).scalars().all()
    assets = (await db.execute(select(FabAsset))).scalars().all()
    recent_metrics = (
        await db.execute(
            select(EnvMetric).order_by(EnvMetric.collected_at.desc(), EnvMetric.id.desc()).limit(300)
        )
    ).scalars().all()

    # 每个 (device_code, metric) 取最新值
    latest: dict[tuple[str, str], EnvMetric] = {}
    for m in recent_metrics:
        key = (m.device_code, m.metric)
        if key not in latest:
            latest[key] = m

    rules = (await db.execute(select(ThresholdRule))).scalars().all()
    rule_by_metric: dict[str, ThresholdRule] = {r.metric: r for r in rules}

    state_counts: dict[str, int] = defaultdict(int)
    for eq in equipment:
        state_counts[eq.state] += 1

    lines: list[str] = []
    lines.append(f"# {title or f'厂务动环与设备巡检 SOP 报告 {ts:%Y-%m-%d}'}")
    lines.append("")
    lines.append(f"- 报告编号：{report_no}")
    lines.append(f"- 班次：{shift}")
    lines.append(f"- 巡检人：{inspector}")
    lines.append(f"- 生成时间：{ts.isoformat(timespec='seconds')}")
    lines.append("")
    lines.append("## 1. 设备状态巡检（RUN / IDLE / DOWN / PM）")
    lines.append("")
    lines.append("| 设备编号 | 名称 | 类型 | 区域 | 状态 | 最近状态变更 |")
    lines.append("|---|---|---|---|---|---|")
    for eq in equipment:
        flag = "**异常**" if eq.state == "DOWN" else ("保养" if eq.state == "PM" else "")
        lines.append(
            f"| {eq.equipment_code} | {eq.name} | {eq.equipment_type} | {eq.area} | "
            f"{eq.state} {flag} | {eq.last_state_change.isoformat(timespec='seconds')} |"
        )
    if not equipment:
        lines.append("| - | 暂无设备台账 | - | - | - | - |")
    lines.append("")
    lines.append("## 2. 动环指标巡检（温湿度 / UPS / 精密空调）")
    lines.append("")
    lines.append("| 设备 | 指标 | 最新值 | 采集时间 | 阈值判定 |")
    lines.append("|---|---|---|---|---|")
    for (device_code, metric), m in sorted(latest.items()):
        rule = rule_by_metric.get(metric)
        verdict = "正常"
        if rule is not None:
            if rule.min_value is not None and m.value < rule.min_value:
                verdict = "**偏低越限**"
            elif rule.max_value is not None and m.value > rule.max_value:
                verdict = "**偏高越限**"
        lines.append(
            f"| {device_code} | {metric} | {m.value}{m.unit} | "
            f"{m.collected_at.isoformat(timespec='seconds')} | {verdict} |"
        )
    if not latest:
        lines.append("| - | 暂无动环采样 | - | - | - |")
    lines.append("")
    lines.append("## 3. 未闭环告警与派单工单")
    lines.append("")
    if open_alarms:
        lines.append("| 告警编号 | 设备 | 标题 | 级别 | 状态 |")
        lines.append("|---|---|---|---|---|")
        for a in open_alarms:
            lines.append(
                f"| {a.alarm_no} | {a.device_code} | {a.title} | {a.severity} | {a.status} |"
            )
    else:
        lines.append("- 当前无未闭环告警。")
    lines.append("")
    lines.append(f"- 进行中工单数：{len(open_orders)}")
    lines.append("")
    lines.append("## 4. CMDB 资产概况")
    lines.append("")
    asset_counts: dict[str, int] = defaultdict(int)
    for asset in assets:
        asset_counts[asset.asset_type] += 1
    lines.append(f"- 资产总数：{len(assets)}")
    for asset_type, count in sorted(asset_counts.items()):
        lines.append(f"- {asset_type}：{count}")
    lines.append("")
    lines.append("## 5. 巡检发现与处理建议")
    lines.append("")
    down_eq = [e.equipment_code for e in equipment if e.state == "DOWN"]
    pm_eq = [e.equipment_code for e in equipment if e.state == "PM"]
    if down_eq:
        lines.append(f"- [紧急] 设备 DOWN：{', '.join(down_eq)}，请立即按故障处理手册排查并推进放行。")
    if pm_eq:
        lines.append(f"- [计划] 设备 PM 保养中：{', '.join(pm_eq)}，确认保养完成时间并更新状态。")
    if open_alarms:
        critical = [a.alarm_no for a in open_alarms if a.severity == "critical"]
        if critical:
            lines.append(f"- [紧急] 未闭环严重告警 {len(critical)} 条：{', '.join(critical)}。")
        lines.append(f"- 未闭环告警共 {len(open_alarms)} 条，请按「确认→派单→解决→复盘」流程闭环。")
    if not down_eq and not open_alarms:
        lines.append("- 设备状态与动环指标均在正常范围，无紧急事项。")
    lines.append("")
    lines.append("## 6. 结论与签字")
    lines.append("")
    lines.append(f"- 巡检结论：{'存在异常项，需跟踪闭环' if (down_eq or open_alarms) else '巡检正常'}")
    lines.append(f"- 巡检人签字：{inspector}    审核：__________")
    lines.append("")

    summary = (
        f"设备 {len(equipment)} 台（DOWN {len(down_eq)} / PM {len(pm_eq)}），"
        f"未闭环告警 {len(open_alarms)} 条，进行中工单 {len(open_orders)} 张，"
        f"资产 {len(assets)} 项，动环采样点 {len(latest)} 个。"
    )
    report = InspectionReport(
        report_no=report_no,
        title=title or f"厂务动环与设备巡检 SOP 报告 {ts:%Y-%m-%d}",
        shift=shift,
        inspector=inspector,
        summary=summary,
        content="\n".join(lines),
        created_at=ts,
    )
    db.add(report)
    await db.flush()
    await db.refresh(report)
    return report


class FabSimulator:
    """后台定时生成模拟动环采样（模拟数据源，非真实硬件采集）。"""

    def __init__(self, interval: float) -> None:
        self.interval = interval
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        if self.interval <= 0:
            return
        self._task = asyncio.create_task(self._run(), name="fab-simulator")

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            try:
                await self._task
            except (asyncio.CancelledError, Exception):
                pass
            self._task = None

    async def _run(self) -> None:
        from app.core.database import async_session

        try:
            while True:
                await asyncio.sleep(self.interval)
                try:
                    async with async_session() as session:
                        await simulate_metrics(session)
                        await session.commit()
                except Exception:
                    logger.exception("Fab 模拟采集失败")
        except asyncio.CancelledError:
            raise
