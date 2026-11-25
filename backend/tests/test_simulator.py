from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from app.core.advisory import advise
from app.services.quality import check_reading
from simulator.simulate import Simulator

# DEMO DATA: synthetic sensor readings and events.
START = datetime(2026, 11, 25, tzinfo=timezone.utc)
INTERVAL = timedelta(minutes=15)


@pytest.mark.parametrize("preset", ["sandy", "loam", "clay"])
def test_presets_dry_and_rewet(preset):
    sim = Simulator(preset, start=START, seed=17)
    initial = sim.model_moisture
    dry = sim.advance(elapsed=timedelta(days=1))
    dried = sim.model_moisture
    assert dried < initial
    assert dry.timestamp == START + timedelta(days=1)
    assert dry.data_source == "demo"
    assert dry.data_label == "DEMO DATA"
    assert sim.wp <= dry.moisture_15cm < dry.moisture_30cm <= sim.fc
    sim.advance(elapsed=INTERVAL, effective_rain_mm=4)
    rained = sim.model_moisture
    assert rained > dried
    sim.advance(elapsed=INTERVAL, net_irrigation_mm=4)
    assert sim.model_moisture > rained


def test_spike_and_wetting_event():
    sim = Simulator("loam", start=START, seed=17)
    good = sim.advance(elapsed=INTERVAL)
    spike = sim.advance(elapsed=INTERVAL, fault="spike")
    args = dict(now=sim.timestamp, model_moisture=sim.model_moisture, previous_good=good)
    result = check_reading(spike, **args)
    assert result.observed_moisture is None
    assert result.effective_moisture == sim.model_moisture
    assert result.alerts == ("Moisture spike: moisture_15cm",)
    assert check_reading(spike, **args, wetting_event=True).alerts == ()


def test_stuck_and_dropout():
    sim = Simulator("loam", start=START, seed=17)
    good = sim.advance(elapsed=INTERVAL)
    stuck = sim.advance(elapsed=INTERVAL, fault="stuck")
    assert stuck == replace(good, timestamp=sim.timestamp)
    assert sim.advance(elapsed=INTERVAL, fault="dropout") is None
    assert sim.timestamp == START + 3 * INTERVAL


@pytest.mark.parametrize(("issue", "alert"), [
    ("missing", "Missing sensor data"),
    ("stale", "Stale sensor data"),
    ("range", "Sensor out of range: humidity_pct"),
    ("future", "Sensor timestamp is in the future"),
])
def test_quality_fallback_reaches_advisory(issue, alert):
    sim = Simulator("loam", start=START, seed=17)
    good = sim.advance(elapsed=INTERVAL)
    reading = {
        "missing": None,
        "stale": replace(good, timestamp=good.timestamp - timedelta(hours=1)),
        "range": replace(good, humidity_pct=101, moisture_15cm=0, moisture_30cm=0),
        "future": replace(good, timestamp=good.timestamp + INTERVAL),
    }[issue]
    quality = check_reading(reading, now=sim.timestamp, model_moisture=sim.model_moisture)
    assert quality.observed_moisture is None
    assert quality.effective_moisture == sim.model_moisture
    result = advise(crop="citrus", age="medium", soil="loam", method="drip",
                    depletion_mm=sim.depletion_mm, area_acres=1, discharge_lps=1,
                    forecast=None, measured_moisture=None, data_source="demo", quality=quality)
    assert result.decision == "Wait"
    assert alert in result.alerts
    assert result.data_label == "DEMO DATA"
