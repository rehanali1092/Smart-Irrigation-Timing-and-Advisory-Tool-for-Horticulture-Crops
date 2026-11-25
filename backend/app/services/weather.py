import json
from dataclasses import dataclass, replace
from datetime import date, datetime, timezone
from math import isfinite
from pathlib import Path
from time import monotonic

import httpx

from app.config import load_config
from app.core.advisory import ForecastDay
from app.core.units import UNITS

CONFIG = load_config("weather")
FIXTURE = Path(__file__).resolve().parents[3] / "data" / "fixtures" / "weather.json"
URL = "https://api.open-meteo.com/v1/forecast"
DAILY = ("et0_fao_evapotranspiration", "temperature_2m_max", "rain_sum", "showers_sum")
HOURLY = ("temperature_2m", "relative_humidity_2m", "wind_speed_10m",
          "shortwave_radiation", "et0_fao_evapotranspiration", "rain", "showers")
CURRENT = ("temperature_2m", "relative_humidity_2m", "wind_speed_10m", "precipitation")


@dataclass(frozen=True)
class Weather:
    forecast: tuple[ForecastDay, ...]
    payload: dict
    data_source: str
    data_label: str | None = None
    stale: bool = False
    warning: str | None = None
    fetched_at: datetime | None = None
    forecast_kind: str = "standard"


def parse_forecast(payload: dict, source: str) -> Weather:
    daily = payload["daily"]
    dates = [date.fromisoformat(value) for value in daily["time"]]
    if not dates or any((end - start).days != 1 for start, end in zip(dates, dates[1:])):
        raise ValueError("Forecast must contain consecutive dates.")
    hourly = payload["hourly"]
    if not hourly["time"] or any(len(hourly[key]) != len(hourly["time"]) for key in HOURLY):
        raise ValueError("Expected aligned hourly readings.")
    forecast = []
    for et0, tmax, rain, showers, _ in zip(*(daily[key] for key in DAILY), dates, strict=True):
        if not all(isfinite(value) for value in (et0, tmax, rain, showers)):
            raise ValueError("Weather values must be finite.")
        if min(et0, rain, showers) < 0:
            raise ValueError("ET0 and rain must be nonnegative.")
        effective_rain = (rain + showers) * CONFIG["rain_policy"]["effective_fraction"]
        forecast.append(ForecastDay(et0, effective_rain, tmax))
    return Weather(tuple(forecast), payload, source, payload.get("data_label"))


class WeatherService:
    def __init__(self, client: httpx.Client | None = None, *, clock=monotonic):
        self.client = client or httpx.Client(timeout=CONFIG["timeout_seconds"])
        self.clock = clock
        self.cache: dict[tuple[float, float], tuple[float, Weather]] = {}

    def get(self, *, demo: bool = True, latitude: float = CONFIG["latitude"],
            longitude: float = CONFIG["longitude"]) -> Weather:
        if demo:
            return parse_forecast(json.loads(FIXTURE.read_text(encoding="utf-8")), "demo")
        if not (-90 <= latitude <= 90 and -180 <= longitude <= 180):
            raise ValueError("Coordinates are outside the supported range.")
        key = (latitude, longitude)
        cached = self.cache.get(key)
        if cached and self.clock() - cached[0] < CONFIG["cache_minutes"] * UNITS["seconds_per_minute"]:
            return cached[1]
        try:
            response = self.client.get(URL, params={
                "latitude": latitude, "longitude": longitude, "timezone": "auto",
                "forecast_days": CONFIG["forecast_days"],
                "daily": ",".join(DAILY), "hourly": ",".join(HOURLY),
                "current": ",".join(CURRENT),
            })
            response.raise_for_status()
            weather = replace(parse_forecast(response.json(), "live"), fetched_at=datetime.now(timezone.utc))
        except (httpx.HTTPError, ValueError, TypeError, KeyError):
            if cached:
                return replace(cached[1], stale=True, warning="Stale data: showing the last forecast.")
            return Weather((), {}, "live", warning="Weather forecast unavailable.")
        self.cache[key] = (self.clock(), weather)
        return weather
