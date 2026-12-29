# devflow → 厂务动环与设备监控平台（改造说明）

**分支**：`fab-monitor`（从 main 拉出，主干不动）
**改造目标**：把通用 DevOps 监控骨架改成 Fab 厂务动环 + 设备状态监控平台。

## 现有骨架（沿用）

- FastAPI 后端：健康检查 / 部署回滚 / 日志中心 / 告警管理 / Docker 容器 WebSocket 指标
- Next.js 14 前端
- docker-compose 编排

## 改造点（M3，已完成）

- [x] **设备状态模型**：`FabEquipment`，RUN / IDLE / DOWN / PM 状态机；切入 DOWN 自动生成 critical 告警并写日志
- [x] **动环指标采集**：`EnvMetric`（温湿度 / UPS / 精密空调），模拟数据源 `app/services/fab_service.py`（`ENV_SIM_DEVICES`），后台定时模拟（`FAB_SIM_INTERVAL`，可设 0 关闭）
- [x] **阈值告警 + 告警闭环**：`ThresholdRule` 阈值规则、`FabAlarm` 状态机 `ACTIVE → ACKNOWLEDGED → DISPATCHED → RESOLVED → REVIEWED`（确认→派单→解决→复盘），同设备同指标未闭环去重
- [x] **派单工单**：`FabWorkOrder`，派单自动建单，状态 `OPEN → IN_PROGRESS → DONE`，告警解决联动关单
- [x] **巡检 SOP 报告**：`POST /api/fab/inspections/generate` 按设备状态 / 动环指标 / 未闭环告警 / CMDB 自动生成 Markdown SOP 报告
- [x] **CMDB 资产台账**：`FabAsset` 增删改查、编号唯一校验、按类型/状态筛选
- [x] **前端页面**：`/fab`（侧栏「厂务动环」），设备状态切换、动环指标、告警闭环操作、工单、巡检 SOP 预览、CMDB 台账

## 新增 API（均在 `/api/fab` 前缀下）

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/equipment` `?state=&area=` | 设备列表 |
| POST | `/equipment` | 新增设备 |
| PATCH | `/equipment/{id}/state` | 切换状态 RUN/IDLE/DOWN/PM |
| DELETE | `/equipment/{id}` | 删除设备 |
| GET | `/metrics` `?device_code=&metric=&limit=` | 动环采样列表 |
| POST | `/metrics` | 手工上报采样并评估阈值（越限生成告警，未闭环去重） |
| GET/POST/DELETE | `/thresholds` | 阈值规则 |
| POST | `/simulate/metrics` `{inject_breach}` | 触发一轮模拟采样（可强制越限） |
| GET | `/alarms` `?status=&severity=&device_code=` | 告警列表 |
| POST | `/alarms/{id}/ack` `{operator}` | 确认 |
| POST | `/alarms/{id}/dispatch` `{assignee, priority, title?, description?}` | 派单（自动建工单） |
| POST | `/alarms/{id}/resolve` `{resolution, operator}` | 解决（联动关单） |
| POST | `/alarms/{id}/review` `{review_note, reviewer}` | 复盘归档 |
| GET | `/work-orders` `?status=&assignee=` | 工单列表 |
| PATCH | `/work-orders/{id}` `{status, resolution?}` | 工单流转 OPEN→IN_PROGRESS→DONE |
| GET | `/assets` `?asset_type=&status=`；GET/POST/PATCH/DELETE `/assets/{id}` | CMDB 资产台账 |
| POST | `/inspections/generate` `{inspector, shift, title?}` | 生成巡检 SOP 报告 |
| GET | `/inspections`；GET `/inspections/{id}` | 巡检报告列表 / 详情 |
| GET | `/overview` | 总览聚合（状态分布、未闭环告警、工单、资产、最新动环、最新报告） |

## 测试

`cd backend && .venv\Scripts\python.exe -m pytest tests -q` → `tests/test_fab.py` 覆盖设备状态、阈值告警、告警去重、四步闭环、工单流转、CMDB CRUD、巡检 SOP 报告生成。

## 文档

- 架构设计（总体架构、状态机、告警时序、ER 图、SOP 报告生成流程）：[docs/ARCHITECTURE.md](./docs/ARCHITECTURE.md)
- 运维与演练 SOP（启动巡检、模拟越限、告警闭环、宕机告警、报告归档、CMDB 维护）：[docs/SOP.md](./docs/SOP.md)

## 命中 JD

长鑫自动化系统运维原话：「动环监控、巡检自动化、CMDB、SOP 与故障处理手册」。

## 底线声明

动环数据为模拟采集，不接入真实厂务系统；演示/面试时请说明「模拟数据源」。
