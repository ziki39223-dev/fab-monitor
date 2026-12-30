"""Fab 告警通知服务：Webhook 推送 + 通知记录（未配置时记录 SKIPPED，失败重试 1 次）。"""
from __future__ import annotations

import json
import logging
from typing import Any

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.models import FabAlarm, FabNotification

logger = logging.getLogger(__name__)

NOTIFY_MAX_ATTEMPTS = 2


def build_payload(alarm: FabAlarm, event_type: str) -> dict[str, Any]:
    """构造通知 payload（JSON 可序列化）。"""
    return {
        "event": event_type,
        "alarm_no": alarm.alarm_no,
        "device_code": alarm.device_code,
        "metric": alarm.metric,
        "title": alarm.title,
        "message": alarm.message,
        "severity": alarm.severity,
        "status": alarm.status,
        "value": alarm.value,
        "escalated": bool(alarm.escalated),
        "created_at": alarm.created_at.isoformat() if alarm.created_at else None,
    }


async def send_webhook(
    url: str, payload: dict[str, Any], timeout: float = 3.0
) -> tuple[int | None, str | None]:
    """发送 Webhook，返回 (HTTP 状态码, 错误信息)；网络异常时状态码为 None。"""
    try:
        async with httpx.AsyncClient(timeout=timeout) as client:
            resp = await client.post(url, json=payload)
        if resp.status_code >= 400:
            return resp.status_code, f"HTTP {resp.status_code}"
        return resp.status_code, None
    except Exception as exc:  # 网络错误 / 超时，不向上抛出，避免影响告警入库
        return None, str(exc)


async def notify_alarm(db: AsyncSession, alarm: FabAlarm, event_type: str) -> FabNotification:
    """记录一次告警通知；未配置 FAB_WEBHOOK_URL 时状态为 SKIPPED。"""
    url = (settings.FAB_WEBHOOK_URL or "").strip()
    payload = build_payload(alarm, event_type)
    record = FabNotification(
        alarm_id=alarm.id,
        alarm_no=alarm.alarm_no,
        event_type=event_type,
        channel="webhook",
        target=url or None,
        payload=json.dumps(payload, ensure_ascii=False),
        attempts=0,
    )
    if not url:
        record.status = "SKIPPED"
        record.error = "未配置 FAB_WEBHOOK_URL，跳过推送"
        db.add(record)
        await db.flush()
        return record

    status_code: int | None = None
    error: str | None = None
    attempts = 0
    for _ in range(NOTIFY_MAX_ATTEMPTS):
        attempts += 1
        status_code, error = await send_webhook(url, payload, timeout=settings.FAB_WEBHOOK_TIMEOUT)
        if error is None:
            break
    record.attempts = attempts
    record.response_code = status_code
    record.status = "SUCCESS" if error is None else "FAILED"
    record.error = error
    if error is not None:
        logger.warning(
            "告警通知失败 alarm=%s attempts=%d error=%s", alarm.alarm_no, attempts, error
        )
    db.add(record)
    await db.flush()
    return record
