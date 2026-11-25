from dataclasses import asdict
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, ConfigDict, Field as Input, field_validator
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.core.advisory import CROPS, METHODS, SOILS, advise
from app.core.water_balance import daily_depletion, root_moisture, total_available_water
from app.models.db import Field, FieldEvent, User
from app.services.auth import (
    Actor, Database, DUMMY_HASH, hash_password, issue_token, unauthorized, verify_password,
)
from app.services.demo import LABEL, add_event, seed_demo
from app.services.quality import Reading, check_reading
from app.services.weather import CONFIG as WEATHER_CONFIG, WeatherService

router = APIRouter()
weather = WeatherService()


class Login(BaseModel):
    email: str
    password: str


class UserInput(Login):
    role: Literal["farmer", "officer", "admin"]

    @field_validator("email")
    @classmethod
    def normalize_email(cls, value):
        value = value.strip().lower()
        local, separator, domain = value.partition("@")
        if not separator or not local or not domain or "@" in domain or any(c.isspace() for c in value):
            raise ValueError("Enter a valid email address")
        return value

    @field_validator("password")
    @classmethod
    def validate_password(cls, value):
        if not 8 <= len(value.encode()) <= 72:
            raise ValueError("Password must be 8 to 72 UTF-8 bytes")
        return value


class FieldInput(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False, str_strip_whitespace=True)
    name: str = Input(min_length=1, max_length=120)
    crop: str = "citrus"
    orchard_age: str
    soil_type: str
    irrigation_method: str
    area_acres: float = Input(gt=0)
    pump_discharge_lps: float = Input(gt=0)
    lat: float = Input(default=WEATHER_CONFIG["latitude"], ge=-90, le=90)
    lon: float = Input(default=WEATHER_CONFIG["longitude"], ge=-180, le=180)


class ReadingInput(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    field_id: int
    timestamp: datetime
    moisture_15cm: float
    moisture_30cm: float
    soil_temp_c: float
    air_temp_c: float
    humidity_pct: float

    @field_validator("timestamp")
    @classmethod
    def normalize_time(cls, value):
        if value.utcoffset() is None:
            raise ValueError("Timestamp must include a time zone")
        return value.astimezone(timezone.utc)


class IrrigationInput(BaseModel):
    model_config = ConfigDict(allow_inf_nan=False)
    net_mm: float = Input(gt=0)


class LocationInput(BaseModel):
    lat: float = Input(ge=-90, le=90)
    lon: float = Input(ge=-180, le=180)


def visible_field(database, actor, field_id):
    field = database.get(Field, field_id)
    if field is None or (actor.role == "farmer" and field.owner_id != actor.id):
        raise HTTPException(404, "Field not found")
    return field


def field_view(field):
    keys = ("id", "owner_id", *FieldInput.model_fields)
    return {**{key: getattr(field, key) for key in keys},
            "data_source": "demo", "data_label": LABEL}


def events_for(field_id):
    return select(FieldEvent).where(FieldEvent.field_id == field_id).order_by(
        FieldEvent.timestamp.desc(), FieldEvent.id.desc()
    )


def soil_parameters(field):
    soil = SOILS[field.soil_type]
    return soil["fc"], soil["wp"], CROPS[field.crop]["root_depth_m"]


@router.post("/auth/login")
def login(body: Login, database: Database):
    user = database.scalar(select(User).where(User.email == body.email.strip().lower()))
    if not verify_password(body.password, user.password_hash if user else DUMMY_HASH) or user is None:
        raise unauthorized()
    return {"access_token": issue_token(user), "token_type": "bearer"}


@router.get("/auth/me")
def me(actor: Actor):
    return {"id": actor.id, "email": actor.email, "role": actor.role}


@router.post("/admin/users", status_code=201)
def create_user(body: UserInput, actor: Actor, database: Database):
    if actor.role != "admin":
        raise HTTPException(403, "Admin access required")
    user = User(email=body.email, role=body.role, password_hash=hash_password(body.password))
    database.add(user)
    try:
        database.flush()
    except IntegrityError:
        raise HTTPException(409, "Email is already registered")
    return {"id": user.id, "email": user.email, "role": user.role}


@router.get("/fields")
def fields(actor: Actor, database: Database):
    query = select(Field).order_by(Field.id)
    if actor.role == "farmer":
        query = query.where(Field.owner_id == actor.id)
    return [field_view(field) for field in database.scalars(query)]


@router.post("/fields", status_code=201)
def create_field(body: FieldInput, actor: Actor, database: Database):
    if (body.crop not in CROPS or body.orchard_age not in CROPS[body.crop]["ages"]
            or body.soil_type not in SOILS or body.irrigation_method not in METHODS):
        raise HTTPException(422, "Unknown crop, orchard age, soil or irrigation method")
    field = Field(owner_id=actor.id, depletion_mm=0, **body.model_dump())
    database.add(field)
    database.flush()
    return field_view(field)


@router.get("/fields/{field_id}")
def field_detail(field_id: int, actor: Actor, database: Database):
    return field_view(visible_field(database, actor, field_id))


@router.patch("/fields/{field_id}/location")
def update_location(field_id: int, body: LocationInput, actor: Actor, database: Database):
    field = visible_field(database, actor, field_id)
    field.lat, field.lon = body.lat, body.lon
    return field_view(field)


@router.get("/fields/{field_id}/weather")
def field_weather(field_id: int, actor: Actor, database: Database):
    field = visible_field(database, actor, field_id)
    return asdict(weather.get(latitude=field.lat, longitude=field.lon))


@router.get("/fields/{field_id}/history")
def history(field_id: int, actor: Actor, database: Database):
    visible_field(database, actor, field_id)
    return [{"id": event.id, "kind": event.kind, "timestamp": event.timestamp, **event.payload}
            for event in database.scalars(events_for(field_id))]


@router.post("/sensors/readings", status_code=201)
def ingest(body: ReadingInput, actor: Actor, database: Database):
    visible_field(database, actor, body.field_id)
    add_event(database, body.field_id, "reading", body.timestamp,
              body.model_dump(exclude={"field_id", "timestamp"}))
    return {"status": "recorded", "data_label": LABEL}


@router.post("/fields/{field_id}/irrigation", status_code=201)
def irrigate(field_id: int, body: IrrigationInput, actor: Actor, database: Database):
    field = visible_field(database, actor, field_id)
    fc, wp, depth = soil_parameters(field)
    next_depletion = daily_depletion(field.depletion_mm, 0, 0, body.net_mm,
                                     total_available_water(fc, wp, depth))
    changed = database.execute(update(Field).where(
        Field.id == field_id, Field.depletion_mm == field.depletion_mm,
        Field.rain_delays_used == field.rain_delays_used,
    ).values(depletion_mm=next_depletion, rain_delays_used=0))
    if not changed.rowcount:
        raise HTTPException(409, "Field changed during irrigation logging. Retry the request.")
    add_event(database, field_id, "irrigation", datetime.now(timezone.utc), body.model_dump())
    return {"status": "recorded", "depletion_mm": next_depletion, "data_label": LABEL}


@router.get("/fields/{field_id}/advisory")
def field_advisory(field_id: int, actor: Actor, database: Database):
    field = visible_field(database, actor, field_id)
    fc, wp, depth = soil_parameters(field)
    now = datetime.now(timezone.utc)
    latest_events = database.scalars(events_for(field_id).where(FieldEvent.kind == "reading").limit(2)).all()
    readings = [Reading(timestamp=datetime.fromisoformat(event.timestamp), **event.payload)
                for event in latest_events]
    model_moisture = root_moisture(fc, field.depletion_mm, depth)
    previous = readings[1] if len(readings) > 1 else None
    if previous and check_reading(previous, now=now, model_moisture=model_moisture).alerts:
        previous = None
    wetting = previous is not None and len(readings) > 0 and database.scalar(
        select(FieldEvent.id).where(
            FieldEvent.field_id == field_id, FieldEvent.kind == "irrigation",
            FieldEvent.timestamp > previous.timestamp.isoformat(),
            FieldEvent.timestamp <= readings[0].timestamp.isoformat(),
        ).limit(1)
    ) is not None
    quality = check_reading(readings[0] if readings else None, now=now,
                            model_moisture=model_moisture, previous_good=previous, wetting_event=wetting)
    outlook = weather.get(latitude=field.lat, longitude=field.lon)
    params = dict(crop=field.crop, age=field.orchard_age, soil=field.soil_type,
                  method=field.irrigation_method, depletion_mm=field.depletion_mm,
                  area_acres=field.area_acres, discharge_lps=field.pump_discharge_lps,
                  forecast=outlook.forecast, measured_moisture=None, data_source="demo",
                  weather_stale=outlook.stale, quality=quality)
    used = field.rain_delays_used
    result = advise(**params, rain_delays_used=used)
    if result.rain_delays_used != used:
        changed = database.execute(update(Field).where(
            Field.id == field_id, Field.rain_delays_used == used,
            Field.depletion_mm == field.depletion_mm,
        ).values(rain_delays_used=result.rain_delays_used))
        if not changed.rowcount:
            raise HTTPException(409, "Field changed while generating advice. Retry the request.")
    return {**asdict(result), "reason_ur": None,
            "field_capacity": fc, "wilting_point": wp,
            "last_reading_at": readings[0].timestamp if readings else None}


@router.post("/admin/reset-demo")
def reset_demo(actor: Actor, database: Database):
    if actor.role != "admin":
        raise HTTPException(403, "Admin access required")
    seed_demo(database, reset=True)
    return {"status": "reset", "data_label": LABEL}
