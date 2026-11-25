import csv
import io
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from sqlalchemy import select

from app.models.db import Notification
from app.services.demo import LABEL
from app.services.field_advice import events_for

REPORT_ZONE = ZoneInfo("Asia/Karachi")
COLUMNS = (
    "timestamp", "kind", "data_label", "moisture_15cm", "moisture_30cm",
    "soil_temp_c", "air_temp_c", "humidity_pct", "net_mm", "effective_mm",
    "applied_litres", "recommended_litres", "runtime_minutes",
    "decision", "reason_en", "threshold", "water_mm", "litres_per_acre", "details",
)


def make_report(database, field_id, user_id, start, end):
    def inside(timestamp):
        day = datetime.fromisoformat(timestamp).astimezone(REPORT_ZONE).date()
        return (start is None or start <= day) and (end is None or day <= end)

    rows = []
    for event in database.scalars(events_for(field_id)):
        if inside(event.timestamp):
            rows.append((event.timestamp, event.kind, event.payload))
    for item in database.scalars(select(Notification).where(
        Notification.field_id == field_id, Notification.user_id == user_id,
    )):
        if inside(item.timestamp):
            rows.append((item.timestamp, "notification", {
                "title": item.title, "message": item.message, "read": item.read,
            }))
    output = io.StringIO(newline="")
    writer = csv.DictWriter(output, fieldnames=COLUMNS)
    writer.writeheader()
    for timestamp, kind, payload in sorted(rows, key=lambda row: row[0], reverse=True):
        values = {key: payload[key] for key in COLUMNS[3:-1] if key in payload}
        for key, value in values.items():
            if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
                values[key] = "'" + value
        writer.writerow({"timestamp": timestamp, "kind": kind, "data_label": LABEL,
                         **values, "details": json.dumps(payload, ensure_ascii=False)})
    return output.getvalue().encode("utf-8-sig")
