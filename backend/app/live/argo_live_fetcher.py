import asyncio
import logging
import math
from datetime import datetime, timedelta
from typing import List, Dict, Any

import pandas as pd

logger = logging.getLogger(__name__)


def _number_or_none(value):
    try:
        number = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return number if math.isfinite(number) else None


def _integer_or_none(value):
    number = _number_or_none(value)
    if number is None or not number.is_integer():
        return None
    return int(number)


def _datetime_or_none(value):
    parsed = pd.to_datetime(value, utc=True, errors="coerce")
    if pd.isna(parsed):
        return None
    return parsed.to_pydatetime().replace(tzinfo=None)


async def fetch_profiles(days_back: int = 30) -> List[Dict[str, Any]]:
    """Fetch recent ARGO profiles from GDAC; raise when the fetch itself fails."""
    try:
        import argopy
        from argopy import DataFetcher as ArgoDataFetcher
        
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=days_back)
        
        date_start = start_date.strftime("%Y-%m-%d")
        date_end = end_date.strftime("%Y-%m-%d")
        
        logger.info(f"Fetching ARGO profiles from {date_start} to {date_end} for Indian Ocean region...")
        
        # Indian Ocean region: lon 40-120, lat -30 to 30, pressure 0-1000
        loader = ArgoDataFetcher(src='erddap', progress=False).region([
            40, 120, -30, 30, 0, 1000, date_start, date_end
        ])
        
        # Run in executor to avoid blocking the event loop
        loop = asyncio.get_event_loop()
        ds = await asyncio.wait_for(
            loop.run_in_executor(None, loader.to_xarray),
            timeout=60.0
        )
        
        df = ds.to_dataframe().reset_index()
        profiles = []
        
        # Group by float + cycle
        if 'PLATFORM_NUMBER' in df.columns and 'CYCLE_NUMBER' in df.columns:
            grouped = df.groupby(['PLATFORM_NUMBER', 'CYCLE_NUMBER'])
            for (wmo_id, cycle), group in grouped:
                first_row = group.iloc[0]
                normalized_wmo_id = str(wmo_id).strip()
                cycle_number = _number_or_none(cycle)
                profile_date = _datetime_or_none(first_row.get('TIME'))
                latitude = _number_or_none(first_row.get('LATITUDE'))
                longitude = _number_or_none(first_row.get('LONGITUDE'))
                if (
                    not normalized_wmo_id
                    or normalized_wmo_id.lower() in {'nan', 'none'}
                    or cycle_number is None
                    or profile_date is None
                    or latitude is None
                    or longitude is None
                ):
                    continue

                profile = {
                    'wmo_id': normalized_wmo_id,
                    'cycle_number': int(cycle_number),
                    'date': profile_date,
                    'latitude': latitude,
                    'longitude': longitude,
                    'location_name': _get_region_name(latitude, longitude),
                    'data_mode': 'R',
                    'data_source': 'LIVE_GDAC',
                    'measurements': []
                }
                
                for _, row in group.iterrows():
                    pressure = _number_or_none(row.get('PRES'))
                    if pressure is None:
                        continue
                    meas = {
                        'pressure': pressure,
                        'pressure_qc': _integer_or_none(row.get('PRES_QC')),
                        'temperature': _number_or_none(row.get('TEMP')),
                        'temperature_qc': _integer_or_none(row.get('TEMP_QC')),
                        'salinity': _number_or_none(row.get('PSAL')),
                        'salinity_qc': _integer_or_none(row.get('PSAL_QC')),
                        'dissolved_oxygen': _number_or_none(row.get('DOXY')),
                        'chlorophyll': _number_or_none(row.get('CHLA')),
                    }
                    profile['measurements'].append(meas)
                
                if profile['measurements']:
                    profiles.append(profile)
        
        logger.info(f"Fetched {len(profiles)} real ARGO profiles from GDAC")
        return profiles
        
    except asyncio.TimeoutError:
        logger.warning("ARGO GDAC fetch timed out after 60s — using cached data")
        raise RuntimeError("ARGO GDAC fetch timed out after 60 seconds.")
    except ImportError as e:
        logger.exception("argopy or one of its dependencies could not be imported")
        raise RuntimeError(f"argopy could not be imported: {e}") from e
    except Exception as e:
        logger.exception("ARGO live fetch failed")
        raise RuntimeError(f"ARGO live fetch failed: {e}") from e


async def fetch_float_positions() -> List[Dict[str, Any]]:
    """Returns last known position of each float in the Indian Ocean."""
    try:
        import argopy
        from argopy import DataFetcher as ArgoDataFetcher
        
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=7)
        
        loader = ArgoDataFetcher(src='erddap', progress=False).region([
            40, 120, -30, 30, 0, 10,
            start_date.strftime("%Y-%m-%d"),
            end_date.strftime("%Y-%m-%d")
        ])
        
        loop = asyncio.get_event_loop()
        ds = await asyncio.wait_for(
            loop.run_in_executor(None, loader.to_xarray),
            timeout=45.0
        )
        
        df = ds.to_dataframe().reset_index()
        positions = []
        
        if 'PLATFORM_NUMBER' in df.columns:
            latest = df.sort_values('TIME', ascending=False).groupby('PLATFORM_NUMBER').first().reset_index()
            for _, row in latest.iterrows():
                latitude = _number_or_none(row.get('LATITUDE'))
                longitude = _number_or_none(row.get('LONGITUDE'))
                last_seen = _datetime_or_none(row.get('TIME'))
                wmo_id = str(row.get('PLATFORM_NUMBER', '')).strip()
                if (
                    latitude is None
                    or longitude is None
                    or last_seen is None
                    or not wmo_id
                    or wmo_id.lower() in {'nan', 'none'}
                ):
                    continue
                positions.append({
                    'wmo_id': wmo_id,
                    'lat': latitude,
                    'lon': longitude,
                    'last_seen': last_seen.strftime("%Y-%m-%d"),
                    'region': _get_region_name(latitude, longitude),
                    'data_source': 'LIVE_GDAC',
                    'is_active': True
                })
        
        return positions
    except Exception as e:
        logger.warning(f"Float position fetch failed: {e}")
        return []


def _get_region_name(lat: float, lon: float) -> str:
    """Map coordinates to ocean region name."""
    if 8 <= lat <= 25 and 50 <= lon <= 77:
        return "Arabian Sea"
    elif 5 <= lat <= 22 and 80 <= lon <= 98:
        return "Bay of Bengal"
    elif 7 <= lat <= 14 and 71 <= lon <= 78:
        return "Laccadive Sea"
    elif -5 <= lat <= 5 and 60 <= lon <= 95:
        return "Equatorial Indian Ocean"
    elif 12 <= lat <= 30 and 32 <= lon <= 45:
        return "Red Sea"
    else:
        return "Indian Ocean"
