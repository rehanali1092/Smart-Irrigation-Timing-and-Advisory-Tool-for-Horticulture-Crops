from dataclasses import replace

import pytest

from app.core.advisory import DEFAULT_POLICY, ForecastDay, advise

# DEMO DATA: synthetic forecast, field and policy inputs for exercising decisions.
DEMO_RAIN = (ForecastDay(2, 8, 30), ForecastDay(2, 0, 30))
DEMO_POLICY = replace(DEFAULT_POLICY, effective_rain_threshold_mm=5,
                      stress_margin_fraction_of_taw=0.10)


def demo_advice(**overrides):
    inputs = dict(crop="citrus", age="medium", soil="loam", method="flood",
                  depletion_mm=39, area_acres=2, discharge_lps=20, forecast=DEMO_RAIN,
                  measured_moisture=0.19, data_source="demo")
    return advise(**(inputs | overrides))


def test_raw_trigger_and_water_estimates():
    result = demo_advice()
    assert result.decision == "Irrigate now"
    assert result.days_to_next == 0
    assert result.net_mm == 39
    assert result.water_mm == pytest.approx(65)
    assert result.litres_per_acre == pytest.approx(65 * 4046.86)
    assert result.pump_minutes == pytest.approx(result.pump_minutes_per_acre * 2)
    assert result.data_label == "DEMO DATA"


def test_forecast_tracks_effective_rain_and_crossing_time():
    result = demo_advice(depletion_mm=35, forecast=(ForecastDay(5, 2, 30),
                                                   ForecastDay(10, 0, 30)))
    assert result.decision == "Wait"
    assert result.days_to_next == pytest.approx(1.5)
    assert result.predicted_moisture == pytest.approx((0.19, 0.18))


def test_adaptive_moisture_trigger():
    result = demo_advice(depletion_mm=0, adaptive_threshold=0.21, measured_moisture=0.20)
    assert result.decision == "Irrigate now"
    assert result.threshold == 0.21
    assert result.net_mm == pytest.approx(30)


def test_heat_raises_alert_and_advances_trigger():
    policy = replace(DEFAULT_POLICY, heat_limit_c=40, heat_trigger_multiplier=0.8)
    result = demo_advice(depletion_mm=33, forecast=(ForecastDay(2, 0, 42),),
                         policy=policy)
    assert result.decision == "Irrigate now"
    assert "Heat stress forecast" in result.alerts


def test_rain_may_delay_once_in_cycle():
    first = demo_advice(policy=DEMO_POLICY)
    assert first.decision == "Wait: rain expected"
    assert first.rain_delays_used == 1
    second = demo_advice(policy=DEMO_POLICY, rain_delays_used=first.rain_delays_used)
    assert second.decision == "Irrigate now"
    assert second.rain_delays_used == 1


@pytest.mark.parametrize("overrides", [
    {"depletion_mm": 47},
    {"depletion_mm": 45},
    {"measured_moisture": 0.16},
    {"forecast": DEMO_RAIN[:1]},
    {"weather_stale": True},
])
def test_rain_delay_blocked_when_safety_cannot_be_established(overrides):
    assert demo_advice(policy=DEMO_POLICY, **overrides).decision == "Irrigate now"


def test_failed_rain_forecast_included_in_reason():
    result = demo_advice(policy=DEMO_POLICY, rain_did_not_arrive=True)
    assert result.decision == "Irrigate now"
    assert "rain did not arrive" in result.reason_en


@pytest.mark.parametrize(("overrides", "alert"), [
    ({"forecast": None}, "Missing or invalid weather forecast"),
    ({"measured_moisture": 2}, "Sensor out of range"),
    ({"sensor_stale": True}, "Stale sensor data"),
    ({"discharge_lps": 0}, "Invalid pump discharge"),
])
def test_fallback_issues(overrides, alert):
    result = demo_advice(**overrides)
    assert result.decision == "Irrigate now"
    assert any(message.startswith(alert) for message in result.alerts)


@pytest.mark.parametrize("field", ["crop", "soil", "age", "method"])
def test_unknown_settings_withhold_water_estimate(field):
    result = demo_advice(**{field: "unknown"})
    assert result.decision == "Check field"
    assert result.water_mm is None
