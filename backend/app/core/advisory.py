from dataclasses import dataclass
from math import isfinite
from typing import Literal, Sequence

from app.config import load_config
from app.core.units import litres_per_acre, pump_minutes
from app.core.water_balance import (
    crop_et, daily_depletion, readily_available_water, root_moisture,
    total_available_water,
)
from app.services.quality import QualityResult

CROPS = load_config("crops")
SOILS = load_config("soils")
METHODS = load_config("methods")


@dataclass(frozen=True)
class ForecastDay:
    et0_mm: float
    effective_rain_mm: float
    tmax_c: float


@dataclass(frozen=True)
class Policy:
    rain_window_days: int
    rain_delay_limit: int
    effective_rain_threshold_mm: float | None
    heat_limit_c: float | None
    heat_trigger_multiplier: float | None
    stress_margin_fraction_of_taw: float


DEFAULT_POLICY = Policy(**{
    key: value for key, value in load_config("thresholds").items() if key != "verify"
})


@dataclass(frozen=True)
class Advisory:
    decision: str
    reason_en: str
    alerts: tuple[str, ...]
    data_source: Literal["demo", "live"]
    data_label: str | None
    rain_delays_used: int
    days_to_next: float | None = None
    net_mm: float | None = None
    water_mm: float | None = None  # Gross application depth.
    litres_per_acre: float | None = None
    pump_minutes: float | None = None  # For the entire field.
    pump_minutes_per_acre: float | None = None
    predicted_moisture: tuple[float, ...] = ()
    threshold: float | None = None


def advise(*, crop: str, age: str, soil: str, method: str, depletion_mm: float,
           area_acres: float, discharge_lps: float,
           forecast: Sequence[ForecastDay] | None, measured_moisture: float | None,
           data_source: Literal["demo", "live"], sensor_stale: bool = False,
           weather_stale: bool = False, adaptive_threshold: float | None = None,
           rain_delays_used: int = 0, rain_did_not_arrive: bool = False,
           policy: Policy = DEFAULT_POLICY, quality: QualityResult | None = None) -> Advisory:
    """Evaluate one decision. Carry returned delay count until logged irrigation."""
    label = "DEMO DATA" if data_source == "demo" else None
    alerts: list[str] = []
    try:
        crop_config = CROPS[crop]
        kc = crop_config["ages"][age]["kc"]
        soil_config = SOILS[soil]
        method_config = METHODS[method]
    except KeyError as error:
        return Advisory("Check field", "Review the crop, orchard age, soil and method.",
                        (f"Unknown field setting: {error}",), data_source, label,
                        rain_delays_used)
    if not isfinite(depletion_mm) or depletion_mm < 0:
        return Advisory("Check field", "Review the current water balance.",
                        ("Invalid depletion",), data_source, label, rain_delays_used)

    if quality is not None:
        alerts.extend(quality.alerts)
        measured_moisture = quality.observed_moisture
    elif sensor_stale:
        alerts.append("Stale sensor data; using water balance")
        measured_moisture = None
    elif measured_moisture is None:
        alerts.append("Missing sensor data; using water balance")
    elif not 0 <= measured_moisture <= 1:
        alerts.append("Sensor out of range; using water balance")
        measured_moisture = None

    if weather_stale:
        alerts.append("Stale weather forecast")
        forecast = None
    elif not forecast or any(
        not all(isfinite(value) for value in (day.et0_mm, day.effective_rain_mm, day.tmax_c))
        or min(day.et0_mm, day.effective_rain_mm) < 0 for day in forecast
    ):
        alerts.append("Missing or invalid weather forecast")
        forecast = None

    fc, wp = soil_config["fc"], soil_config["wp"]
    depth = crop_config["root_depth_m"]
    taw = total_available_water(fc, wp, depth)
    raw = readily_available_water(taw, crop_config["depletion_fraction"])
    depletion = min(depletion_mm, taw)
    trigger = raw
    if forecast and policy.heat_limit_c is not None and any(
        day.tmax_c > policy.heat_limit_c for day in forecast
    ):
        alerts.append("Heat stress forecast")
        if policy.heat_trigger_multiplier is not None:
            trigger *= policy.heat_trigger_multiplier
    threshold = root_moisture(fc, trigger, depth)
    if adaptive_threshold is not None:
        if wp <= adaptive_threshold <= fc:
            threshold = max(threshold, adaptive_threshold)
        else:
            alerts.append("Adaptive moisture threshold out of range")

    moisture_triggered = measured_moisture is not None and measured_moisture < threshold
    due = depletion >= trigger or moisture_triggered
    stress_limit = min(taw, raw + policy.stress_margin_fraction_of_taw * taw)
    stress_moisture = root_moisture(fc, stress_limit, depth)
    # Use the drier estimate when assessing whether it is safe to wait.
    safety_depletion = depletion
    if measured_moisture is not None and measured_moisture < fc:
        safety_depletion = max(
            depletion, total_available_water(fc, measured_moisture, depth)
        )

    predicted = []
    days_to_next = 0.0 if due else None
    projected = depletion
    for index, day in enumerate(forecast or ()):
        change = crop_et(day.et0_mm, kc) - day.effective_rain_mm
        previous = projected
        projected = daily_depletion(previous, crop_et(day.et0_mm, kc),
                                    day.effective_rain_mm, 0, taw)
        predicted.append(root_moisture(fc, projected, depth))
        if days_to_next is None and projected >= trigger and change > 0:
            days_to_next = index + (trigger - previous) / change

    window = (forecast or ())[:policy.rain_window_days]
    # Daily totals cannot establish whether rain precedes daytime drying.
    safe_to_delay = len(window) == policy.rain_window_days and (
        safety_depletion + sum(crop_et(day.et0_mm, kc) for day in window) < stress_limit
    )
    if measured_moisture is not None and measured_moisture <= stress_moisture:
        safe_to_delay = False
    rain_expected = policy.effective_rain_threshold_mm is not None and (
        sum(day.effective_rain_mm for day in window) > policy.effective_rain_threshold_mm
    )
    decision = "Wait"
    reason = "Root-zone moisture remains above the irrigation trigger."
    net = gross = volume = minutes = minutes_per_acre = None
    if due:
        if (rain_expected and safe_to_delay and not rain_did_not_arrive
                and rain_delays_used < policy.rain_delay_limit):
            decision = "Wait: rain expected"
            reason = "Effective rain is forecast and the crop can wait within its stress limit."
            rain_delays_used += 1
            days_to_next = None
        else:
            decision = "Irrigate now"
            trigger_reason = ("Measured moisture is below the trigger." if moisture_triggered
                              else "Root-zone depletion reached the irrigation trigger.")
            reason = f"{trigger_reason} {method_config['message']}"
            if rain_did_not_arrive:
                reason = f"The forecast rain did not arrive. {reason}"
            net = min(taw, safety_depletion) if moisture_triggered else depletion
            gross = net / method_config["efficiency"]
            volume = litres_per_acre(gross)
            if isfinite(discharge_lps) and discharge_lps > 0:
                minutes_per_acre = pump_minutes(volume, discharge_lps)
                if isfinite(area_acres) and area_acres > 0:
                    minutes = minutes_per_acre * area_acres
                else:
                    alerts.append("Invalid field area; total runtime unavailable")
            else:
                alerts.append("Invalid pump discharge; runtime unavailable")
    elif not forecast:
        reason = "Current depletion is below the trigger. Check field conditions and weather again."

    return Advisory(
        decision=decision, reason_en=reason, alerts=tuple(alerts), data_source=data_source,
        data_label=label, rain_delays_used=rain_delays_used, days_to_next=days_to_next,
        net_mm=net, water_mm=gross, litres_per_acre=volume, pump_minutes=minutes,
        pump_minutes_per_acre=minutes_per_acre, predicted_moisture=tuple(predicted),
        threshold=threshold,
    )
