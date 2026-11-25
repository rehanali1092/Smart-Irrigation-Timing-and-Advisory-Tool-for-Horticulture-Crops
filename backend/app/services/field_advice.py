from dataclasses import asdict, replace
from datetime import datetime, timezone

from sqlalchemy import select

from app.core.advisory import CROPS, SOILS, ForecastDay, advise
from app.core.water_balance import crop_et, root_moisture
from app.ml.calibration import SoilFit, predict_water_balance
from app.models.db import FieldEvent, SimulationState
from app.services.quality import QualityResult, Reading, check_reading
from app.services.weather import WeatherService

weather = WeatherService()


def events_for(field_id):
    return select(FieldEvent).where(FieldEvent.field_id == field_id).order_by(
        FieldEvent.timestamp.desc(), FieldEvent.id.desc()
    )


def soil_parameters(field):
    soil = SOILS[field.soil_type]
    return soil["fc"], soil["wp"], CROPS[field.crop]["root_depth_m"]


def reading_from(event):
    values = {key: event.payload[key] for key in Reading.__dataclass_fields__ if key != "timestamp"}
    return Reading(timestamp=datetime.fromisoformat(event.timestamp), **values)


def advisory_weather(field, active):
    outlook = weather.get(latitude=field.lat, longitude=field.lon)
    if active.get("forecast"):
        return replace(
            outlook, forecast=tuple(ForecastDay(**day) for day in active["forecast"]),
            forecast_kind="scenario",
        )
    return outlook


def evaluate_field(database, field, *, current_check=False, live_preview=False):
    state = database.get(SimulationState, field.id)
    active = state.active if state else {}
    now = datetime.now(timezone.utc)
    if active:
        now = max(now, datetime.fromisoformat(active["timestamp"]))
    fc, wp, depth = soil_parameters(field)
    reading_events = database.scalars(events_for(field.id).where(
        FieldEvent.kind == "reading",
    ).limit(2)).all()
    readings = [reading_from(event) for event in reading_events]
    model = root_moisture(fc, field.depletion_mm, depth)
    previous = readings[1] if len(readings) > 1 else None
    if previous and check_reading(previous, now=now, model_moisture=model).alerts:
        previous = None
    wetting = previous is not None and database.scalar(
        select(FieldEvent.id).where(
            FieldEvent.field_id == field.id, FieldEvent.kind.in_(("irrigation", "rain")),
            FieldEvent.timestamp > previous.timestamp.isoformat(),
            FieldEvent.timestamp <= readings[0].timestamp.isoformat(),
        ).limit(1)
    ) is not None
    reading = readings[0] if readings else None
    logged = database.scalar(events_for(field.id).where(
        FieldEvent.kind == "irrigation", FieldEvent.payload["recorded_by"].as_integer().is_not(None),
    ).limit(1))
    awaiting_sample = bool(logged and (reading is None or logged.timestamp >= reading.timestamp.isoformat()))
    if awaiting_sample:
        quality = QualityResult(None, model, ("Awaiting a sensor reading after recorded irrigation; using water balance",))
    elif active.get("fault") == "stuck":
        quality = QualityResult(None, model, ("Sensor reading is stuck; using water balance",))
    else:
        quality = check_reading(
            None if active.get("fault") == "dropout" else reading,
            now=now, model_moisture=model, previous_good=previous, wetting_event=wetting,
        )
        if active.get("fault") == "spike" and not quality.alerts:
            quality = QualityResult(None, model, ("Moisture spike; using water balance",))
    outlook = (weather.get(demo=False, latitude=field.lat, longitude=field.lon)
               if live_preview else advisory_weather(field, active))
    forecast = outlook.forecast
    delays = field.rain_delays_used
    if active.get("delay_active") and not current_check and not live_preview:
        # A refresh displays the same issued decision, while a new simulation event rechecks it.
        delays = max(0, delays - 1)
    calibration = active.get("calibration")
    result = advise(
        crop=field.crop, age=field.orchard_age, soil=field.soil_type,
        method=field.irrigation_method, depletion_mm=field.depletion_mm,
        area_acres=field.area_acres, discharge_lps=field.pump_discharge_lps,
        forecast=forecast, measured_moisture=None, data_source="demo",
        weather_stale=outlook.stale, quality=quality, rain_delays_used=delays,
        rain_did_not_arrive=active.get("rain_missed", False) and not live_preview,
        adaptive_threshold=calibration["new_threshold"] if calibration else None,
    )
    predicted = result.predicted_moisture
    if calibration and forecast and not outlook.stale:
        fit = SoilFit(calibration["field_capacity"], calibration["wilting_point"],
                      calibration["drying_rate"])
        kc = CROPS[field.crop]["ages"][field.orchard_age]["kc"]
        moisture = quality.effective_moisture
        state_predictions = []
        for day in forecast:
            moisture = float(predict_water_balance(fit, moisture, crop_et(day.et0_mm, kc),
                                                   day.effective_rain_mm, 0, depth))
            state_predictions.append(moisture)
        predicted = tuple(state_predictions)
    moisture_change = None
    if logged and not awaiting_sample and quality.observed_moisture is not None:
        before = database.scalar(events_for(field.id).where(
            FieldEvent.kind == "reading", FieldEvent.timestamp <= logged.timestamp,
        ).limit(1))
        if before:
            baseline = check_reading(reading_from(before), now=datetime.fromisoformat(logged.timestamp),
                                     model_moisture=model).observed_moisture
            if baseline is not None:
                moisture_change = quality.observed_moisture - baseline
    return {
        **asdict(result),
        "predicted_moisture": predicted,
        "alerts": [*result.alerts, *active.get("notice_alerts", []),
                   *([outlook.warning] if outlook.warning else [])],
        "forecast_source": outlook.data_source,
        "forecast_fresh": bool(outlook.forecast) and not outlook.stale,
        "preview": live_preview,
        "reason_ur": None,
        "field_capacity": fc,
        "wilting_point": wp,
        "last_reading_at": reading.timestamp if reading else None,
        "root_zone_moisture": quality.effective_moisture,
        "moisture_source": "sensor" if quality.observed_moisture is not None else "model",
        "last_irrigation": {
            "timestamp": logged.timestamp,
            "applied_litres": logged.payload["applied_litres"],
            "recommended_litres": logged.payload["recommended_litres"],
            "moisture_change": moisture_change,
            "response": "awaiting" if awaiting_sample else "available" if quality.observed_moisture is not None else "unavailable",
        } if logged else None,
        "calibration": calibration,
    }
