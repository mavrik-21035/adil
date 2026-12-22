import pytest

from backend.app.live import argo_live_fetcher
from backend.app.live.sync_scheduler import SyncScheduler


@pytest.mark.asyncio
async def test_empty_sync_reports_cached_data_without_claiming_live_success(monkeypatch):
    observed_days_back = []

    async def fetch_no_profiles(days_back):
        observed_days_back.append(days_back)
        return []

    monkeypatch.setattr(argo_live_fetcher, "fetch_profiles", fetch_no_profiles)
    scheduler = SyncScheduler()

    assert await scheduler.sync_now() == 0
    assert observed_days_back == [2]

    status = scheduler.get_status()
    assert status["source"] == "CACHED"
    assert status["last_sync_error"] is None
    assert "No recent live ARGO profiles" in status["last_sync_message"]
    assert status["is_syncing"] is False
    assert status["last_sync_at"].endswith("Z")


@pytest.mark.asyncio
async def test_sync_errors_are_available_in_status(monkeypatch):
    async def fetch_error(days_back):
        raise RuntimeError("GDAC unavailable")

    monkeypatch.setattr(argo_live_fetcher, "fetch_profiles", fetch_error)
    scheduler = SyncScheduler()

    assert await scheduler.sync_now() == 0

    status = scheduler.get_status()
    assert status["source"] == "CACHED"
    assert status["last_sync_error"] == "GDAC unavailable"
    assert status["is_syncing"] is False
