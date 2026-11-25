from dataclasses import dataclass
from datetime import datetime, timedelta

from app.config import load_config

CONFIG = load_config("quality")
MAX_AGE = timedelta(minutes=CONFIG["max_age_minutes"])
MOISTURE_CHANNELS = ("moisture_15cm", "moisture_30cm")


@dataclass(frozen=True)
class Reading:
    timestamp: datetime
    moisture_15cm: float
    moisture_30cm: float
    soil_temp_c: float
    air_temp_c: float
    humidity_pct: float
    data_source: str
    data_label: str | None = None


@dataclass(frozen=True)
class QualityResult:
    observed_moisture: float | None
    effective_moisture: float
    alerts: tuple[str, ...]


def check_reading(reading: Reading | None, *, now: datetime, model_moisture: float,
                  previous_good: Reading | None = None,
                  wetting_event: bool = False) -> QualityResult:
    """Use timezone-aware timestamps and compare only against an accepted reading."""
    if reading is None:
        return QualityResult(None, model_moisture, ("Missing sensor data",))
    if now.utcoffset() is None or reading.timestamp.utcoffset() is None:
        return QualityResult(None, model_moisture, ("Sensor timestamp requires a time zone",))
    age = now - reading.timestamp
    alerts = []
    if age < timedelta(0):
        alerts.append("Sensor timestamp is in the future")
    elif age > MAX_AGE:
        alerts.append("Stale sensor data")

    for channel, (lower, upper) in CONFIG["ranges"].items():
        if not lower <= getattr(reading, channel) <= upper:
            alerts.append(f"Sensor out of range: {channel}")
    if previous_good and previous_good.timestamp.utcoffset() is not None and not wetting_event and (
        timedelta(0) < reading.timestamp - previous_good.timestamp <= MAX_AGE
    ):
        for channel in MOISTURE_CHANNELS:
            if abs(getattr(reading, channel) - getattr(previous_good, channel)) > CONFIG["moisture_jump"]:
                alerts.append(f"Moisture spike: {channel}")
    if alerts:
        return QualityResult(None, model_moisture, tuple(alerts))
    observed = sum(getattr(reading, channel) for channel in MOISTURE_CHANNELS) / len(MOISTURE_CHANNELS)
    return QualityResult(observed, observed, ())
