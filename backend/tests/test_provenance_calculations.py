from datetime import datetime

import httpx
import pytest
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from backend.app.db.models import ArgoFloat, ArgoMeasurement, ArgoProfile
from backend.app.db.session import Base, get_db
from backend.app.main import app


@pytest.mark.asyncio
async def test_provenance_uses_observed_depth_and_selected_parameter_qc():
    engine = create_async_engine(
        "sqlite+aiosqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async with engine.begin() as connection:
        await connection.run_sync(Base.metadata.create_all)

    async with session_factory() as session:
        session.add(ArgoFloat(wmo_id="1900001", platform_type="ARGO"))
        await session.flush()
        profile = ArgoProfile(
            wmo_id="1900001",
            cycle_number=1,
            date=datetime(2024, 1, 1),
            latitude=15.0,
            longitude=65.0,
            location_name="Arabian Sea",
            data_mode="R",
            data_source="CACHED",
        )
        session.add(profile)
        await session.flush()
        session.add_all([
            ArgoMeasurement(
                profile_id=profile.id,
                pressure=20.0,
                pressure_qc=1,
                temperature=10.0,
                temperature_qc=1,
                salinity=34.5,
                salinity_qc=1,
                dissolved_oxygen=200.0,
                chlorophyll=0.5,
            ),
            ArgoMeasurement(
                profile_id=profile.id,
                pressure=300.0,
                pressure_qc=1,
                temperature=11.0,
                temperature_qc=1,
                salinity=34.8,
                salinity_qc=3,
                dissolved_oxygen=190.0,
                chlorophyll=0.1,
            ),
        ])
        await session.commit()

    async def override_get_db():
        async with session_factory() as session:
            yield session

    app.dependency_overrides[get_db] = override_get_db
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app),
            base_url="http://test",
        ) as client:
            response = await client.post(
                "/api/v1/query",
                json={
                    "query": "Salinity in Arabian Sea",
                    "filters": {"parameter": "temperature", "aiEngine": "optimus"},
                },
            )
    finally:
        app.dependency_overrides.pop(get_db, None)
        await engine.dispose()

    assert response.status_code == 200
    citations = response.json()["citations"]
    assert citations["parameter"] == "Salinity"
    assert citations["depth_range"] == "20.0-300.0 dbar"
    assert citations["qc_status"] == (
        "QC=1 Good: 1/2 (50%); QC=3 Probably bad: 1/2 (50%)"
    )
    assert citations["qc_pass_ratio"] == 0.5
    assert citations["data_source"] == "CACHED"
    chart_data = response.json()["chart_data"]
    assert len(chart_data["date_data"]) == len(chart_data["parameter_values"]) == 1
    assert chart_data["parameter_values"] == [34.5]
    assert chart_data["pressure_data"] == [20.0, 300.0]
    assert chart_data["depth_parameter_values"] == [34.5, 34.8]
    assert chart_data["temperature_data"] == [10.0, 11.0]
    assert chart_data["salinity_data"] == [34.5, 34.8]
    assert chart_data["oxygen_data"] == [200.0, 190.0]
    assert chart_data["chl_data"] == [0.5, 0.1]
