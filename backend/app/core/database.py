"""Database engine and session management."""
from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase

from app.core.config import settings

engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    connect_args={"check_same_thread": False},
)

async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


class Base(DeclarativeBase):
    """Declarative base for all models."""

    pass


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    """Dependency that provides a database session."""
    async with async_session() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise


async def init_db() -> None:
    """Create all tables and seed initial data."""
    from app.models.models import Service, Deployment, LogEntry, Alert  # noqa: F401

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    # Seed initial data if empty
    async with async_session() as session:
        from sqlalchemy import select

        result = await session.execute(select(Service).limit(1))
        if result.scalars().first() is None:
            await _seed_data(session)
            await session.commit()


async def _seed_data(session: AsyncSession) -> None:
    """Insert sample data for demonstration."""
    from datetime import datetime, timezone

    from app.models.models import Alert, Deployment, LogEntry, Service

    services = [
        Service(name="API Gateway", url="http://localhost:8000/health", port=8000,
                status="healthy", environment="production"),
        Service(name="Frontend App", url="http://localhost:3000", port=3000,
                status="healthy", environment="production"),
        Service(name="PostgreSQL", url="localhost:5432", port=5432,
                status="healthy", environment="production"),
        Service(name="Redis Cache", url="localhost:6379", port=6379,
                status="degraded", environment="production"),
        Service(name="Worker Queue", url="localhost:9090", port=9090,
                status="unhealthy", environment="staging"),
    ]
    session.add_all(services)
    await session.flush()

    deployments = [
        Deployment(service_id=1, version="v2.4.1", status="success",
                   environment="production", deployed_by="zhang_san",
                   duration=127, created_at=datetime(2026, 7, 16, 14, 30, tzinfo=timezone.utc)),
        Deployment(service_id=1, version="v2.4.0", status="success",
                   environment="production", deployed_by="li_si",
                   duration=98, created_at=datetime(2026, 7, 16, 10, 15, tzinfo=timezone.utc)),
        Deployment(service_id=2, version="v1.8.3", status="success",
                   environment="production", deployed_by="zhang_san",
                   duration=156, created_at=datetime(2026, 7, 16, 9, 0, tzinfo=timezone.utc)),
        Deployment(service_id=1, version="v2.3.9", status="failed",
                   environment="staging", deployed_by="wang_wu",
                   duration=45, created_at=datetime(2026, 7, 15, 22, 30, tzinfo=timezone.utc)),
        Deployment(service_id=3, version="v15.2", status="success",
                   environment="production", deployed_by="li_si",
                   duration=210, created_at=datetime(2026, 7, 15, 18, 0, tzinfo=timezone.utc)),
    ]
    session.add_all(deployments)

    logs = [
        LogEntry(service_id=1, level="INFO", message="Server started on port 8000"),
        LogEntry(service_id=1, level="INFO", message="Health check passed"),
        LogEntry(service_id=2, level="INFO", message="Compiled successfully in 3.2s"),
        LogEntry(service_id=4, level="WARN", message="Memory usage above 80% threshold"),
        LogEntry(service_id=5, level="ERROR", message="Connection refused to upstream service"),
        LogEntry(service_id=3, level="INFO", message="Checkpoint complete at WAL segment 42"),
        LogEntry(service_id=1, level="ERROR", message="Rate limit exceeded for IP 10.0.0.5"),
    ]
    session.add_all(logs)

    alerts = [
        Alert(service_id=4, severity="warning", title="High Memory Usage",
              message="Redis memory usage at 82%, approaching threshold",
              status="active"),
        Alert(service_id=5, severity="critical", title="Service Unreachable",
              message="Worker Queue health check failed 3 consecutive times",
              status="active"),
        Alert(service_id=1, severity="info", title="Rate Limit Warning",
              message="API rate limit triggered for client 10.0.0.5",
              status="resolved"),
    ]
    session.add_all(alerts)

    await _seed_fab_data(session)


async def _seed_fab_data(session: AsyncSession) -> None:
    """Insert Fab facility monitoring seed data (simulated, not real production)."""
    from datetime import datetime, timezone

    from app.models.models import (
        EnvMetric,
        FabAlarm,
        FabAsset,
        FabEquipment,
        ThresholdRule,
    )
    from app.services.fab_service import DEFAULT_THRESHOLD_RULES

    session.add_all([
        FabEquipment(equipment_code="LITH-01", name="光刻机 1 号", equipment_type="LITHO",
                     area="FAB1", state="RUN", vendor="ASML", model="NXE-SIM"),
        FabEquipment(equipment_code="ETCH-01", name="刻蚀机 1 号", equipment_type="ETCH",
                     area="FAB1", state="RUN", vendor="Lam", model="Kiyo-SIM"),
        FabEquipment(equipment_code="ETCH-02", name="刻蚀机 2 号", equipment_type="ETCH",
                     area="FAB1", state="IDLE", vendor="Lam", model="Kiyo-SIM"),
        FabEquipment(equipment_code="CVD-01", name="薄膜沉积 1 号", equipment_type="CVD",
                     area="FAB1", state="RUN", vendor="AMAT", model="Producer-SIM"),
        FabEquipment(equipment_code="CMP-01", name="CMP 抛光机 1 号", equipment_type="CMP",
                     area="FAB2", state="PM", vendor="Ebara", model="F-REX-SIM"),
    ])

    for rule in DEFAULT_THRESHOLD_RULES:
        session.add(ThresholdRule(**rule))

    session.add_all([
        FabAsset(asset_code="EQ-LITH-01", name="光刻机 1 号", asset_type="EQUIPMENT",
                 vendor="ASML", model="NXE-SIM", location="FAB1-光刻区", owner="设备工程",
                 ip_address="10.10.1.11", status="IN_USE", purchase_date="2023-06-01"),
        FabAsset(asset_code="EQ-ETCH-01", name="刻蚀机 1 号", asset_type="EQUIPMENT",
                 vendor="Lam", model="Kiyo-SIM", location="FAB1-刻蚀区", owner="设备工程",
                 ip_address="10.10.1.21", status="IN_USE", purchase_date="2023-06-01"),
        FabAsset(asset_code="SRV-MES-01", name="MES 应用服务器", asset_type="SERVER",
                 vendor="Dell", model="R760", location="机房 A-01 机柜", owner="IT 运维",
                 ip_address="10.10.2.11", status="IN_USE", purchase_date="2023-03-15"),
        FabAsset(asset_code="SRV-EAP-01", name="EAP 采集服务器", asset_type="SERVER",
                 vendor="Dell", model="R760", location="机房 A-02 机柜", owner="IT 运维",
                 ip_address="10.10.2.12", status="IN_USE", purchase_date="2023-03-15"),
        FabAsset(asset_code="NET-FAB1-01", name="FAB1 核心交换机", asset_type="NETWORK",
                 vendor="H3C", model="S6520", location="机房 A-网络机柜", owner="网络组",
                 ip_address="10.10.0.1", status="IN_USE", purchase_date="2022-11-20"),
        FabAsset(asset_code="ENV-CRAC-01", name="精密空调 1 号", asset_type="ENV",
                 vendor="Vertiv", model="PEX-SIM", location="机房 A", owner="厂务",
                 ip_address="10.10.3.11", status="IN_USE", purchase_date="2022-09-01"),
        FabAsset(asset_code="ENV-UPS-01", name="UPS 电源 1 号", asset_type="ENV",
                 vendor="APC", model="Symmetra-SIM", location="机房 A", owner="厂务",
                 ip_address="10.10.3.12", status="IN_USE", purchase_date="2022-09-01"),
    ])

    session.add_all([
        EnvMetric(device_code="TH-01", metric="temperature", value=22.4, unit="℃",
                  collected_at=datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc)),
        EnvMetric(device_code="TH-01", metric="humidity", value=46.0, unit="%RH",
                  collected_at=datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc)),
        EnvMetric(device_code="UPS-01", metric="load_percent", value=53.0, unit="%",
                  collected_at=datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc)),
        EnvMetric(device_code="UPS-01", metric="battery_voltage", value=219.5, unit="V",
                  collected_at=datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc)),
        EnvMetric(device_code="CRAC-01", metric="supply_temp", value=18.3, unit="℃",
                  collected_at=datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc)),
        EnvMetric(device_code="CRAC-01", metric="return_temp", value=25.4, unit="℃",
                  collected_at=datetime(2026, 12, 28, 8, 0, tzinfo=timezone.utc)),
    ])

    # 一条示例未闭环告警，演示 确认→派单→解决→复盘 闭环
    session.add(
        FabAlarm(
            alarm_no="ALM-SEED0001",
            device_code="CRAC-01",
            metric="return_temp",
            title="CRAC-01 精密空调回风温度越限",
            message="设备 CRAC-01 指标 精密空调回风温度(return_temp) 当前值 31.2℃（模拟样例数据），超出阈值 [-, 30.0]℃",
            value=31.2,
            threshold_max=30.0,
            severity="warning",
            status="ACTIVE",
        )
    )
