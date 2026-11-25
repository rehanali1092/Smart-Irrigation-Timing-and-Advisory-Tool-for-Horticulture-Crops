from dataclasses import asdict
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import load_config
from app.models.db import Field, FieldEvent, Notification, SeededOrchard, SimulationState, User
from app.services.auth import hash_password
from app.services.simulator_service import CONFIG as SIM_CONFIG, Simulator

SETTINGS = load_config("demo")
LABEL = SETTINGS["data_label"]
PASSWORD = "Demo@1234"
ACCOUNTS = {
    "farmer@demo.pk": "farmer", "farmer2@demo.pk": "farmer",
    "officer@demo.pk": "officer", "admin@demo.pk": "admin",
}
ORCHARDS = (
    ("Demo North Orchard", "farmer@demo.pk", "loam", "mature", "flood"),
    ("Demo East Orchard", "farmer@demo.pk", "sandy", "young", "drip"),
    ("Demo South Orchard", "farmer2@demo.pk", "clay", "medium", "sprinkler"),
    ("Demo West Orchard", "farmer2@demo.pk", "loam", "young", "drip"),
)


def add_event(database, field_id, kind, timestamp, payload):
    database.add(FieldEvent(field_id=field_id, kind=kind, timestamp=timestamp.isoformat(),
                            payload={**payload, "data_source": "demo", "data_label": LABEL}))


def seed_demo(database: Session, *, reset: bool = False) -> None:
    users = {}
    for email, role in ACCOUNTS.items():
        user = database.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, role=role, password_hash=hash_password(PASSWORD))
            database.add(user)
        users[email] = user
    database.flush()
    weather = load_config("weather")
    days = SETTINGS["history_days"]
    start = datetime.now(timezone.utc) - timedelta(days=days)
    for index, (name, email, preset, age, method) in enumerate(ORCHARDS):
        owner_id = users[email].id
        marker = database.get(SeededOrchard, name)
        existing = database.get(Field, marker.field_id) if marker else database.scalar(
            select(Field).where(Field.name == name, Field.owner_id == owner_id).order_by(Field.id)
        )
        if existing is not None:
            if marker is None:
                database.add(SeededOrchard(key=name, field_id=existing.id))
            if not reset:
                continue
            database.execute(delete(FieldEvent).where(FieldEvent.field_id == existing.id))
            database.execute(delete(Notification).where(Notification.field_id == existing.id))
            database.execute(delete(SimulationState).where(SimulationState.field_id == existing.id))
            field = existing
            field.name, field.owner_id = name, owner_id
        else:
            field = Field(name=name, owner_id=owner_id)
            database.add(field)
        field.crop, field.orchard_age = "citrus", age
        field.soil_type, field.irrigation_method = SIM_CONFIG["soils"][preset], method
        field.area_acres = SETTINGS["area_acres"]
        field.pump_discharge_lps = SETTINGS["pump_discharge_lps"]
        field.lat, field.lon = weather["latitude"], weather["longitude"]
        field.rain_delays_used = 0
        sim = Simulator(preset, start=start, age=age, seed=index)
        fraction = load_config("crops")["citrus"]["depletion_fraction"]
        field.depletion_mm = sim.depletion_mm
        database.flush()
        if marker is None and existing is None:
            database.add(SeededOrchard(key=name, field_id=field.id))
        for _ in range(days):
            irrigation = sim.depletion_mm if sim.depletion_mm >= sim.taw * fraction else 0
            reading = sim.advance(elapsed=timedelta(days=1), net_irrigation_mm=irrigation)
            payload = asdict(reading)
            payload.pop("timestamp")
            add_event(database, field.id, "reading", sim.timestamp, payload)
            if irrigation:
                add_event(database, field.id, "irrigation", sim.timestamp, {"net_mm": irrigation})
        field.depletion_mm = sim.depletion_mm
