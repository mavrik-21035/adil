from typing import Dict, Any, List, Optional, Tuple
from sqlalchemy import select, and_, literal, or_
from backend.app.db.models import ArgoProfile, ArgoMeasurement, ArgoFloat

class SQLBuilder:
    def build_query(self, slots: Dict[str, Any], region: Optional[str] = None) -> Tuple[Any, List[str]]:
        """
        Builds a safe, parameterized SQLAlchemy query based on extracted slots.
        """
        param = slots.get("parameter", "temperature")
        region = region or slots.get("region", "Indian Ocean")
        bounds = slots.get("region_bounds", {}).get(region, slots.get("bounds", {}))
        start_date = slots.get("start_date")
        end_date = slots.get("end_date")
        min_depth = slots.get("min_depth", 0.0)
        max_depth = slots.get("max_depth", 1000.0)

        # Select columns dynamically
        meas_col = getattr(ArgoMeasurement, param, ArgoMeasurement.temperature)
        param_qc_col = getattr(ArgoMeasurement, f"{param}_qc", None)
        param_qc_col = param_qc_col if param_qc_col is not None else literal(None)
        longitude_ranges = bounds.get("longitude_ranges")
        longitude_filter = (
            or_(*[
                and_(ArgoProfile.longitude >= lower, ArgoProfile.longitude <= upper)
                for lower, upper in longitude_ranges
            ])
            if longitude_ranges
            else and_(
                ArgoProfile.longitude >= bounds.get("min_lon", -180.0),
                ArgoProfile.longitude <= bounds.get("max_lon", 180.0),
            )
        )

        stmt = select(
            ArgoProfile.wmo_id,
            ArgoProfile.cycle_number,
            ArgoProfile.date,
            ArgoProfile.latitude,
            ArgoProfile.longitude,
            ArgoProfile.location_name,
            ArgoProfile.data_source,
            ArgoMeasurement.pressure,
            ArgoMeasurement.pressure_qc,
            meas_col.label("param_value"),
            param_qc_col.label("param_qc"),
            ArgoMeasurement.temperature.label("temperature"),
            ArgoMeasurement.salinity.label("salinity"),
            ArgoMeasurement.dissolved_oxygen.label("dissolved_oxygen"),
            ArgoMeasurement.chlorophyll.label("chlorophyll"),
        ).join(
            ArgoMeasurement, ArgoProfile.id == ArgoMeasurement.profile_id
        ).where(
            and_(
                ArgoProfile.latitude >= bounds.get("min_lat", -90.0),
                ArgoProfile.latitude <= bounds.get("max_lat", 90.0),
                longitude_filter,
                ArgoMeasurement.pressure >= min_depth,
                ArgoMeasurement.pressure <= max_depth,
                meas_col.isnot(None)
            )
        ).order_by(ArgoProfile.date.asc(), ArgoMeasurement.pressure.asc())

        citations = [
            f"Region: {region}",
            f"Parameter: {param.capitalize()}",
            f"Requested Depth Range: {min_depth}m - {max_depth}m",
        ]

        return stmt, citations

sql_builder = SQLBuilder()
