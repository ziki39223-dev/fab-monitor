"""Pydantic schemas for Fab facility monitoring (fab-monitor branch)."""
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

EquipmentState = Literal["RUN", "IDLE", "DOWN", "PM"]
AlarmStatus = Literal["ACTIVE", "ACKNOWLEDGED", "DISPATCHED", "RESOLVED", "REVIEWED"]
WorkOrderStatus = Literal["OPEN", "IN_PROGRESS", "DONE"]
AssetStatus = Literal["IN_USE", "IDLE", "MAINTENANCE", "RETIRED"]


# ── Equipment ────────────────────────────────────────────
class EquipmentCreate(BaseModel):
    equipment_code: str
    name: str
    equipment_type: str = "ETCH"
    area: str = "FAB1"
    state: EquipmentState = "IDLE"
    vendor: str | None = None
    model: str | None = None


class EquipmentStateUpdate(BaseModel):
    state: EquipmentState


class EquipmentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    equipment_code: str
    name: str
    equipment_type: str
    area: str
    state: str
    vendor: str | None
    model: str | None
    last_state_change: datetime
    created_at: datetime


# ── Metrics & thresholds ─────────────────────────────────
class MetricIngest(BaseModel):
    device_code: str
    metric: str
    value: float
    unit: str = ""


class MetricResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    device_code: str
    metric: str
    value: float
    unit: str
    collected_at: datetime


class ThresholdRuleCreate(BaseModel):
    metric: str
    label: str = ""
    min_value: float | None = None
    max_value: float | None = None
    severity: Literal["warning", "critical"] = "warning"
    enabled: bool = True


class ThresholdRuleResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    metric: str
    label: str
    min_value: float | None
    max_value: float | None
    severity: str
    enabled: bool
    created_at: datetime


class SimulateMetricsRequest(BaseModel):
    inject_breach: bool = False


# ── Alarms / work orders ─────────────────────────────────
class AlarmAckRequest(BaseModel):
    operator: str = "运维值班"


class AlarmDispatchRequest(BaseModel):
    assignee: str
    priority: Literal["LOW", "MEDIUM", "HIGH"] = "MEDIUM"
    title: str | None = None
    description: str | None = None


class AlarmResolveRequest(BaseModel):
    resolution: str
    operator: str = "运维值班"


class AlarmReviewRequest(BaseModel):
    review_note: str
    reviewer: str = "运维主管"


class FabAlarmResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    alarm_no: str
    device_code: str
    metric: str
    title: str
    message: str
    value: float | None
    threshold_min: float | None
    threshold_max: float | None
    severity: str
    status: str
    escalated: bool = False
    escalated_at: datetime | None = None
    acknowledged_by: str | None
    acknowledged_at: datetime | None
    dispatched_to: str | None
    dispatched_at: datetime | None
    work_order_id: int | None
    resolution: str | None
    resolved_by: str | None
    resolved_at: datetime | None
    reviewed_by: str | None
    review_note: str | None
    reviewed_at: datetime | None
    created_at: datetime


class FabNotificationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    alarm_id: int | None
    alarm_no: str | None
    event_type: str
    channel: str
    target: str | None
    payload: str
    status: str
    attempts: int
    response_code: int | None
    error: str | None
    created_at: datetime


class WorkOrderUpdate(BaseModel):
    status: WorkOrderStatus
    resolution: str | None = None


class WorkOrderResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    order_no: str
    alarm_id: int | None
    title: str
    device_code: str | None
    assignee: str
    priority: str
    status: str
    description: str | None
    resolution: str | None
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None


# ── CMDB assets ──────────────────────────────────────────
class AssetCreate(BaseModel):
    asset_code: str
    name: str
    asset_type: Literal["EQUIPMENT", "SERVER", "NETWORK", "ENV"] = "EQUIPMENT"
    vendor: str | None = None
    model: str | None = None
    location: str | None = None
    owner: str | None = None
    ip_address: str | None = None
    status: AssetStatus = "IN_USE"
    purchase_date: str | None = None
    remark: str | None = None


class AssetUpdate(BaseModel):
    name: str | None = None
    asset_type: Literal["EQUIPMENT", "SERVER", "NETWORK", "ENV"] | None = None
    vendor: str | None = None
    model: str | None = None
    location: str | None = None
    owner: str | None = None
    ip_address: str | None = None
    status: AssetStatus | None = None
    purchase_date: str | None = None
    remark: str | None = None


class AssetResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    asset_code: str
    name: str
    asset_type: str
    vendor: str | None
    model: str | None
    location: str | None
    owner: str | None
    ip_address: str | None
    status: str
    purchase_date: str | None
    remark: str | None
    created_at: datetime
    updated_at: datetime


# ── Inspection SOP reports ───────────────────────────────
class InspectionGenerateRequest(BaseModel):
    inspector: str = "运维值班"
    shift: str = "白班"
    title: str | None = None


class InspectionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    report_no: str
    title: str
    shift: str
    inspector: str
    summary: str
    content: str
    created_at: datetime


class FabOverview(BaseModel):
    equipment_total: int
    equipment_states: dict[str, int]
    open_alarms: int
    critical_open_alarms: int
    open_work_orders: int
    asset_total: int
    assets_by_type: dict[str, int]
    latest_metrics: list[MetricResponse] = Field(default_factory=list)
    last_report: InspectionResponse | None = None
