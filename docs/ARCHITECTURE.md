# devflow（fab-monitor 分支）厂务动环与设备监控 — 架构设计

> 本分支在 DevFlow（FastAPI + Next.js 14）通用 DevOps 骨架之上，扩展 Fab 厂务动环与设备状态监控能力。
> 动环指标来自模拟数据源（`ENV_SIM_DEVICES`），不接入真实厂务系统 / PLC / SCADA。

## 1. 改造范围

| 能力 | 实现位置 | 说明 |
|---|---|---|
| 设备状态 RUN / IDLE / DOWN / PM | `backend/app/models/models.py::FabEquipment`、`routers/fab_equipment.py` | 状态切 DOWN 自动生成 `equipment_state` critical 告警并写日志 |
| 动环指标（温湿度 / UPS / 精密空调） | `EnvMetric`、`services/fab_service.py::ENV_SIM_DEVICES` | 支持手工上报、后台模拟（`FAB_SIM_INTERVAL`，默认 15s，0 关闭）、接口触发模拟 |
| 阈值告警 | `ThresholdRule`、`services/fab_service.py::evaluate_metric` | 同设备同指标存在未闭环告警时去重，不重复建单 |
| 告警闭环 | `FabAlarm`、`routers/fab_alarms.py` | `ACTIVE→ACKNOWLEDGED→DISPATCHED→RESOLVED→REVIEWED` 严格流转 |
| 派单工单 | `FabWorkOrder` | 派单自动建单，告警解决联动关单；工单 `OPEN→IN_PROGRESS→DONE` |
| CMDB 资产台账 | `FabAsset`、`routers/fab_assets.py` | 资产编号唯一；类型 EQUIPMENT/SERVER/NETWORK/ENV |
| 巡检 SOP 报告 | `InspectionReport`、`services/fab_service.py::build_inspection_report` | 自动汇总设备状态/动环指标/未闭环告警/工单/CMDB 为 Markdown |
| 前端页面 | `frontend/app/fab/page.tsx`、`components/Sidebar.tsx` | 侧栏「厂务动环」：状态、指标、告警闭环、工单、SOP 预览、CMDB |

原有 DevOps 能力（服务健康检查、部署回滚、日志中心、系统告警、容器 WebSocket 指标）保留不动。

## 2. 总体架构

```mermaid
flowchart LR
    subgraph FE["Next.js 14 前端 :3000"]
        FABPAGE["/fab 厂务动环页"]
        OLD["/ 仪表盘 /services /alerts /containers ..."]
    end

    subgraph BE["FastAPI 后端 :8000"]
        R1["routers/fab_equipment.py"]
        R2["routers/fab_alarms.py"]
        R3["routers/fab_assets.py"]
        R4["routers/fab_inspections.py"]
        SVC["services/fab_service.py<br/>evaluate_metric / ingest_metric / simulate_metrics / build_inspection_report"]
        SIM["FabSimulator 后台任务"]
        ORM["SQLAlchemy 2.0 Async"]
        LEGACY["原有 routers: services / deployments / logs / alerts / dashboard / containers / websocket"]
    end

    DB[("SQLite devflow.db")]
    MOCK["模拟动环数据源<br/>TH-01 / UPS-01 / CRAC-01"]

    FABPAGE -- "REST /api/fab/*" --> R1
    FABPAGE --> R2
    FABPAGE --> R3
    FABPAGE --> R4
    OLD --> LEGACY
    R1 --> SVC
    R4 --> SVC
    R1 --> ORM
    R2 --> ORM
    R3 --> ORM
    R4 --> ORM
    SVC --> ORM
    SIM -- "每 15s 生成一轮采样" --> SVC
    MOCK --> SVC
    ORM --> DB
    LEGACY --> ORM
```

## 3. 后端模块与职责

```mermaid
flowchart TD
    A["fab_equipment.py<br/>设备 / 指标 / 阈值 / 模拟"] --> S["fab_service.py"]
    B["fab_alarms.py<br/>告警闭环 / 工单"] --> M["models.py"]
    C["fab_assets.py<br/>CMDB 资产"] --> M
    D["fab_inspections.py<br/>总览 / 巡检报告"] --> S
    D --> M
    S --> M
    S --> DB["core/database.py get_db / async_session"]
    M --> DB
    S -- "写 LogEntry" --> M
```

| 文件 | 关键函数 / 类 |
|---|---|
| `backend/app/models/models.py` | `FabEquipment`、`EnvMetric`、`ThresholdRule`、`FabAlarm`、`FabWorkOrder`、`FabAsset`、`InspectionReport` |
| `backend/app/schemas/fab_schemas.py` | 创建/更新/响应模型 + `EquipmentState`/`AlarmStatus`/`WorkOrderStatus` 等 Literal 约束 |
| `backend/app/services/fab_service.py` | `ENV_SIM_DEVICES`（6 个模拟点位）、`DEFAULT_THRESHOLD_RULES`（6 条规则）、`evaluate_metric`、`ingest_metric`、`simulate_metrics`、`build_inspection_report`、`FabSimulator` |
| `backend/app/routers/fab_*.py` | 4 个路由模块，统一 `/api/fab` 前缀 |
| `backend/app/core/database.py` | `_seed_fab_data` 写入示例设备/阈值/资产/动环采样/1 条 ACTIVE 示例告警 |

### 模拟动环点位

| 设备 | 指标 | 单位 | 正常基线 | 越限注入值 | 对应默认阈值 |
|---|---|---|---|---|---|
| TH-01 | temperature | ℃ | 22.0 ± 0.8 | 27.5 | 18 ~ 26（critical） |
| TH-01 | humidity | %RH | 45.0 ± 2.0 | 65.0 | 35 ~ 60（warning） |
| UPS-01 | load_percent | % | 52.0 ± 4.0 | 88.0 | ≤ 80（warning） |
| UPS-01 | battery_voltage | V | 220.0 ± 1.5 | 190.0 | ≥ 196（critical） |
| CRAC-01 | supply_temp | ℃ | 18.0 ± 0.6 | 25.5 | 16 ~ 24（critical） |
| CRAC-01 | return_temp | ℃ | 25.0 ± 0.8 | 32.0 | ≤ 30（warning） |

## 4. 状态机

### 4.1 设备状态

```mermaid
stateDiagram-v2
    [*] --> IDLE
    IDLE --> RUN: PATCH /equipment/{id}/state
    RUN --> IDLE: PATCH
    RUN --> DOWN: PATCH（自动生成 critical 告警）
    DOWN --> RUN: PATCH（人工恢复）
    RUN --> PM: PATCH（保养）
    PM --> RUN: PATCH（保养完成）
    note right of DOWN
        生成 FabAlarm(metric=equipment_state)
        写 LogEntry(level=WARN)
    end note
```

### 4.2 告警闭环（确认 → 派单 → 解决 → 复盘）

```mermaid
stateDiagram-v2
    [*] --> ACTIVE: 动环越限 / 设备 DOWN
    ACTIVE --> ACKNOWLEDGED: POST /alarms/{id}/ack
    ACKNOWLEDGED --> DISPATCHED: POST /alarms/{id}/dispatch（自动建工单）
    DISPATCHED --> RESOLVED: POST /alarms/{id}/resolve（联动工单 DONE）
    RESOLVED --> REVIEWED: POST /alarms/{id}/review（复盘归档）
    REVIEWED --> [*]
    note right of ACKNOWLEDGED: 越级操作返回 409
```

### 4.3 派单工单

```mermaid
stateDiagram-v2
    [*] --> OPEN: 派单自动创建 order_no=WO-xxxx
    OPEN --> IN_PROGRESS: PATCH /work-orders/{id}
    IN_PROGRESS --> DONE: PATCH 或告警 resolve 自动关单
    DONE --> [*]
```

## 5. 动环采集与阈值告警流程

```mermaid
flowchart TD
    A["采样来源<br/>POST /api/fab/metrics / POST /simulate/metrics / FabSimulator"] --> B["ingest_metric：写 EnvMetric 记录"]
    B --> C["evaluate_metric 查询该 metric 启用中的 ThresholdRule"]
    C --> D{"value < min 或 value > max ?"}
    D -- 否 --> E["返回 alarm=None（正常）"]
    D -- 是 --> F{"同 device_code + metric 存在<br/>ACTIVE / ACKNOWLEDGED / DISPATCHED 告警?"}
    F -- 是 --> G["去重：不新建告警，返回 None"]
    F -- 否 --> H["新建 FabAlarm(status=ACTIVE)<br/>title=设备 指标越限<br/>带 threshold_min/max 与 value"]
    H --> I["写 LogEntry：ERROR(critical) / WARN"]
    I --> J["返回 metric + alarm，前端刷新"]
```

## 6. 告警处置时序

```mermaid
sequenceDiagram
    autonumber
    participant FE as 前端 /fab
    participant R as fab_alarms.py
    participant DB as SQLite
    actor O as 值班 / 设备工程师

    O->>FE: 点击「模拟越限告警」
    FE->>R: POST /api/fab/simulate/metrics {inject_breach:true}
    R->>DB: 写 6 条 EnvMetric + FabAlarm(ACTIVE) + LogEntry
    R-->>FE: readings（burst 项带 alarm_no）

    O->>FE: 点击「确认」
    FE->>R: POST /api/fab/alarms/{id}/ack {operator}
    R->>DB: 校验 status=ACTIVE → ACKNOWLEDGED, acked_by/acked_at

    O->>FE: 点击「派单」
    FE->>R: POST /api/fab/alarms/{id}/dispatch {assignee, priority}
    R->>DB: 建 FabWorkOrder(OPEN) + 告警→DISPATCHED + work_order_id
    R-->>FE: 告警与工单可查

    O->>FE: 更新工单进度
    FE->>R: PATCH /api/fab/work-orders/{id} {status: IN_PROGRESS}

    O->>FE: 点击「解决」
    FE->>R: POST /api/fab/alarms/{id}/resolve {resolution, operator}
    R->>DB: 告警→RESOLVED + 工单→DONE/closed_at/resolution

    O->>FE: 点击「复盘」
    FE->>R: POST /api/fab/alarms/{id}/review {review_note, reviewer}
    R->>DB: 告警→REVIEWED + reviewed_by/reviewed_at（闭环完成）
```

## 7. 数据模型（ER）

```mermaid
erDiagram
    FAB_EQUIPMENT {
        int id PK
        string equipment_code UK
        string name
        string equipment_type
        string area
        string state "RUN/IDLE/DOWN/PM"
        string vendor
        string model
        datetime last_state_change
    }
    ENV_METRIC {
        int id PK
        string device_code "TH-01/UPS-01/CRAC-01"
        string metric
        float value
        string unit
        datetime collected_at
    }
    THRESHOLD_RULE {
        int id PK
        string metric
        string label
        float min_value
        float max_value
        string severity "warning/critical"
        bool enabled
    }
    FAB_ALARM {
        int id PK
        string alarm_no UK
        string device_code
        string metric
        string title
        string message
        float value
        float threshold_min
        float threshold_max
        string severity
        string status "ACTIVE..REVIEWED"
        string acknowledged_by
        string dispatched_to
        int work_order_id "逻辑关联 FabWorkOrder.id"
        string resolution
        string reviewed_by
        string review_note
    }
    FAB_WORK_ORDER {
        int id PK
        string order_no UK
        int alarm_id "逻辑关联 FabAlarm.id"
        string title
        string device_code
        string assignee
        string priority "LOW/MEDIUM/HIGH"
        string status "OPEN/IN_PROGRESS/DONE"
        string resolution
        datetime closed_at
    }
    FAB_ASSET {
        int id PK
        string asset_code UK
        string name
        string asset_type "EQUIPMENT/SERVER/NETWORK/ENV"
        string vendor
        string model
        string location
        string owner
        string ip_address
        string status "IN_USE/IDLE/MAINTENANCE/RETIRED"
        string purchase_date
    }
    INSPECTION_REPORT {
        int id PK
        string report_no UK
        string title
        string shift
        string inspector
        string summary
        string content "Markdown SOP 正文"
        datetime created_at
    }
```

说明：Fab 表之间无物理外键，`FabAlarm.work_order_id` 与 `FabWorkOrder.alarm_id` 为业务逻辑关联；既有 DevFlow 表（`services`/`deployments`/`logs`/`alerts`）保持不变。

## 8. 巡检 SOP 报告生成流程

```mermaid
flowchart LR
    A["POST /api/fab/inspections/generate<br/>{inspector, shift, title?}"] --> B["build_inspection_report"]
    B --> C1["FabEquipment 全量"]
    B --> C2["最近 300 条 EnvMetric<br/>按 device+metric 取最新"]
    B --> C3["未闭环 FabAlarm"]
    B --> C4["进行中 FabWorkOrder"]
    B --> C5["FabAsset + ThresholdRule"]
    C1 --> D["生成 Markdown 六章节"]
    C2 --> D
    C3 --> D
    C4 --> D
    C5 --> D
    D --> E["写入 InspectionReport<br/>report_no=RPT-xxxxxxxx"]
    E --> F["/overview.last_report 与 /inspections 可查"]
```

报告固定章节：1 设备状态巡检（含 DOWN 异常/PM 保养标记）→ 2 动环指标巡检（阈值判定）→ 3 未闭环告警与派单工单 → 4 CMDB 资产概况 → 5 巡检发现与处理建议 → 6 结论与签字。

## 9. API 一览

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/fab/overview` | 总览：设备状态分布、未闭环/严重告警数、进行中工单数、资产统计、最新动环、最新报告 |
| GET/POST/DELETE | `/api/fab/equipment`、`/equipment/{id}/state`、`/equipment/{id}` | 设备列表/新建/状态切换/删除 |
| GET/POST | `/api/fab/metrics` | 动环采样列表 / 上报并评估阈值 |
| GET/POST/DELETE | `/api/fab/thresholds`、`/thresholds/{id}` | 阈值规则 |
| POST | `/api/fab/simulate/metrics` | 生成一轮模拟采样（`inject_breach=true` 强制首项越限） |
| GET | `/api/fab/alarms` | 告警列表（status/severity/device_code 过滤） |
| POST | `/api/fab/alarms/{id}/ack` / `dispatch` / `resolve` / `review` | 四步闭环 |
| GET/PATCH | `/api/fab/work-orders`、`/work-orders/{id}` | 工单列表 / 状态流转 |
| GET/POST/PATCH/DELETE | `/api/fab/assets`、`/assets/{id}` | CMDB 资产台账 |
| POST/GET | `/api/fab/inspections/generate`、`/inspections`、`/inspections/{id}` | 巡检 SOP 报告生成 / 查询 |

配置：`FAB_SIM_INTERVAL`（默认 `15` 秒，`0` 关闭后台模拟），其余沿用 DevFlow 配置（`DATABASE_URL`、`CORS_ORIGINS` 等）。

## 10. 测试策略

`backend/tests/test_fab.py` 覆盖：种子数据与总览结构、设备状态切换与 DOWN 自动告警、模拟越限触发告警、未闭环去重、告警四步闭环与非法流转 409、工单流转与联动关单、CMDB CRUD 与重复编号 409、巡检 SOP 报告生成与内容校验。
运行：`cd backend && .\.venv\Scripts\python.exe -m pytest tests -q`（10 passed，含原 5 个冒烟测试）。

## 11. 相关文档

- 改造清单与接口：[FAB-REFACTOR.md](../FAB-REFACTOR.md)
- 运维与演练 SOP：[SOP.md](./SOP.md)
- 作品集总览：[../../docs/OVERVIEW.md](../../docs/OVERVIEW.md)
