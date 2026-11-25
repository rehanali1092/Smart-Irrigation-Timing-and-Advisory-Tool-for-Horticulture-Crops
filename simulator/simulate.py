import argparse
import json
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from time import sleep

from app.services.simulator_service import CONFIG, Simulator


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
