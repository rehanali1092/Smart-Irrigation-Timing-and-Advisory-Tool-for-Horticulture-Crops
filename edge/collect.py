"""Validate a calibrated sensor CSV stream for local capture or demo replay."""

import argparse
import csv
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

ROOT = Path(__file__).resolve().parents[1]
with (ROOT / "backend/app/config/quality.json").open() as config:
    RANGES = json.load(config)["ranges"]


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, request, response, code, message, headers, new_url):
        return None


def collect(rows, *, replay=False):
    previous = None
    for index, row in enumerate(rows, start=2):
        try:
            timestamp = datetime.fromisoformat(row["timestamp"])
            if timestamp.utcoffset() is None:
                raise ValueError("timestamp needs a UTC offset")
            if previous is not None and timestamp <= previous:
                raise ValueError("timestamps must increase without duplicates")
            values = {key: float(row[key]) for key in RANGES}
            for key, value in values.items():
                low, high = RANGES[key]
                if not low <= value <= high:
                    raise ValueError(f"{key} outside {low}–{high}")
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"CSV line {index}: {error}") from error
        previous = timestamp
        if replay:
            timestamp = datetime.now(timezone.utc)
        yield {"timestamp": timestamp.astimezone(timezone.utc).isoformat(), **values}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_file", type=argparse.FileType("r", encoding="utf-8-sig"))
    parser.add_argument("--replay-demo", action="store_true", help="Use current timestamps for DEMO DATA")
    parser.add_argument("--api", help="Upload demo samples to this app URL")
    parser.add_argument("--field", type=int, help="Destination demo orchard ID")
    args = parser.parse_args()
    token = os.environ.get("IRRIGATION_TOKEN")
    if args.api and (not args.replay_demo or not args.field or args.field < 1 or not token):
        parser.error("Upload requires --replay-demo, a positive --field, and IRRIGATION_TOKEN.")
    if args.api:
        try:
            url = urlsplit(args.api)
        except ValueError:
            parser.error("Enter a valid app URL.")
        local_http = url.scheme == "http" and url.hostname in ("127.0.0.1", "localhost", "::1")
        if (not url.hostname or url.username or url.password or url.query or url.fragment
                or not (url.scheme == "https" or local_http)):
            parser.error("Use HTTPS for remote upload or HTTP on localhost, with no credentials in the URL.")
    client = build_opener(NoRedirect())
    try:
        for sample in collect(csv.DictReader(args.csv_file), replay=args.replay_demo):
            if args.api:
                request = Request(args.api.rstrip("/") + "/sensors/readings", method="POST",
                                  data=json.dumps({"field_id": args.field, **sample}).encode(),
                                  headers={"Authorization": f"Bearer {token}",
                                           "Content-Type": "application/json"})
                with client.open(request, timeout=10) as response:
                    if response.status != 201:
                        raise ValueError(f"Unexpected upload status: {response.status}")
            print(json.dumps({**sample, "source": "demo" if args.replay_demo else "unverified_input",
                              **({"data_label": "DEMO DATA"} if args.replay_demo else {})}), flush=True)
    except (URLError, ValueError, TimeoutError) as error:
        print(f"Collection stopped: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
