from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, desc
from collections import Counter
from pydantic import BaseModel
from typing import List, Dict, Any, Optional
from datetime import datetime, timedelta
import numpy as np
import io
import csv
import re

from backend.app.db.session import get_db, AsyncSessionLocal
from backend.app.db.models import ArgoProfile, ArgoMeasurement, ArgoFloat, QueryFeedback
from backend.app.nlp.intent_classifier import intent_classifier
from backend.app.nlp.ner_extractor import ner_extractor
from backend.app.nlp.llm_fallback import llm_fallback
from backend.app.retrieval.sql_builder import sql_builder
from backend.app.ml.lstm_model import forecasting_engine
from backend.app.core.confidence import confidence_evaluator
from backend.app.nlg.template_nlg import template_nlg

router = APIRouter()

class QueryRequest(BaseModel):
    query: str
    session_id: Optional[str] = "default_session"
    filters: Optional[Dict[str, Any]] = None

class FeedbackRequest(BaseModel):
    query_text: str
    classified_intent: str
    user_rating: int
    user_comment: Optional[str] = None


# ─── Existing Query Endpoint (enhanced) ──────────────────────────────────────

@router.post("/query")
async def process_query(req: QueryRequest, db: AsyncSession = Depends(get_db)):
    query_text = req.query.strip()
    if not query_text:
        raise HTTPException(status_code=400, detail="Query cannot be empty")

    intent, intent_confidence = intent_classifier.classify(query_text)
    slots = ner_extractor.extract_entities(query_text)

    # Apply UI filters if provided
    if req.filters:
        if req.filters.get('parameter') and not slots["parameter_was_mentioned"]:
            slots['parameter'] = req.filters['parameter']
        if req.filters.get('region') and req.filters['region'] in ner_extractor.REGION_BOUNDS if hasattr(ner_extractor, 'REGION_BOUNDS') else True:
            pass  # NER already handles region
        if req.filters.get('startDate'):
            slots['start_date'] = req.filters['startDate']
        if req.filters.get('endDate'):
            slots['end_date'] = req.filters['endDate']
        if req.filters.get('minDepth') is not None:
            slots['min_depth'] = float(req.filters['minDepth'])
        if req.filters.get('maxDepth') is not None:
            slots['max_depth'] = float(req.filters['maxDepth'])

    ai_engine = req.filters.get("aiEngine", "vector") if req.filters else "vector"

    # Identify conversational or general inquiries that do not target database querying
    general_words = {
        "hello", "hi", "hey", "who are you", "what is your name", "your directive",
        "creator", "created you", "built you", "how are you", "help", "guide",
        "what is an argo", "how does a float", "explain salinity", "explain temperature",
        "what is salinity", "define salinity", "what is dissolved oxygen", "what is chlorophyll-a"
    }
    q_lower = query_text.lower()
    is_greeting = bool(re.match(r"^(hello|hi|hey)\b", q_lower.strip()))
    is_conversational = (
        is_greeting
        or q_lower.strip(" .!?") in general_words
        or any(
            phrase not in {"hello", "hi", "hey"} and re.search(rf"\b{re.escape(phrase)}\b", q_lower)
            for phrase in general_words
        )
    )
    if slots["region_was_mentioned"] and not is_greeting:
        is_conversational = False

    question_words = {"what", "how", "why", "who", "explain", "describe", "define", "tell me"}
    if any(re.match(rf"^{re.escape(word)}\b", q_lower) for word in question_words) and not slots["region_was_mentioned"]:
        is_conversational = True

    use_llm = (
        ai_engine == "vector"
        or is_conversational
        or (intent == "comparison" and len(slots["regions"]) > 1)
    )

    llm_info = None
    if intent_confidence < 0.65 and not use_llm:
        llm_info = await llm_fallback.fallback_interpret(query_text)
        intent_confidence += llm_info.get("confidence_boost", 0.0)

    # 1. Fetch live or cached data from SQL
    rows = []
    if not is_conversational:
        stmt, base_citations = sql_builder.build_query(slots)
        result = await db.execute(stmt)
        rows = result.all()

    if not rows and not is_conversational and not (
        intent == "comparison" and len(slots["regions"]) > 1
    ):
        profile_count = await db.execute(select(func.count()).select_from(ArgoProfile))
        if (profile_count.scalar() or 0) == 0:
            from backend.scripts.ingest_argo import seed_database
            await seed_database()
            result = await db.execute(stmt)
            rows = result.all()

    wmo_set = set()
    dates, values, pressures, lat_lons = [], [], [], []

    for r in rows:
        wmo_set.add(r.wmo_id)
        dates.append(r.date.strftime("%Y-%m-%d") if r.date else "")
        values.append(r.param_value)
        pressures.append(r.pressure)
        lat_lons.append({"lat": r.latitude, "lon": r.longitude, "wmo_id": r.wmo_id, "location": r.location_name})

    param_name = slots.get("parameter", "temperature")
    unit = "°C" if param_name == "temperature" else ("PSU" if param_name == "salinity" else ("µmol/kg" if param_name == "dissolved_oxygen" else ("mg/m³" if param_name == "chlorophyll" else "dbar")))

    summary_stats = {
        "count": len(values),
        "min_val": round(float(np.min(values)), 2) if values else None,
        "max_val": round(float(np.max(values)), 2) if values else None,
        "mean_val": round(float(np.mean(values)), 2) if values else None,
    }

    depth_values = [float(row.pressure) for row in rows if row.pressure is not None]
    depth_range = (
        f"{min(depth_values):.1f}-{max(depth_values):.1f} dbar"
        if depth_values else "No measurements"
    )
    qc_counts = Counter(
        int(row.param_qc) for row in rows if row.param_qc is not None
    )
    qc_total = sum(qc_counts.values())
    qc_labels = {
        0: "No QC performed",
        1: "Good",
        2: "Probably good",
        3: "Probably bad",
        4: "Bad",
        5: "Value changed",
        6: "Value not used",
        7: "Nominal",
        8: "Interpolated",
        9: "Missing",
    }
    qc_flags = [
        f"QC={flag} {qc_labels.get(flag, 'Unknown')}: {count}/{qc_total} "
        f"({count / qc_total:.0%})"
        for flag, count in sorted(qc_counts.items())
    ]
    qc_status = "; ".join(qc_flags) if qc_flags else "Unavailable for this parameter"
    qc_pass_ratio = qc_counts.get(1, 0) / qc_total if qc_total else None

    profile_groups = {}
    for row in rows:
        profile_groups.setdefault(
            (row.wmo_id, row.cycle_number), []
        ).append(row)

    time_series_rows = [
        min(profile_rows, key=lambda row: row.pressure)
        for profile_rows in profile_groups.values()
        if profile_rows
    ]
    time_series_rows = sorted(
        time_series_rows,
        key=lambda row: (row.date, row.wmo_id, row.cycle_number),
    )[-100:]

    comparison_summaries = []
    if intent == "comparison" and len(slots["regions"]) > 1:
        for region in slots["regions"]:
            region_rows = rows if region == slots["region"] else (
                await db.execute(sql_builder.build_query(slots, region=region)[0])
            ).all()
            region_values = [float(row.param_value) for row in region_rows if row.param_value is not None]
            comparison_summaries.append({
                "region": region,
                "count": len(region_values),
                "min": round(float(np.min(region_values)), 2) if region_values else None,
                "max": round(float(np.max(region_values)), 2) if region_values else None,
                "mean": round(float(np.mean(region_values)), 2) if region_values else None,
            })

    forecast_data = None
    if intent == "forecast" and not is_conversational and time_series_rows:
        forecast_data = forecasting_engine.predict_future_trend(
            [row.param_value for row in time_series_rows[-10:]],
            parameter=param_name,
            unit=unit,
        )

    # Anomaly detection (z-score)
    anomalies = []
    if values and len(values) > 5 and not is_conversational:
        arr = np.array(values, dtype=float)
        mean, std = np.mean(arr), np.std(arr)
        if std > 0:
            for i, (v, p) in enumerate(zip(values, pressures)):
                z = abs((v - mean) / std)
                if z > 2.5:
                    anomalies.append({"index": i, "value": round(v, 2), "pressure": p, "z_score": round(z, 2), "severity": "severe" if z > 3.5 else "mild"})

    conf = confidence_evaluator.compute_confidence(
        profile_count=len(wmo_set),
        intent_confidence=intent_confidence,
        qc_pass_ratio=qc_pass_ratio if qc_pass_ratio is not None else 0.0
    )

    # 2. Flexible response generation
    if use_llm:
        if comparison_summaries:
            context_lines = [
                f"Parameter: {param_name} ({unit}). These are the requested-region database results; "
                "a region with zero observations has no measured result in this dataset."
            ]
            for summary in comparison_summaries:
                if summary["count"]:
                    context_lines.append(
                        f"{summary['region']}: {summary['count']} measurements; "
                        f"minimum {summary['min']} {unit}; maximum {summary['max']} {unit}; "
                        f"mean {summary['mean']} {unit}."
                    )
                else:
                    context_lines.append(f"{summary['region']}: no matching ARGO measurements found.")
            context = "\n".join(context_lines)
        elif rows and not is_conversational:
            context = (
                f"Retrieved {len(rows)} measurements for {param_name} in {slots.get('region') or 'Indian Ocean'}. "
                f"Minimum: {summary_stats['min_val']} {unit}, Maximum: {summary_stats['max_val']} {unit}, Average: {summary_stats['mean_val']} {unit}. "
                f"Covering floats: {', '.join(list(wmo_set)[:5])}."
            )
        elif is_conversational:
            context = "No telemetry context is needed for this conversational question."
        elif rows:
            context = (
                f"Retrieved {len(rows)} measurements for {param_name} in {slots.get('region')}. "
                f"Minimum: {summary_stats['min_val']} {unit}, Maximum: {summary_stats['max_val']} {unit}, "
                f"Average: {summary_stats['mean_val']} {unit}."
            )
        else:
            context = (
                f"No matching ARGO measurements were found for {param_name} in {slots.get('region')}. "
                "The dataset has no measured values for this request, so do not provide numeric results."
            )
            
        answer_text = await llm_fallback.chat(query_text, context)
        intent = "conversational" if is_conversational else intent
    else:
        answer_text = template_nlg.generate_response(
            intent, slots, summary_stats, {}, forecast_data=forecast_data
        )

    data_sources = {row.data_source for row in rows if row.data_source}
    data_source = "LIVE_GDAC" if data_sources == {"LIVE_GDAC"} else ("CACHED" if rows else "NO_MATCH")
    citations = {
        "wmo_ids": list(wmo_set)[:10],
        "total_floats": len(wmo_set),
        "total_measurements": len(rows),
        "region": slots.get("region", "Indian Ocean"),
        "regions": comparison_summaries or [{"region": slots.get("region", "Indian Ocean")}],
        "parameter": param_name.capitalize(),
        "depth_range": depth_range,
        "qc_flags": qc_flags,
        "qc_status": qc_status,
        "qc_pass_ratio": qc_pass_ratio,
        "data_provenance": (
            "ARGO GDAC live measurements via OceanIQ"
            if data_source == "LIVE_GDAC"
            else (
                "OceanIQ cached records; live GDAC measurements are not present in this result."
                if rows else "No matching measurement records were found."
            )
        ),
        "data_source": data_source
    }

    is_depth = (slots.get("min_depth", 0) > 0 or intent == "point_lookup") and rows
    chart_data = None
    if rows:
        latest_profile_rows = max(
            profile_groups.values(),
            key=lambda profile_rows: (
                profile_rows[0].date,
                profile_rows[0].wmo_id,
                profile_rows[0].cycle_number,
            ),
        )
        sorted_depth_rows = sorted(
            latest_profile_rows,
            key=lambda row: row.pressure,
        )
        if len(sorted_depth_rows) > 100:
            sample_indices = np.linspace(
                0, len(sorted_depth_rows) - 1, num=100, dtype=int
            )
            depth_chart_rows = [sorted_depth_rows[index] for index in sample_indices]
        else:
            depth_chart_rows = sorted_depth_rows

        chart_dates = [
            row.date.isoformat() if row.date else ""
            for row in time_series_rows
        ]
        chart_values = [row.param_value for row in time_series_rows]
        depth_values_for_chart = [row.param_value for row in depth_chart_rows]
        chart_pressures = [row.pressure for row in depth_chart_rows]
        chart_data = {
            "type": "depth_profile" if is_depth else "time_series",
            "x": depth_values_for_chart if is_depth else chart_dates,
            "y": chart_pressures if is_depth else chart_values,
            "x_label": f"{param_name.capitalize()} ({unit})" if is_depth else "Date",
            "y_label": "Pressure / Depth (dbar)" if is_depth else f"{param_name.capitalize()} ({unit})",
            "parameter": param_name.capitalize(),
            "unit": unit,
            "date_data": chart_dates,
            "parameter_values": chart_values,
            "depth_parameter_values": depth_values_for_chart,
            "pressure_data": chart_pressures,
            "temperature_data": [row.temperature for row in depth_chart_rows],
            "salinity_data": [row.salinity for row in depth_chart_rows],
            "oxygen_data": [row.dissolved_oxygen for row in depth_chart_rows],
            "chl_data": [row.chlorophyll for row in depth_chart_rows],
        }

    return {
        "query": query_text,
        "intent": intent,
        "confidence": conf,
        "answer": answer_text,
        "slots": slots,
        "citations": citations,
        "chart_data": chart_data,
        "forecast_data": forecast_data,
        "map_points": lat_lons[:50],
        "anomalies": anomalies[:10],
        "llm_fallback_used": (llm_info is not None) or use_llm,
    }



# ─── NEW: Dashboard Stats ─────────────────────────────────────────────────────

def _latest_float_positions_statement():
    latest_profile = select(
        ArgoProfile.wmo_id,
        func.max(ArgoProfile.date).label("max_date")
    ).group_by(ArgoProfile.wmo_id).subquery()

    return select(
        ArgoProfile.wmo_id,
        ArgoProfile.latitude,
        ArgoProfile.longitude,
        ArgoProfile.date,
        ArgoProfile.location_name,
        ArgoProfile.data_source,
    ).join(latest_profile, and_(
        ArgoProfile.wmo_id == latest_profile.c.wmo_id,
        ArgoProfile.date == latest_profile.c.max_date
    )).where(
        ArgoProfile.latitude >= -90,
        ArgoProfile.latitude <= 90,
        ArgoProfile.longitude >= -180,
        ArgoProfile.longitude <= 180,
    )


async def _get_map_float_count(db: AsyncSession):
    positions = _latest_float_positions_statement().subquery()
    return (await db.execute(
        select(func.count()).select_from(positions)
    )).scalar() or 0


@router.get("/stats")
async def get_stats(db: AsyncSession = Depends(get_db)):
    try:
        float_count = (await db.execute(select(func.count()).select_from(ArgoFloat))).scalar() or 0
        profile_count = (await db.execute(select(func.count()).select_from(ArgoProfile))).scalar() or 0
        meas_count = (await db.execute(select(func.count()).select_from(ArgoMeasurement))).scalar() or 0

        active = await _get_map_float_count(db)

        # Distinct regions
        regions_result = await db.execute(
            select(ArgoProfile.location_name).distinct().where(ArgoProfile.location_name.isnot(None)).limit(10)
        )
        regions = [r[0] for r in regions_result.all() if r[0]]

        try:
            from backend.app.live.sync_scheduler import sync_scheduler
            status = sync_scheduler.get_status()
            last_sync = (
                status.get("last_sync_at")
                or ("Syncing..." if status.get("is_syncing") else "Never")
            )
            source = status.get('source', 'CACHED')
            is_syncing = status.get("is_syncing", False)
        except Exception:
            last_sync = "Active"
            source = "CACHED"
            is_syncing = False

        return {
            "total_floats": float_count,
            "total_profiles": profile_count,
            "measurements": meas_count,
            "active_floats": active,
            "last_sync": last_sync,
            "is_syncing": is_syncing,
            "coverage_regions": regions,
            "data_source": source,
        }
    except Exception as e:
        raise HTTPException(status_code=503, detail="Unable to load dashboard statistics.") from e


# ─── NEW: Live Status ─────────────────────────────────────────────────────────

@router.get("/live/status")
async def get_live_status(db: AsyncSession = Depends(get_db)):
    from backend.app.live.sync_scheduler import sync_scheduler

    status = sync_scheduler.get_status()
    float_count = (await db.execute(select(func.count()).select_from(ArgoFloat))).scalar() or 0
    profile_count = (await db.execute(select(func.count()).select_from(ArgoProfile))).scalar() or 0
    active_floats = await _get_map_float_count(db)
    return {
        **status,
        "active_floats": active_floats,
        "total_floats": float_count,
        "total_profiles": profile_count,
    }


# ─── NEW: Trigger Sync ────────────────────────────────────────────────────────

@router.post("/live/sync")
async def trigger_sync():
    from backend.app.live.sync_scheduler import sync_scheduler

    await sync_scheduler.sync_now()
    status = sync_scheduler.get_status()
    if status["last_sync_error"]:
        raise HTTPException(status_code=502, detail=status["last_sync_error"])
    return {
        "status": "completed",
        "message": status["last_sync_message"],
        "records_synced": status["records_synced"],
        "source": status["source"],
    }


# ─── NEW: Live Float Positions ────────────────────────────────────────────────

@router.get("/live/floats")
async def get_live_floats(db: AsyncSession = Depends(get_db)):
    try:
        result = await db.execute(_latest_float_positions_statement())
        floats = []
        cutoff = datetime.utcnow() - timedelta(days=2)
        for row in result.all():
            floats.append({
                "wmo_id": row.wmo_id,
                "lat": row.latitude,
                "lon": row.longitude,
                "last_seen": row.date.strftime("%Y-%m-%d") if row.date else "Unknown",
                "region": row.location_name or "Indian Ocean",
                "data_source": row.data_source or "CACHED",
                "is_active": row.date >= cutoff if row.date else False,
            })
        return floats
    except Exception as e:
        raise HTTPException(
            status_code=503,
            detail="Unable to load float positions.",
        ) from e


# ─── NEW: List All Floats ─────────────────────────────────────────────────────

@router.get("/floats")
async def list_floats(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(ArgoFloat))
    floats = result.scalars().all()
    out = []
    for f in floats:
        count_result = await db.execute(select(func.count()).where(ArgoProfile.wmo_id == f.wmo_id).select_from(ArgoProfile))
        profile_count = count_result.scalar() or 0
        out.append({
            "wmo_id": f.wmo_id,
            "pi_name": f.pi_name,
            "data_center": f.data_center,
            "platform_type": f.platform_type,
            "source": f.source,
            "last_seen_at": f.last_seen_at.isoformat() if f.last_seen_at else None,
            "profile_count": profile_count,
        })
    return out


# ─── NEW: Float Detail ────────────────────────────────────────────────────────

@router.get("/floats/{wmo_id}")
async def get_float(wmo_id: str, db: AsyncSession = Depends(get_db)):
    f = await db.execute(select(ArgoFloat).where(ArgoFloat.wmo_id == wmo_id))
    float_obj = f.scalar_one_or_none()
    if not float_obj:
        raise HTTPException(status_code=404, detail="Float not found")

    profiles_result = await db.execute(
        select(ArgoProfile).where(ArgoProfile.wmo_id == wmo_id).order_by(desc(ArgoProfile.date)).limit(10)
    )
    profiles = profiles_result.scalars().all()

    return {
        "wmo_id": float_obj.wmo_id,
        "pi_name": float_obj.pi_name,
        "data_center": float_obj.data_center,
        "platform_type": float_obj.platform_type,
        "source": float_obj.source,
        "profiles": [{"id": p.id, "cycle": p.cycle_number, "date": p.date.isoformat() if p.date else None, "lat": p.latitude, "lon": p.longitude, "region": p.location_name} for p in profiles],
    }


# ─── NEW: Profiles List ───────────────────────────────────────────────────────

@router.get("/profiles")
async def list_profiles(
    wmo_id: Optional[str] = None,
    region: Optional[str] = None,
    limit: int = Query(50, le=200),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(ArgoProfile).order_by(desc(ArgoProfile.date))
    if wmo_id:
        stmt = stmt.where(ArgoProfile.wmo_id == wmo_id)
    if region:
        stmt = stmt.where(ArgoProfile.location_name.ilike(f"%{region}%"))
    stmt = stmt.limit(limit)

    result = await db.execute(stmt)
    profiles = result.scalars().all()
    return [{"id": p.id, "wmo_id": p.wmo_id, "cycle": p.cycle_number, "date": p.date.isoformat() if p.date else None,
             "lat": p.latitude, "lon": p.longitude, "region": p.location_name, "source": p.data_source} for p in profiles]


# ─── NEW: Profile Detail (with measurements) ──────────────────────────────────

@router.get("/profiles/{profile_id}")
async def get_profile_detail(profile_id: int, db: AsyncSession = Depends(get_db)):
    """Return a single profile with all its depth measurements."""
    profile = await db.get(ArgoProfile, profile_id)
    if not profile:
        raise HTTPException(status_code=404, detail="Profile not found")

    meas_result = await db.execute(
        select(ArgoMeasurement)
        .where(ArgoMeasurement.profile_id == profile_id)
        .order_by(ArgoMeasurement.pressure.asc())
    )
    measurements = meas_result.scalars().all()

    # Build summary stats per parameter
    temps   = [m.temperature for m in measurements if m.temperature is not None]
    sals    = [m.salinity for m in measurements if m.salinity is not None]
    oxygens = [m.dissolved_oxygen for m in measurements if m.dissolved_oxygen is not None]
    chls    = [m.chlorophyll for m in measurements if m.chlorophyll is not None]

    def stats(arr):
        if not arr: return None
        a = np.array(arr)
        return {"min": round(float(a.min()), 3), "max": round(float(a.max()), 3), "mean": round(float(a.mean()), 3)}

    return {
        "id": profile.id,
        "wmo_id": profile.wmo_id,
        "cycle_number": profile.cycle_number,
        "date": profile.date.isoformat() if profile.date else None,
        "latitude": profile.latitude,
        "longitude": profile.longitude,
        "region": profile.location_name,
        "data_mode": profile.data_mode,
        "data_source": profile.data_source,
        "measurement_count": len(measurements),
        "summary": {
            "temperature": stats(temps),
            "salinity": stats(sals),
            "dissolved_oxygen": stats(oxygens),
            "chlorophyll": stats(chls),
        },
        "measurements": [
            {
                "pressure": m.pressure,
                "temperature": m.temperature,
                "temperature_qc": m.temperature_qc,
                "salinity": m.salinity,
                "salinity_qc": m.salinity_qc,
                "dissolved_oxygen": m.dissolved_oxygen,
                "chlorophyll": m.chlorophyll,
            }
            for m in measurements
        ],
    }


# ─── NEW: CSV Export ──────────────────────────────────────────────────────────

@router.get("/export/csv")
async def export_csv(
    parameter: str = Query("temperature"),
    region: Optional[str] = None,
    db: AsyncSession = Depends(get_db)
):
    meas_col = getattr(ArgoMeasurement, parameter, ArgoMeasurement.temperature)
    stmt = select(
        ArgoProfile.wmo_id, ArgoProfile.date, ArgoProfile.latitude, ArgoProfile.longitude,
        ArgoProfile.location_name, ArgoMeasurement.pressure, meas_col.label("param_value")
    ).join(ArgoMeasurement, ArgoProfile.id == ArgoMeasurement.profile_id).where(meas_col.isnot(None))

    if region:
        stmt = stmt.where(ArgoProfile.location_name.ilike(f"%{region}%"))

    stmt = stmt.limit(5000)
    result = await db.execute(stmt)
    rows = result.all()

    def generate():
        output = io.StringIO()
        writer = csv.writer(output)
        writer.writerow(["wmo_id", "date", "latitude", "longitude", "region", "pressure_dbar", parameter])
        yield output.getvalue()
        output.seek(0); output.truncate(0)
        for r in rows:
            writer.writerow([r.wmo_id, r.date, r.latitude, r.longitude, r.location_name, r.pressure, r.param_value])
            yield output.getvalue()
            output.seek(0); output.truncate(0)

    headers = {"Content-Disposition": f'attachment; filename="oceaniq_{parameter}.csv"'}
    return StreamingResponse(generate(), media_type="text/csv", headers=headers)


# ─── NEW: Anomaly Detection ───────────────────────────────────────────────────

@router.get("/anomalies")
async def get_anomalies(
    parameter: str = Query("temperature"),
    threshold: float = Query(2.5),
    db: AsyncSession = Depends(get_db)
):
    meas_col = getattr(ArgoMeasurement, parameter, ArgoMeasurement.temperature)
    stmt = select(
        ArgoProfile.wmo_id, ArgoProfile.date, ArgoProfile.location_name,
        ArgoMeasurement.pressure, meas_col.label("param_value")
    ).join(ArgoMeasurement, ArgoProfile.id == ArgoMeasurement.profile_id).where(meas_col.isnot(None)).limit(2000)

    result = await db.execute(stmt)
    rows = result.all()

    if not rows:
        return []

    values = np.array([r.param_value for r in rows], dtype=float)
    mean, std = np.mean(values), np.std(values)
    if std == 0:
        return []

    z_scores = np.abs((values - mean) / std)
    anomalies = []
    for i, (row, z) in enumerate(zip(rows, z_scores)):
        if z > threshold:
            anomalies.append({
                "wmo_id": row.wmo_id,
                "date": row.date.strftime("%Y-%m-%d") if row.date else None,
                "region": row.location_name,
                "pressure": row.pressure,
                "value": round(row.param_value, 2),
                "z_score": round(float(z), 2),
                "severity": "severe" if z > 3.5 else "mild",
                "parameter": parameter,
            })

    return sorted(anomalies, key=lambda x: x['z_score'], reverse=True)[:20]


# ─── Feedback ────────────────────────────────────────────────────────────────

@router.post("/feedback")
async def record_feedback(req: FeedbackRequest, db: AsyncSession = Depends(get_db)):
    fb = QueryFeedback(
        query_text=req.query_text,
        classified_intent=req.classified_intent,
        user_rating=req.user_rating,
        user_comment=req.user_comment
    )
    db.add(fb)
    await db.commit()
    return {"status": "success", "message": "Feedback recorded successfully"}
