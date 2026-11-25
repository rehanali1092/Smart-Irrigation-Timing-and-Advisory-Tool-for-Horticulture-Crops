import argparse
import json
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
from math import isfinite
from pathlib import Path
from random import Random
from time import sleep
from typing import Literal

from app.core.advisory import CROPS, SOILS
from app.core.water_balance import crop_et, daily_depletion, root_moisture, total_available_water
from app.services.quality import Reading

CONFIG = json.loads(Path(__file__).with_name("presets.json").read_text(encoding="utf-8"))
Fault = Literal["stuck", "spike", "dropout"]
FAULTS = ("stuck", "spike", "dropout")


class Simulator:
    def __init__(self, preset: str, *, start: datetime, crop: str = "citrus",
                 age: str = "medium", seed: int | None = None):
        if start.utcoffset() is None:
            raise ValueError("Start timestamp must include a time zone.")
        soil = SOILS[CONFIG["soils"][preset]]
        crop_settings = CROPS[crop]
        self.fc = soil["fc"]
        self.wp = soil["wp"]
        self.depth = crop_settings["root_depth_m"]
        self.kc = crop_settings["ages"][age]["kc"]
        self.taw = total_available_water(self.fc, self.wp, self.depth)
        self.depletion_mm = self.taw * CONFIG["initial_depletion_fraction"]
        self.timestamp = start
        self.random = Random(seed)
        self.last_reading: Reading | None = None

    @property
    def model_moisture(self) -> float:
        return root_moisture(self.fc, self.depletion_mm, self.depth)

    def advance(self, *, elapsed: timedelta, effective_rain_mm: float = 0,
                net_irrigation_mm: float = 0, daily_et0_mm: float = CONFIG["daily_et0_mm"],
                fault: Fault | None = None) -> Reading | None:
        if elapsed <= timedelta(0):
            raise ValueError("Elapsed simulation time must be positive.")
        if any(not isfinite(value) or value < 0 for value in (
            effective_rain_mm, net_irrigation_mm, daily_et0_mm
        )):
            raise ValueError("Water inputs must be finite and nonnegative.")
        if fault is not None and fault not in FAULTS:
            raise ValueError(f"Unknown sensor fault: {fault}")
        self.timestamp += elapsed
        etc = crop_et(daily_et0_mm, self.kc) * (elapsed / timedelta(days=1))
        self.depletion_mm = daily_depletion(
            self.depletion_mm, etc, effective_rain_mm, net_irrigation_mm, self.taw
        )
        if fault == "dropout":
            return None
        if fault == "stuck" and self.last_reading is not None:
            return replace(self.last_reading, timestamp=self.timestamp)

        def noisy(value: float, spread: str) -> float:
            amplitude = CONFIG[spread]
            return value + self.random.uniform(-amplitude, amplitude)

        def moisture(offset: float) -> float:
            return min(self.fc, max(self.wp, noisy(self.model_moisture + offset, "moisture_noise")))

        offset = CONFIG["moisture_depth_offset"]
        reading = Reading(
            timestamp=self.timestamp,
            moisture_15cm=moisture(-offset),
            moisture_30cm=moisture(offset),
            soil_temp_c=noisy(CONFIG["soil_temp_c"], "temperature_noise_c"),
            air_temp_c=noisy(CONFIG["air_temp_c"], "temperature_noise_c"),
            humidity_pct=noisy(CONFIG["humidity_pct"], "humidity_noise_pct"),
            data_source="demo",
            data_label=CONFIG["data_label"],
        )
        self.last_reading = reading
        if fault == "spike":
            return replace(reading, moisture_15cm=reading.moisture_15cm + CONFIG["spike_offset"])
        return reading


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate DEMO DATA sensor readings.")
    parser.add_argument("--soil", choices=CONFIG["soils"], default="loam")
    parser.add_argument("--interval-minutes", type=int, default=CONFIG["interval_minutes"])
    parser.add_argument("--loop", action="store_true")
    parser.add_argument("--seed", type=int)
    args = parser.parse_args()
    if args.interval_minutes <= 0:
        parser.error("--interval-minutes must be positive")
    interval = timedelta(minutes=args.interval_minutes)
    simulator = Simulator(args.soil, start=datetime.now(timezone.utc) - interval, seed=args.seed)
    while True:
        reading = simulator.advance(elapsed=interval)
        print(json.dumps(asdict(reading), default=str), flush=True)
        if not args.loop:
            break
        sleep(interval.total_seconds())


if __name__ == "__main__":
    main()
