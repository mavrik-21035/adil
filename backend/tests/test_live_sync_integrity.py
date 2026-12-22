from datetime import datetime, timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from backend.app.api import routes
from backend.app.db import session as db_session
from backend.app.db.models import ArgoFloat, ArgoMeasurement, ArgoProfile
from backend.app.db.session import Base
from backend.app.live import argo_live_fetcher
from backend.app.live.sync_scheduler import SyncScheduler
from backend.app.live.argo_live_fetcher import _integer_or_none, _number_or_none


async def _create_test_database():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)
    return engine, session_factory


@pytest.mark.asyncio
async def test_sync_updates_existing_float_by_wmo_id(monkeypatch):
    engine, session_factory = await _create_test_database()
    observed_at = datetime.utcnow() - timedelta(days=1)
    async with session_factory() as session:
        float_record = ArgoFloat(wmo_id="1900001", source="CACHED")
        session.add(float_record)
        await session.flush()
        cached_profile = ArgoProfile(
            wmo_id="1900001",
            cycle_number=1,
            date=observed_at - timedelta(days=10),
            latitude=14.0,
            longitude=64.0,
            data_source="CACHED",
        )
        session.add(cached_profile)
        await session.flush()
        session.add(ArgoMeasurement(
            profile_id=cached_profile.id,
            pressure=10.0,
            temperature=99.0,
            salinity=1.0,
        ))
        await session.commit()

    async def fetch_profiles(days_back):
        assert days_back == 2
        return [{
            "wmo_id": "1900001",
            "cycle_number": 1,
            "date": observed_at,
            "latitude": 15.0,
            "longitude": 65.0,
            "location_name": "Arabian Sea",
            "measurements": [{
                "pressure": 10.0,
                "temperature": 20.0,
                "salinity": 35.0,
            }],
        }]

    monkeypatch.setattr(argo_live_fetcher, "fetch_profiles", fetch_profiles)
    monkeypatch.setattr(db_session, "AsyncSessionLocal", session_factory)
    scheduler = SyncScheduler()

    try:
        assert await scheduler.sync_now() == 1
        assert scheduler.get_status()["last_sync_error"] is None

        async with session_factory() as session:
            float_record = await session.scalar(
                select(ArgoFloat).where(ArgoFloat.wmo_id == "1900001")
            )
            profile = await session.scalar(select(ArgoProfile))
            measurement = await session.scalar(select(ArgoMeasurement))
            profile_count = await session.scalar(
                select(func.count()).select_from(ArgoProfile)
            )

        assert float_record.source == "LIVE_GDAC"
        assert float_record.last_seen_at == observed_at
        assert profile.data_source == "LIVE_GDAC"
        assert profile_count == 1
        assert measurement.temperature == 20.0
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_float_stats_match_the_latest_positions_shown_on_map():
    engine, session_factory = await _create_test_database()
    now = datetime.utcnow()
    async with session_factory() as session:
        session.add_all([
            ArgoFloat(wmo_id="1900001", source="CACHED"),
            ArgoFloat(wmo_id="1900002", source="LIVE_GDAC"),
        ])
        await session.flush()
        session.add_all([
            ArgoProfile(
                wmo_id="1900001",
                cycle_number=1,
                date=now,
                latitude=15.0,
                longitude=65.0,
                data_source="CACHED",
            ),
            ArgoProfile(
                wmo_id="1900002",
                cycle_number=1,
                date=now - timedelta(days=31),
                latitude=16.0,
                longitude=66.0,
                data_source="LIVE_GDAC",
            ),
            ArgoProfile(
                wmo_id="1900002",
                cycle_number=2,
                date=now - timedelta(days=31),
                latitude=16.5,
                longitude=66.5,
                data_source="LIVE_GDAC",
            ),
        ])
        await session.commit()

    try:
        async with session_factory() as session:
            stats = await routes.get_stats(session)
            status = await routes.get_live_status(session)
            map_points = await routes.get_live_floats(session)
            assert stats["active_floats"] == len(map_points) == 3
            assert status["active_floats"] == len(map_points)

            session.add(ArgoProfile(
                wmo_id="1900002",
                cycle_number=3,
                date=now,
                latitude=16.5,
                longitude=66.5,
                data_source="LIVE_GDAC",
            ))
            await session.commit()
            stats = await routes.get_stats(session)
            status = await routes.get_live_status(session)
            map_points = await routes.get_live_floats(session)

        assert stats["active_floats"] == len(map_points) == 2
        assert status["active_floats"] == len(map_points)
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_live_float_endpoint_does_not_return_fabricated_positions():
    class FailedSession:
        async def execute(self, statement):
            raise RuntimeError("database unavailable")

    with pytest.raises(HTTPException) as exc_info:
        await routes.get_live_floats(FailedSession())

    assert exc_info.value.status_code == 503


def test_live_data_parser_preserves_zero_qc_and_discards_nan_values():
    assert _integer_or_none(0) == 0
    assert _integer_or_none(1.0) == 1
    assert _integer_or_none(float("nan")) is None
    assert _number_or_none(float("nan")) is None
