"""Fab 厂务动环与设备监控测试：设备状态、动环阈值告警、告警闭环、CMDB、巡检 SOP 报告。

运行方式: cd backend && python -m pytest tests/ -v
"""
import os
import tempfile
from pathlib import Path

_TMP_DB = Path(tempfile.gettempdir()) / "devflow_fab_test.db"
if _TMP_DB.exists():
    _TMP_DB.unlink()
os.environ["DATABASE_URL"] = f"sqlite+aiosqlite:///{_TMP_DB.as_posix()}"
os.environ["FAB_SIM_INTERVAL"] = "0"
os.environ["FAB_SLA_SCAN_INTERVAL"] = "0"  # 测试中手动触发 SLA 扫描
os.environ["FAB_ACK_SLA_MINUTES"] = "0"  # 任何 ACTIVE 告警立即视为超时，便于确定性断言
os.environ["FAB_WEBHOOK_URL"] = ""  # 默认未配置 webhook，通知记录为 SKIPPED

from fastapi.testclient import TestClient  # noqa: E402

from app.main import app  # noqa: E402


def test_fab_seed_and_overview():
    with TestClient(app) as client:
        equipment = client.get("/api/fab/equipment").json()
        assert len(equipment) >= 5
        assert {"LITH-01", "ETCH-01", "ETCH-02", "CVD-01", "CMP-01"} <= {
            e["equipment_code"] for e in equipment
        }
        assert client.get("/api/fab/thresholds").status_code == 200
        assert len(client.get("/api/fab/thresholds").json()) >= 6

        overview = client.get("/api/fab/overview").json()
        assert overview["equipment_total"] >= 5
        assert set(overview["equipment_states"]) == {"RUN", "IDLE", "DOWN", "PM"}
        assert overview["asset_total"] >= 7
        assert len(overview["latest_metrics"]) >= 6


def test_equipment_state_change_and_down_alarm():
    with TestClient(app) as client:
        equipment = client.get("/api/fab/equipment").json()
        etch02 = next(e for e in equipment if e["equipment_code"] == "ETCH-02")

        resp = client.patch(f"/api/fab/equipment/{etch02['id']}/state", json={"state": "DOWN"})
        assert resp.status_code == 200
        assert resp.json()["state"] == "DOWN"

        alarms = client.get("/api/fab/alarms", params={"device_code": "ETCH-02"}).json()
        assert alarms
        assert alarms[0]["metric"] == "equipment_state"
        assert alarms[0]["severity"] == "critical"
        assert alarms[0]["status"] == "ACTIVE"

        resp = client.patch(f"/api/fab/equipment/{etch02['id']}/state", json={"state": "RUN"})
        assert resp.status_code == 200
        assert resp.json()["state"] == "RUN"

        resp = client.patch("/api/fab/equipment/99999/state", json={"state": "RUN"})
        assert resp.status_code == 404


def test_metric_threshold_alert_and_full_closed_loop():
    with TestClient(app) as client:
        # 模拟一轮动环采样并强制首项（TH-01 temperature）越限
        resp = client.post("/api/fab/simulate/metrics", json={"inject_breach": True})
        assert resp.status_code == 200
        readings = resp.json()["readings"]
        assert len(readings) == 6
        breached = [r for r in readings if r["alarm_no"]]
        assert len(breached) == 1
        assert breached[0]["device_code"] == "TH-01"
        assert breached[0]["metric"] == "temperature"
        alarm_no = breached[0]["alarm_no"]

        alarms = client.get("/api/fab/alarms", params={"device_code": "TH-01"}).json()
        alarm = next(a for a in alarms if a["alarm_no"] == alarm_no)
        alarm_id = alarm["id"]
        assert alarm["status"] == "ACTIVE"
        assert alarm["severity"] == "critical"

        # 同设备同指标未闭环时去重：再次越限不新增告警
        metric_resp = client.post(
            "/api/fab/metrics",
            json={"device_code": "TH-01", "metric": "temperature", "value": 29.0, "unit": "℃"},
        )
        assert metric_resp.status_code == 201
        assert metric_resp.json()["alarm"] is None

        # 未确认不能派单
        assert (
            client.post(
                f"/api/fab/alarms/{alarm_id}/dispatch", json={"assignee": "王工"}
            ).status_code
            == 409
        )

        # 确认
        resp = client.post(f"/api/fab/alarms/{alarm_id}/ack", json={"operator": "李工"})
        assert resp.status_code == 200
        assert resp.json()["status"] == "ACKNOWLEDGED"
        assert resp.json()["acknowledged_by"] == "李工"

        # 派单（自动生成工单）
        resp = client.post(
            f"/api/fab/alarms/{alarm_id}/dispatch",
            json={"assignee": "王工", "priority": "HIGH"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["status"] == "DISPATCHED"
        assert body["dispatched_to"] == "王工"
        work_order_id = body["work_order_id"]
        assert work_order_id

        orders = client.get("/api/fab/work-orders").json()
        order = next(o for o in orders if o["id"] == work_order_id)
        assert order["status"] == "OPEN"
        assert order["assignee"] == "王工"
        assert order["priority"] == "HIGH"
        assert order["alarm_id"] == alarm_id

        # 工单流转 OPEN -> IN_PROGRESS
        resp = client.patch(
            f"/api/fab/work-orders/{work_order_id}", json={"status": "IN_PROGRESS"}
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "IN_PROGRESS"

        # 解决（联动关闭工单）
        resp = client.post(
            f"/api/fab/alarms/{alarm_id}/resolve",
            json={"resolution": "更换温湿度传感器并复测正常", "operator": "王工"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "RESOLVED"
        orders = client.get("/api/fab/work-orders").json()
        order = next(o for o in orders if o["id"] == work_order_id)
        assert order["status"] == "DONE"
        assert order["closed_at"] is not None

        # 复盘（闭环最后一步）
        resp = client.post(
            f"/api/fab/alarms/{alarm_id}/review",
            json={"review_note": "根因：传感器老化，已纳入备件更换计划", "reviewer": "张主管"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "REVIEWED"
        assert resp.json()["reviewed_by"] == "张主管"

        # 已闭环不允许重复操作
        assert (
            client.post(f"/api/fab/alarms/{alarm_id}/ack", json={}).status_code == 409
        )

        # 闭环后再次越限可生成新告警（去重解除）
        metric_resp = client.post(
            "/api/fab/metrics",
            json={"device_code": "TH-01", "metric": "temperature", "value": 30.0, "unit": "℃"},
        )
        assert metric_resp.status_code == 201
        assert metric_resp.json()["alarm"] is not None


def test_assets_crud():
    with TestClient(app) as client:
        resp = client.post(
            "/api/fab/assets",
            json={
                "asset_code": "DB-MES-01",
                "name": "MES 数据库服务器",
                "asset_type": "SERVER",
                "vendor": "Dell",
                "location": "机房 A",
                "owner": "DBA",
                "ip_address": "10.10.2.20",
            },
        )
        assert resp.status_code == 201
        asset_id = resp.json()["id"]

        # 资产编号唯一
        resp = client.post(
            "/api/fab/assets", json={"asset_code": "DB-MES-01", "name": "重复资产"}
        )
        assert resp.status_code == 409

        resp = client.patch(
            f"/api/fab/assets/{asset_id}",
            json={"status": "MAINTENANCE", "owner": "IT 运维"},
        )
        assert resp.status_code == 200
        assert resp.json()["status"] == "MAINTENANCE"
        assert resp.json()["owner"] == "IT 运维"

        assert client.get(f"/api/fab/assets/{asset_id}").json()["name"] == "MES 数据库服务器"
        assert (
            client.get("/api/fab/assets", params={"asset_type": "SERVER"}).json()
        )
        assert client.delete(f"/api/fab/assets/{asset_id}").status_code == 204
        assert client.get(f"/api/fab/assets/{asset_id}").status_code == 404


def test_inspection_report_generation():
    with TestClient(app) as client:
        resp = client.post(
            "/api/fab/inspections/generate", json={"inspector": "李工", "shift": "夜班"}
        )
        assert resp.status_code == 201
        report = resp.json()
        assert report["report_no"].startswith("RPT-")
        assert report["inspector"] == "李工"
        assert report["shift"] == "夜班"
        content = report["content"]
        assert "设备状态巡检" in content
        assert "动环指标巡检" in content
        assert "未闭环告警与派单工单" in content
        assert "CMDB 资产概况" in content
        assert "结论与签字" in content
        assert "ETCH-01" in content
        assert "CRAC-01" in content

        reports = client.get("/api/fab/inspections").json()
        assert any(r["id"] == report["id"] for r in reports)
        assert client.get(f"/api/fab/inspections/{report['id']}").status_code == 200

        overview = client.get("/api/fab/overview").json()
        assert overview["last_report"] is not None
        assert overview["last_report"]["id"] == report["id"]


def test_sla_auto_escalation_and_notifications():
    with TestClient(app) as client:
        # humidity 规则为 warning 级别，便于验证 SLA 升级到 critical
        resp = client.post(
            "/api/fab/metrics",
            json={"device_code": "SLA-01", "metric": "humidity", "value": 72.0, "unit": "%RH"},
        )
        assert resp.status_code == 201
        alarm = resp.json()["alarm"]
        assert alarm is not None
        assert alarm["severity"] == "warning"
        assert alarm["escalated"] is False
        alarm_id = alarm["id"]

        # 创建告警时即记录通知（未配置 webhook -> SKIPPED）
        notifs = client.get("/api/fab/notifications", params={"alarm_id": alarm_id}).json()
        assert len(notifs) == 1
        assert notifs[0]["event_type"] == "ALARM_CREATED"
        assert notifs[0]["status"] == "SKIPPED"

        # SLA 扫描：FAB_ACK_SLA_MINUTES=0，超时未确认的 ACTIVE 告警升级
        scan = client.post("/api/fab/alarms/sla/scan").json()
        assert scan["sla_minutes"] == 0
        by_no = {item["alarm_no"]: item for item in scan["escalated"]}
        assert alarm["alarm_no"] in by_no
        assert by_no[alarm["alarm_no"]]["previous_severity"] == "warning"
        assert by_no[alarm["alarm_no"]]["severity"] == "critical"

        alarms = client.get("/api/fab/alarms", params={"device_code": "SLA-01"}).json()
        target = next(a for a in alarms if a["id"] == alarm_id)
        assert target["escalated"] is True
        assert target["escalated_at"] is not None
        assert target["severity"] == "critical"

        # 已升级告警不重复升级（幂等）
        again = client.post("/api/fab/alarms/sla/scan").json()
        assert again["count"] == 0

        # 升级同时触发 SLA_ESCALATED 通知记录
        notifs = client.get("/api/fab/notifications", params={"alarm_id": alarm_id}).json()
        assert {n["event_type"] for n in notifs} == {"ALARM_CREATED", "SLA_ESCALATED"}


def test_webhook_notification_success_and_retry_failure(monkeypatch):
    from app.core.config import settings
    from app.services import fab_notify

    calls = []

    async def ok_send(url, payload, timeout=3.0):
        calls.append((url, payload))
        return 200, None

    monkeypatch.setattr(settings, "FAB_WEBHOOK_URL", "http://notify.local/fab-hook")
    monkeypatch.setattr(fab_notify, "send_webhook", ok_send)
    with TestClient(app) as client:
        resp = client.post(
            "/api/fab/metrics",
            json={"device_code": "HOOK-01", "metric": "humidity", "value": 71.0, "unit": "%RH"},
        )
        alarm = resp.json()["alarm"]
        assert alarm is not None
        notifs = client.get("/api/fab/notifications", params={"alarm_id": alarm["id"]}).json()
        assert notifs[0]["status"] == "SUCCESS"
        assert notifs[0]["attempts"] == 1
        assert notifs[0]["response_code"] == 200
        assert calls and calls[0][1]["event"] == "ALARM_CREATED"
        assert calls[0][0] == "http://notify.local/fab-hook"

        async def fail_send(url, payload, timeout=3.0):
            return 500, "HTTP 500"

        monkeypatch.setattr(fab_notify, "send_webhook", fail_send)
        resp = client.post(
            "/api/fab/metrics",
            json={"device_code": "HOOK-02", "metric": "humidity", "value": 73.0, "unit": "%RH"},
        )
        alarm2 = resp.json()["alarm"]
        assert alarm2 is not None
        notifs2 = client.get("/api/fab/notifications", params={"alarm_id": alarm2["id"]}).json()
        assert notifs2[0]["status"] == "FAILED"
        assert notifs2[0]["attempts"] == 2
        assert notifs2[0]["response_code"] == 500


def test_metrics_trend_aggregation():
    with TestClient(app) as client:
        sim = client.post("/api/fab/simulate/metrics", json={"inject_breach": False})
        assert sim.status_code == 200

        resp = client.get(
            "/api/fab/metrics/trend",
            params={"device_code": "TH-01", "metric": "temperature", "hours": 1, "bucket": "5min"},
        )
        assert resp.status_code == 200
        body = resp.json()
        assert body["bucket"] == "5min"
        assert body["sample_count"] >= 1
        assert body["buckets"] and body["buckets"][-1]["count"] >= 1
        bucket = body["buckets"][-1]
        assert bucket["min"] <= bucket["avg"] <= bucket["max"]
        assert len(body["thresholds"]) == 1
        assert body["thresholds"][0]["metric"] == "temperature"

        bad = client.get("/api/fab/metrics/trend", params={"bucket": "day"})
        assert bad.status_code == 400
        assert "不支持的 bucket" in bad.json()["detail"]
