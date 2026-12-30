"""Application configuration."""
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    APP_NAME: str = "DevFlow API"
    APP_VERSION: str = "1.1.0"
    DEBUG: bool = True

    # Database
    DATABASE_URL: str = "sqlite+aiosqlite:///./devflow.db"

    # CORS
    CORS_ORIGINS: list[str] = [
        "http://localhost:3000",
        "http://127.0.0.1:3000",
    ]

    # WebSocket
    WS_HEARTBEAT_INTERVAL: int = 30

    # Monitoring
    MONITOR_INTERVAL: int = 10  # seconds between health checks

    # Fab 动环模拟采集间隔（秒）；0 表示关闭后台模拟
    FAB_SIM_INTERVAL: int = 15

    # Fab 告警通知（Webhook；URL 为空时仅记录 SKIPPED 通知）
    FAB_WEBHOOK_URL: str = ""
    FAB_WEBHOOK_TIMEOUT: float = 3.0

    # Fab 告警确认 SLA（分钟）与后台扫描间隔（秒，0 关闭）
    FAB_ACK_SLA_MINUTES: int = 15
    FAB_SLA_SCAN_INTERVAL: int = 60

    class Config:
        env_file = ".env"


settings = Settings()
