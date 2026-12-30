# devflow（fab-monitor）厂务动环与设备监控 SOP

> 适用对象：厂务值班工程师 / 设备工程师 / 演示操作人。
> 动环数据为**模拟数据源**（`ENV_SIM_DEVICES`），不接入真实厂务系统；对外说明需保留该声明。

## 0. 启动与访问

```powershell
# 后端
cd e:\project\fab-suite\devflow\backend
.\.venv\Scripts\python.exe -m uvicorn app.main:app --port 8000

# 前端（另开终端；首次需 npm install）
cd e:\project\fab-suite\devflow\frontend
npm run dev
```

- 后端 API 文档：http://localhost:8000/docs
- 前端入口：http://localhost:3000/ → 侧栏「厂务动环」进入 `/fab`
- 关键配置：`FAB_SIM_INTERVAL`（默认 15 秒；`0` 关闭后台模拟）、`FAB_WEBHOOK_URL`（告警通知 Webhook，空则通知记录 `SKIPPED`）、`FAB_WEBHOOK_TIMEOUT`（默认 3 秒）、`FAB_ACK_SLA_MINUTES`（默认 15 分钟）、`FAB_SLA_SCAN_INTERVAL`（默认 60 秒，`0` 关闭后台扫描）

---

## SOP-01 启动检查与总览巡检

1. 打开 `/fab` 页面，确认顶部四张指标卡正常显示：
   - 设备总数及 `RUN / IDLE / DOWN / PM` 分布
   - 未闭环告警数及严重（critical）数
   - 进行中工单数
   - CMDB 资产数及类型分布
2. 也可通过接口巡检：
   ```powershell
   curl.exe -s http://localhost:8000/api/fab/overview
   curl.exe -s http://localhost:8000/api/fab/equipment
   ```
3. **判据**：
   - 页面无「加载失败，请确认后端已启动」提示；
   - `equipment_states` 四个键齐全；
   - 最新动环指标（`latest_metrics`）覆盖 TH-01 / UPS-01 / CRAC-01 共 6 个点位。

---

## SOP-02 动环巡检与越限告警演示

```mermaid
flowchart TD
    A["页面点击「模拟采集」<br/>POST /api/fab/simulate/metrics"] --> B["生成 6 条正常波动采样"]
    A2["页面点击「模拟越限告警」<br/>inject_breach=true"] --> C["TH-01 temperature=27.5℃"]
    C --> D["evaluate_metric 命中阈值规则 18~26℃ critical"]
    D --> E{"同设备同指标存在未闭环告警?"}
    E -- 是 --> F["去重：不新建告警"]
    E -- 否 --> G["新建 FabAlarm(ACTIVE) + LogEntry ERROR"]
    G --> H["页面告警闭环列表出现新告警"]
```

操作步骤：

1. 点击右上角 **模拟采集**：`/api/fab/metrics?limit=12` 新增 6 条采样；数值在基线附近波动，不应产生新告警。
2. 点击 **模拟越限告警**：首项 `TH-01 temperature = 27.5℃` 超过 `18~26℃`，生成一条 `critical` 告警，标题 `TH-01 机房温度越限`。
3. 重复点击 **模拟越限告警**：由于 `TH-01 + temperature` 已存在 `ACTIVE` 告警，**不会**重复建单（去重生效）。
4. 人工补录采样验证阈值：
   ```powershell
   curl.exe -X POST http://localhost:8000/api/fab/metrics ^
     -H "Content-Type: application/json" ^
     -d "{\"device_code\":\"UPS-01\",\"metric\":\"load_percent\",\"value\":85,\"unit\":\"%\"}"
   ```
   **预期**：`alarm` 非空，`severity="warning"`，`title` 含 `load_percent` 越限信息。
5. 若需要调整阈值：`POST /api/fab/thresholds`（`min_value`/`max_value` 至少一个且 `min < max`，否则 422）；删除用 `DELETE /api/fab/thresholds/{id}`。

---

## SOP-03 告警闭环处置（确认 → 派单 → 解决 → 复盘）

**强制流转规则**：`ACTIVE → ACKNOWLEDGED → DISPATCHED → RESOLVED → REVIEWED`，任何越级/重复操作返回 409。

```mermaid
flowchart LR
    A["ACTIVE<br/>新告警"] -- "确认 ack<br/>{operator}" --> B["ACKNOWLEDGED"]
    B -- "派单 dispatch<br/>{assignee, priority}" --> C["DISPATCHED<br/>自动建工单 OPEN"]
    C -- "解决 resolve<br/>{resolution, operator}" --> D["RESOLVED<br/>工单联动 DONE"]
    D -- "复盘 review<br/>{review_note, reviewer}" --> E["REVIEWED<br/>闭环归档"]
```

操作步骤（页面按钮或下方接口）：

| 步骤 | 接口 | 请求体 | 预期结果 |
|---|---|---|---|
| 1 确认 | `POST /api/fab/alarms/{id}/ack` | `{"operator":"李工"}` | `status=ACKNOWLEDGED`、`acknowledged_by=李工`、`acknowledged_at` 非空 |
| 2 派单 | `POST /api/fab/alarms/{id}/dispatch` | `{"assignee":"王工","priority":"HIGH"}` | `status=DISPATCHED`、`dispatched_to=王工`、`work_order_id` 非空；`/api/fab/work-orders` 出现 `WO-xxxx`（`OPEN`） |
| 2.1 工单流转（可选） | `PATCH /api/fab/work-orders/{order_id}` | `{"status":"IN_PROGRESS"}` | 工单 `OPEN→IN_PROGRESS` |
| 3 解决 | `POST /api/fab/alarms/{id}/resolve` | `{"resolution":"更换传感器并复测正常","operator":"王工"}` | `status=RESOLVED`；对应工单自动 `DONE`、写入 `resolution`/`closed_at` |
| 4 复盘 | `POST /api/fab/alarms/{id}/review` | `{"review_note":"根因：传感器老化，纳入备件计划","reviewer":"张主管"}` | `status=REVIEWED`、`reviewed_by=张主管`、`reviewed_at` 非空 |

**常见错误处理**：

| 现象 | 原因 | 处置 |
|---|---|---|
| 409 `当前状态 ACTIVE 不可确认` | 重复确认 | 刷新告警列表，按当前状态继续下一步 |
| 409 `当前状态 ACTIVE 不可派单，请先确认告警` | 跳过确认直接派单 | 先执行 ack |
| 409 `当前状态 ACKNOWLEDGED 不可解决，请先派单` | 跳过派单直接解决 | 先执行 dispatch |
| 409 `工单状态不允许从 DONE 变更为 ...` | 已关单工单再次流转 | 以告警详情为准，不重复操作 |
| 404 `告警不存在` | ID 错误 | 用 `/api/fab/alarms` 重新获取 ID |

**闭环后**：同一设备同指标再次越限会允许生成新告警（去重仅在 ACTIVE/ACKNOWLEDGED/DISPATCHED 未闭环状态生效）。

---

## SOP-04 设备状态变更与宕机告警

1. 在 `/fab`「设备状态」列表，选择目标状态：
   - `RUN`：运行；`IDLE`：空闲；`DOWN`：宕机；`PM`：保养。
2. 切换到 **DOWN** 时：
   - `PATCH /api/fab/equipment/{id}/state` 会自动创建一条 `metric="equipment_state"`、`severity="critical"` 的告警（标题：`设备 {code} 宕机（DOWN）`）；
   - 写一条 `WARN` 日志（日志中心可查）。
3. 设备恢复后切回 `RUN`（原 DOWN 告警仍需按 SOP-03 完成确认/派单/解决/复盘）。
4. 常见错误：404 `设备不存在`；409 仅出现在资产编号重复（设备编号重复创建返回 409 `设备编号 xxx 已存在`）。

---

## SOP-05 巡检 SOP 报告生成与归档

1. 在 `/fab` 点击 **生成巡检报告**（默认巡检人「运维值班」、班次「白班」），或：
   ```powershell
   curl.exe -X POST http://localhost:8000/api/fab/inspections/generate ^
     -H "Content-Type: application/json" ^
     -d "{\"inspector\":\"李工\",\"shift\":\"夜班\"}"
   ```
2. 预期返回 `201`，报告编号 `RPT-xxxxxxxx`，正文包含六章节：
   1. 设备状态巡检（表格 + DOWN/PM 标记）
   2. 动环指标巡检（最新值 + 阈值判定 正常/偏高越限/偏低越限）
   3. 未闭环告警与派单工单
   4. CMDB 资产概况
   5. 巡检发现与处理建议（DOWN 设备、PM 设备、严重未闭环告警、流程提示）
   6. 结论与签字
3. 页面预览 Markdown 内容；历史报告：
   ```powershell
   curl.exe -s http://localhost:8000/api/fab/inspections
   curl.exe -s http://localhost:8000/api/fab/inspections/{id}
   ```
4. **归档规范**：每班次交接前生成一次；如存在 `DOWN` 设备或未闭环 critical 告警，报告结论为「存在异常项，需跟踪闭环」，需在交接记录中列明告警编号与责任人。
5. 异常处理：若报告内容缺少动环采样，先执行一次模拟采集（SOP-02）；若 500，检查后端日志与数据库文件权限。

---

## SOP-06 CMDB 资产台账维护

1. 查询：`GET /api/fab/assets?asset_type=SERVER&status=IN_USE`。
2. 新增：
   ```powershell
   curl.exe -X POST http://localhost:8000/api/fab/assets ^
     -H "Content-Type: application/json" ^
     -d "{\"asset_code\":\"DB-MES-01\",\"name\":\"MES 数据库服务器\",\"asset_type\":\"SERVER\",\"vendor\":\"Dell\",\"location\":\"机房 A\",\"owner\":\"DBA\",\"ip_address\":\"10.10.2.20\"}"
   ```
3. 更新：`PATCH /api/fab/assets/{id}`（仅传需要修改的字段，如 `{"status":"MAINTENANCE","owner":"IT 运维"}`）。
4. 删除：`DELETE /api/fab/assets/{id}` → 204。
5. 规范：`asset_code` 全局唯一（重复返回 409）；`asset_type` 仅允许 `EQUIPMENT / SERVER / NETWORK / ENV`；`status` 仅允许 `IN_USE / IDLE / MAINTENANCE / RETIRED`。

---

## SOP-07 SLA 超时升级、告警通知与动环趋势（M6）

**目标**：确认超时未确认告警能自动升级、通知记录可追溯、动环趋势可查询。

1. 手动触发 SLA 扫描（页面右上「SLA 扫描」按钮或接口）：
   ```powershell
   curl.exe -X POST http://localhost:8000/api/fab/alarms/sla/scan
   ```
   **预期**：返回 `{"scanned_at":..., "sla_minutes":15, "count":N, "escalated":[...]}`；被升级告警满足：
   - `escalated=true`、`escalated_at` 非空、`severity="critical"`；
   - 原级别与升级说明写入 `logs`（`level=ERROR`、`source=fab-sla`，可在日志中心查看）；
   - 同时生成一条 `event_type="SLA_ESCALATED"` 的通知记录。
2. 再次执行扫描：`count=0`（已升级告警幂等，不重复升级/不重复通知）。
3. 查询通知记录：
   ```powershell
   curl.exe -s "http://localhost:8000/api/fab/notifications?status=SKIPPED&limit=10"
   curl.exe -s "http://localhost:8000/api/fab/notifications?alarm_id=1"
   ```
   **预期**：
   - 未配置 `FAB_WEBHOOK_URL` 时：`status="SKIPPED"`、`attempts=0`、`error` 提示未配置；
   - 配置 webhook 后成功：`status="SUCCESS"`、`attempts=1`、`response_code=200`；
   - 接收端异常：重试 1 次，仍失败则 `status="FAILED"`、`attempts=2`、记录 `response_code` 与 `error`。
   - 通知失败**不会**影响告警本身入库与闭环。
4. 动环趋势查询：
   ```powershell
   curl.exe -s "http://localhost:8000/api/fab/metrics/trend?device_code=TH-01&metric=temperature&hours=24&bucket=hour"
   ```
   **预期**：返回 `buckets`（每桶 `bucket_start/count/avg/min/max`）、`thresholds`（阈值线）、`sample_count`；`bucket` 仅允许 `5min / 15min / hour`，其他值返回 400；`hours` 范围 1~168。
5. 配置说明（启动前设置环境变量或写入 `backend/.env`）：
   ```env
   FAB_WEBHOOK_URL=http://localhost:9000/hook
   FAB_WEBHOOK_TIMEOUT=3
   FAB_ACK_SLA_MINUTES=15
   FAB_SLA_SCAN_INTERVAL=60
   ```

### 异常排查对照

| 现象 | 优先检查 | 处置 |
|---|---|---|
| 扫描返回 `count=0`，但存在未确认告警 | 告警 `created_at` 是否超过 `FAB_ACK_SLA_MINUTES`；告警是否已 `escalated=true`；状态是否仍为 `ACTIVE` | 调整 SLA 分钟数（演练可设 `0` 立即超时）；已确认/已派单的告警不参与 SLA；已升级不重复 |
| 所有通知记录都是 `SKIPPED` | 服务启动时是否加载了 `FAB_WEBHOOK_URL` | 配置后在 `backend/.env` 或环境变量中设置并重启服务 |
| 通知记录 `FAILED` 且 `response_code` 为空 | 网络不可达、DNS/防火墙、超时 `FAB_WEBHOOK_TIMEOUT` | 用 `curl -X POST <url> -d '{}'` 验证接收端；检查超时与重试；确认告警本身已入库 |
| 通知记录 `FAILED` 且 `response_code=4xx/5xx` | 接收端鉴权/契约不匹配 | 核对 payload 字段（`event/alarm_no/device_code/title/severity/message`）与接收端要求 |
| 趋势接口 `buckets` 为空 | `hours` 窗口过短、`device_code/metric` 过滤过严、采样时间不在窗口内 | 放宽 `hours`（≤168）或先触发一次「模拟采集」再查；确认 `bucket` 合法 |
| 400 `不支持的 bucket` | 传入非法分桶 | 改为 `5min` / `15min` / `hour` |

---

## SOP-08 值班检查清单与交接

### 每班检查清单

- [ ] `/fab` 页面加载正常，四张指标卡与数据一致
- [ ] 动环最新采样齐全（6 个点位），无越限或已建告警
- [ ] 所有 `DOWN` 设备已生成告警并进入闭环流程
- [ ] 所有未闭环告警状态明确（确认人 / 处理人 / 处理措施）
- [ ] 已执行一次 SLA 扫描（或确认后台扫描已启用），超时未确认告警已升级并标记
- [ ] 通知记录已核对（SKIPPED / SUCCESS / FAILED 原因清晰，无持续 FAILED）
- [ ] 进行中工单已更新进度，关闭工单已填写 resolution
- [ ] 本班次巡检 SOP 报告已生成并归档（`RPT-xxxxxxxx`）
- [ ] CMDB 新增/变更资产已登记，owner 与位置字段完整

### 交接记录模板

```
日期/班次：        值班人：
设备状态：RUN=  IDLE=  DOWN=  PM=
未闭环告警：       （alarm_no / 设备 / 级别 / 当前状态 / 处理人）
进行中工单：       （order_no / 处理人 / 优先级）
本班巡检报告：     RPT-
异常与升级：
```
