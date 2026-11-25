from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field as Input
from sqlalchemy import delete

from app.config import load_config
from app.core.advisory import CROPS, SOILS, DEFAULT_POLICY, ForecastDay
from app.core.water_balance import total_available_water
from app.ml.predictor import calibration_demo
from app.models.db import FieldEvent, Notification, SimulationState
from app.services.demo import LABEL, add_event
from app.services.field_advice import evaluate_field, events_for, reading_from, soil_parameters
from app.services.simulator_service import CONFIG as SIM_CONFIG, Simulator

CONFIG = load_config("scenarios")
TITLES = dict(CONFIG["options"])
SNAPSHOT_FIELDS = ("soil_type", "orchard_age", "depletion_mm", "rain_delays_used")


class SimulationInput(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    field_id: int
    event: Literal[
        "hot_dry", "rain_forecast", "rain_missed", "heat_wave", "clogged", "soil_changes",
        "reset", "rain", "irrigation", "sensor_fault", "soil_preset", "orchard_age", "advance_day", "sensor_tick",
    ]
    amount_mm: float = Input(default=CONFIG["manual_water_mm"], gt=0)
    fault: Literal["stuck", "spike", "dropout"] = "spike"
    preset: Literal["sandy", "loam", "clay"] = "sandy"
    age: Literal["young", "medium", "mature"] = "medium"


def scenario_forecast(et0, tmax, rain=0):
    return [
        asdict(ForecastDay(et0, rain if index == 0 else 0, tmax))
        for index in range(DEFAULT_POLICY.rain_window_days)
    ]


def set_soil(field, soil):
    old_fc, old_wp, depth = soil_parameters(field)
    old_taw = total_available_water(old_fc, old_wp, depth)
    field.soil_type = soil
    fc, wp, depth = soil_parameters(field)
    field.depletion_mm *= total_available_water(fc, wp, depth) / old_taw


def run_event(database, field, actor, body):
    event = body.event
    state = database.get(SimulationState, field.id)
    if event == "reset":
        if state:
            for key, value in state.snapshot.items():
                setattr(field, key, value)
            database.execute(delete(FieldEvent).where(
                FieldEvent.field_id == field.id, FieldEvent.payload["simulation"].as_boolean().is_(True),
            ))
            database.delete(state)
            database.flush()
        return response("Reset scenario", "The orchard was restored to its starting state.",
                        evaluate_field(database, field))
    if event == "clogged" and field.irrigation_method != "drip":
        raise ValueError("Choose an orchard that uses drip irrigation.")
    if state is None:
        state = SimulationState(
            field_id=field.id, snapshot={key: getattr(field, key) for key in SNAPSHOT_FIELDS}, active={},
        )
        database.add(state)

    previous = state.active
    start = datetime.now(timezone.utc)
    if previous:
        start = max(start, datetime.fromisoformat(previous["timestamp"]))
    interval = timedelta(days=1) if event == "advance_day" else timedelta(minutes=SIM_CONFIG["interval_minutes"])
    active = {"timestamp": (start + interval).isoformat(), "forecast": previous.get("forecast")}
    if event not in ("soil_changes", "soil_preset", "orchard_age") and previous.get("calibration"):
        active["calibration"] = previous["calibration"]
    if event not in TITLES and event != "irrigation":
        active["rain_missed"] = previous.get("rain_missed", False)
    if event == "sensor_tick" and previous.get("delay_active"):
        active["delay_active"] = True
    fault = body.fault if event == "sensor_fault" else None
    effective_rain = body.amount_mm if event == "rain" else 0
    irrigation = body.amount_mm if event in ("irrigation", "clogged") else 0
    if event == "clogged":
        irrigation *= CONFIG["clogged_irrigation_fraction"]
    if event in ("soil_changes", "soil_preset"):
        preset = body.preset
        if event == "soil_changes":
            preset = "clay" if field.soil_type == "sand" else "sandy"
        set_soil(field, SIM_CONFIG["soils"][preset])
    if event == "orchard_age":
        if body.age not in CROPS[field.crop]["ages"]:
            raise ValueError("This orchard age is unavailable for the selected crop.")
        field.orchard_age = body.age

    preset = next((name for name, soil in SIM_CONFIG["soils"].items() if soil == field.soil_type), None)
    # Additional library soils use the same simulator with their own water capacity.
    sim = Simulator(preset or "loam", start=start, crop=field.crop, age=field.orchard_age)
    sim.fc, sim.wp, sim.depth = soil_parameters(field)
    sim.taw = total_available_water(sim.fc, sim.wp, sim.depth)
    sim.depletion_mm = field.depletion_mm
    raw = sim.taw * CROPS[field.crop]["depletion_fraction"]
    if event in ("hot_dry", "rain_missed"):
        sim.depletion_mm = max(sim.depletion_mm, raw + sim.taw * CONFIG["dry_margin_fraction_of_taw"])
        active["forecast"] = scenario_forecast(CONFIG["hot_et0_mm"], CONFIG["hot_dry_tmax_c"])
        active["rain_missed"] = event == "rain_missed"
    elif event == "rain_forecast":
        sim.depletion_mm = max(sim.depletion_mm, raw)
        active["forecast"] = scenario_forecast(CONFIG["rain_et0_mm"], CONFIG["rain_tmax_c"],
                                               CONFIG["forecast_effective_rain_mm"])
    elif event == "heat_wave":
        trigger = raw * (DEFAULT_POLICY.heat_trigger_multiplier or 1)
        sim.depletion_mm = max(sim.depletion_mm, (raw + trigger) / 2)
        active["forecast"] = scenario_forecast(CONFIG["hot_et0_mm"], CONFIG["heat_wave_tmax_c"])
    elif event == "advance_day" and previous.get("delay_active"):
        active["rain_missed"] = True
    if event == "rain":
        active["rain_missed"] = False
    if irrigation:
        field.rain_delays_used = 0
        active["rain_missed"] = False

    if fault == "stuck":
        latest = database.scalar(events_for(field.id).where(FieldEvent.kind == "reading").limit(1))
        sim.last_reading = reading_from(latest) if latest else None
    et0 = active["forecast"][0]["et0_mm"] if event == "advance_day" and active["forecast"] else SIM_CONFIG["daily_et0_mm"]
    reading = sim.advance(elapsed=interval, effective_rain_mm=effective_rain,
                          net_irrigation_mm=irrigation, daily_et0_mm=et0, fault=fault)
    field.depletion_mm = sim.depletion_mm
    active["fault"] = fault
    if event == "clogged":
        active["notice_alerts"] = ["Irrigation had little effect. Check emitters or pump."]
    if event == "soil_changes":
        calibration = calibration_demo(field.crop, field.orchard_age, field.soil_type)
        if calibration:
            active["calibration"] = calibration
            active["notice_alerts"] = [
                "Soil behaviour changed. The calibration updated the moisture trigger from "
                f"{calibration['old_threshold']:.1%} to {calibration['new_threshold']:.1%}."
            ]
        else:
            active["notice_alerts"] = ["The soil preset changed. The calibration threshold was retained."]
    state.active = active
    if irrigation:
        add_event(database, field.id, "irrigation", sim.timestamp, {
            "net_mm": irrigation, "requested_mm": body.amount_mm, "simulation": True,
        })
    if effective_rain:
        add_event(database, field.id, "rain", sim.timestamp, {"effective_mm": effective_rain, "simulation": True})
    if reading:
        payload = asdict(reading)
        payload.pop("timestamp")
        add_event(database, field.id, "reading", sim.timestamp, {**payload, "simulation": True})
    database.flush()
    advice = evaluate_field(database, field, current_check=event != "sensor_tick")
    if advice["rain_delays_used"] > field.rain_delays_used:
        field.rain_delays_used = advice["rain_delays_used"]
        state.active = {**active, "delay_active": True}

    title, happened = story(event, body, field)
    result = response(title, happened, advice)
    add_event(database, field.id, "advisory", sim.timestamp, {
        "simulation": True, "decision": advice["decision"], "reason_en": advice["reason_en"],
        "alerts": advice["alerts"], "threshold": advice["threshold"],
        "water_mm": advice["water_mm"], "litres_per_acre": advice["litres_per_acre"],
        "calibration": advice["calibration"],
    })
    recipients = set() if event == "sensor_tick" else {field.owner_id, actor.id}
    for user_id in recipients:
        database.add(Notification(
            user_id=user_id, field_id=field.id, timestamp=datetime.now(timezone.utc).isoformat(),
            title=f"{field.name}: {title}", message=result["reaction"],
        ))
    database.flush()
    return result


def story(event, body, field):
    stories = {
        "hot_dry": ("Hot dry day", "A hot, dry period increased crop water use."),
        "rain_forecast": ("Rain forecast", "Effective rain is forecast within the delay window."),
        "rain_missed": ("Rain did not come", "The expected rain did not reach the orchard."),
        "heat_wave": ("Heat wave", "Forecast temperature crossed the configured heat limit."),
        "clogged": ("Clogged emitter", "Simulated drip irrigation delivered very little water."),
        "soil_changes": ("Soil changes", f"The soil changed to {field.soil_type}. "
                         "A simulated sequence of daily readings was checked for persistent prediction error."),
        "rain": ("Rain added", f"{body.amount_mm:g} mm of effective rain reached the soil."),
        "irrigation": ("Irrigation logged", f"{body.amount_mm:g} mm of net irrigation was logged."),
        "sensor_fault": ("Sensor fault", f"The simulator injected a {body.fault} fault."),
        "soil_preset": ("Soil preset changed", f"The simulated soil changed to {field.soil_type}."),
        "orchard_age": ("Orchard age changed", f"The orchard age group is now {body.age}."),
        "advance_day": ("One day advanced", "The water balance advanced one day."),
        "sensor_tick": ("Sensor sample recorded", "The simulator wrote a new set of sensor values."),
    }
    return stories[event]


def response(title, happened, advice):
    reaction = " ".join((f'{advice["decision"]}. {advice["reason_en"]}', *advice["alerts"]))
    return {"title": title, "happened": happened, "reaction": reaction,
            "advice": advice, "data_label": LABEL}
