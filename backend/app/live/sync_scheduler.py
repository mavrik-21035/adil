import asyncio
import logging
from datetime import datetime
from typing import Optional

from backend.app.live import argo_live_fetcher

logger = logging.getLogger(__name__)

SYNC_LOOKBACK_DAYS = 2


class SyncScheduler:
    def __init__(self):
        self.last_sync_at: Optional[datetime] = None
        self.records_synced: int = 0
        self.is_running: bool = False
        self.is_syncing: bool = False
        self.source: str = "CACHED"
        self.last_sync_error: Optional[str] = None
        self.last_sync_message: Optional[str] = None
        self._task: Optional[asyncio.Task] = None
        self._sync_lock = asyncio.Lock()
        self.sync_interval_hours: int = 6

    def get_status(self) -> dict:
        now = datetime.utcnow()
        mins_ago = None
        next_sync_in = None
        if self.last_sync_at:
            delta = (now - self.last_sync_at).total_seconds()
            mins_ago = int(delta / 60)
            next_sync_secs = max(0, self.sync_interval_hours * 3600 - delta)
            next_sync_in = int(next_sync_secs / 60)

        return {
            "is_live": self.source == "LIVE_GDAC",
            "is_running": self.is_running,
            "is_syncing": self.is_syncing,
            "last_sync": mins_ago,
            "last_sync_at": (
                self.last_sync_at.isoformat() + "Z" if self.last_sync_at else None
            ),
            "next_sync_in_minutes": next_sync_in,
            "records_synced": self.records_synced,
            "source": self.source,
            "last_sync_error": self.last_sync_error,
            "last_sync_message": self.last_sync_message,
        }

    async def sync_now(self) -> int:
        """Fetch live data and upsert it into DB; return processed profile count."""
        async with self._sync_lock:
            from backend.app.db.session import AsyncSessionLocal
            from backend.app.db.models import ArgoFloat, ArgoProfile, ArgoMeasurement
            from sqlalchemy import delete, select

            logger.info("Starting ARGO live sync...")
            self.is_syncing = True
            self.records_synced = 0
            self.last_sync_error = None
            self.last_sync_message = None

            try:
                profiles = await argo_live_fetcher.fetch_profiles(
                    days_back=SYNC_LOOKBACK_DAYS
                )

                if not profiles:
                    self.source = "CACHED"
                    self.last_sync_message = (
                        "No recent live ARGO profiles were returned; cached data was left unchanged."
                    )
                    logger.info(self.last_sync_message)
                    return 0

                processed_profiles = 0
                async with AsyncSessionLocal() as session:
                    for p in profiles:
                        measurements = [
                            measurement
                            for measurement in p.get('measurements', [])
                            if measurement.get('pressure') is not None
                        ]
                        if not measurements:
                            logger.warning(
                                "Skipping ARGO profile %s with no valid pressure measurements.",
                                p.get('wmo_id'),
                            )
                            continue

                        date_val = p.get('date')
                        if not isinstance(date_val, datetime):
                            raise ValueError(
                                f"Profile {p.get('wmo_id')} has an invalid observation date."
                            )

                        existing_float = await session.scalar(
                            select(ArgoFloat).where(ArgoFloat.wmo_id == p['wmo_id'])
                        )
                        if not existing_float:
                            session.add(ArgoFloat(
                                wmo_id=p['wmo_id'],
                                platform_type="ARGO",
                                pi_name="GDAC",
                                data_center="GDAC",
                                source="LIVE_GDAC",
                                last_seen_at=date_val
                            ))
                        else:
                            existing_float.source = "LIVE_GDAC"
                            if (
                                existing_float.last_seen_at is None
                                or date_val > existing_float.last_seen_at
                            ):
                                existing_float.last_seen_at = date_val
                        await session.flush()

                        stmt = select(ArgoProfile).where(
                            ArgoProfile.wmo_id == p['wmo_id'],
                            ArgoProfile.cycle_number == p['cycle_number']
                        )
                        result = await session.execute(stmt)
                        existing_profile = result.scalar_one_or_none()

                        if not existing_profile:
                            profile_obj = ArgoProfile(
                                wmo_id=p['wmo_id'],
                                cycle_number=p['cycle_number'],
                                date=date_val,
                                latitude=p['latitude'],
                                longitude=p['longitude'],
                                location_name=p.get('location_name', 'Indian Ocean'),
                                data_mode='R',
                                direction='A',
                                data_source='LIVE_GDAC'
                            )
                            session.add(profile_obj)
                            await session.flush()
                        else:
                            existing_profile.date = date_val
                            existing_profile.latitude = p['latitude']
                            existing_profile.longitude = p['longitude']
                            existing_profile.location_name = p.get(
                                'location_name', 'Indian Ocean'
                            )
                            existing_profile.data_mode = p.get('data_mode', 'R')
                            existing_profile.data_source = "LIVE_GDAC"
                            await session.execute(
                                delete(ArgoMeasurement).where(
                                    ArgoMeasurement.profile_id == existing_profile.id
                                )
                            )
                            profile_obj = existing_profile

                        for m in measurements:
                            session.add(ArgoMeasurement(
                                profile_id=profile_obj.id,
                                pressure=m['pressure'],
                                pressure_qc=m.get('pressure_qc'),
                                temperature=m.get('temperature'),
                                temperature_qc=m.get('temperature_qc'),
                                salinity=m.get('salinity'),
                                salinity_qc=m.get('salinity_qc'),
                                dissolved_oxygen=m.get('dissolved_oxygen'),
                                chlorophyll=m.get('chlorophyll'),
                            ))
                        processed_profiles += 1

                    await session.commit()

                self.records_synced = processed_profiles
                if not processed_profiles:
                    self.source = "CACHED"
                    self.last_sync_message = (
                        "No valid live profiles were imported; cached data was left unchanged."
                    )
                    logger.info(self.last_sync_message)
                    return 0

                self.source = "LIVE_GDAC"
                self.last_sync_message = (
                    f"Live sync completed; {processed_profiles} profiles were processed."
                )
                logger.info(self.last_sync_message)
                return processed_profiles

            except Exception as e:
                self.last_sync_error = str(e)
                self.last_sync_message = "Live sync failed; cached data was left unchanged."
                self.source = "CACHED"
                logger.exception("ARGO live sync failed")
                return 0

            finally:
                self.last_sync_at = datetime.utcnow()
                self.is_syncing = False

    async def _run_loop(self):
        """Background loop that syncs every N hours."""
        self.is_running = True
        try:
            # Initial sync on startup
            await asyncio.sleep(5)  # Let server finish starting
            await self.sync_now()

            while True:
                await asyncio.sleep(self.sync_interval_hours * 3600)
                await self.sync_now()
        except asyncio.CancelledError:
            logger.info("Sync scheduler stopped")
        finally:
            self.is_running = False

    def start(self):
        """Start the background sync loop."""
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run_loop())
            logger.info(f"Sync scheduler started (every {self.sync_interval_hours}h)")

    def stop(self):
        """Stop the background sync loop."""
        if self._task and not self._task.done():
            self._task.cancel()
            logger.info("Sync scheduler stopping...")


sync_scheduler = SyncScheduler()
