from dataclasses import asdict
from datetime import date, datetime, timezone
from math import isfinite
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Response
from pydantic import BaseModel, ConfigDict, Field as Input, field_validator, model_validator
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm.exc import StaleDataError

from app.core.advisory import CROPS, METHODS, SOILS
from app.core.water_balance import daily_depletion, total_available_water
from app.core.units import UNITS, litres_per_acre
from app.ml.predictor import compare
from app.models.db import Field, FieldEvent, Notification, RecoveryRequest, SimulationState, User
from app.services.auth import (
    Actor, Database, DUMMY_HASH, hash_password, issue_token, unauthorized, verify_password,
)
from app.services.demo import LABEL, add_event, seed_demo
from app.services.field_advice import advisory_weather, evaluate_field, events_for, soil_parameters, weather
from app.services.report import make_report
from app.services.scenarios import CONFIG as SCENARIOS, SimulationInput, run_event
from app.services.weather import CONFIG as WEATHER_CONFIG

router = APIRouter()


class Login(BaseModel):
    email: str
    password: str


class PasswordInput(BaseModel):
    password: str

    @field_validator("password")
    @classmethod
    def validate_password(cls, value):
        if not 8 <= len(value.encode()) <= 72:
            raise ValueError("Password must be 8 to 72 UTF-8 bytes")
        return value


class PasswordChange(PasswordInput):
    current_password: str


class RecoveryInput(BaseModel):
    email: str = Input(min_length=1, max_length=254)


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
    owner_id: int | None = Input(default=None, gt=0)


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
    net_mm: float | None = Input(default=None, gt=0)
    litres: float | None = Input(default=None, gt=0)
    runtime_minutes: float | None = Input(default=None, gt=0)
    applied_at: datetime | None = None

    @model_validator(mode="after")
    def validate_record(self):
        if sum(value is not None for value in (self.net_mm, self.litres, self.runtime_minutes)) != 1:
            raise ValueError("Enter exactly one irrigation measurement.")
        if self.applied_at is not None:
            if self.applied_at.utcoffset() is None:
                raise ValueError("Irrigation time must include a time zone.")
            self.applied_at = self.applied_at.astimezone(timezone.utc)
        return self


class LocationInput(BaseModel):
    lat: float = Input(ge=-90, le=90)
    lon: float = Input(ge=-180, le=180)


def visible_field(database, actor, field_id):
    field = database.get(Field, field_id)
    if field is None or (actor.role == "farmer" and field.owner_id != actor.id):
        raise HTTPException(404, "Field not found")
    return field


def field_view(field):
    keys = ("id", *FieldInput.model_fields)
    return {**{key: getattr(field, key) for key in keys},
            "data_source": "demo", "data_label": LABEL}


@router.post("/auth/login")
def login(body: Login, database: Database):
    user = database.scalar(select(User).where(User.email == body.email.strip().lower()))
    if not verify_password(body.password, user.password_hash if user else DUMMY_HASH) or user is None:
        raise unauthorized()
    return {"access_token": issue_token(user), "token_type": "bearer"}


@router.get("/auth/me")
def me(actor: Actor):
    return {"id": actor.id, "email": actor.email, "role": actor.role}


@router.post("/auth/recovery")
def request_recovery(body: RecoveryInput, database: Database):
    user = database.scalar(select(User).where(User.email == body.email.strip().lower()))
    if user and user.role != "admin" and not database.get(RecoveryRequest, user.id):
        try:
            with database.begin_nested():
                database.add(RecoveryRequest(user_id=user.id, requested_at=datetime.now(timezone.utc).isoformat()))
                database.flush()
        except IntegrityError:
            pass
    return {"status": "received"}


@router.post("/auth/password")
def change_password(body: PasswordChange, actor: Actor, database: Database):
    if not verify_password(body.current_password, actor.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    replace_password(database, actor, body.password)
    return {"status": "updated"}


def replace_password(database, user, password):
    user.password_hash = hash_password(password)
    database.execute(delete(RecoveryRequest).where(RecoveryRequest.user_id == user.id))


@router.post("/admin/recovery/{user_id}")
def recover_password(user_id: int, body: PasswordInput, actor: Actor, database: Database):
    if actor.role != "admin":
        raise HTTPException(403, "Admin access required")
    user = database.get(User, user_id)
    if user is None or user.role == "admin" or not database.get(RecoveryRequest, user_id):
        raise HTTPException(404, "Recovery request not found")
    replace_password(database, user, body.password)
    return {"status": "updated"}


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


@router.get("/admin/overview")
def admin_overview(actor: Actor, database: Database):
    if actor.role != "admin":
        raise HTTPException(403, "Admin access required")
    users = database.execute(select(User.id, User.email, User.role).order_by(User.email)).all()
    requests = database.execute(select(User.id, User.email, RecoveryRequest.requested_at)
                                .join(RecoveryRequest).order_by(RecoveryRequest.requested_at.desc())).all()
    reading_count, latest_reading = database.execute(
        select(func.count(FieldEvent.id), func.max(FieldEvent.timestamp))
        .where(FieldEvent.kind == "reading")
    ).one()
    return {
        "users": [{"id": user.id, "email": user.email, "role": user.role} for user in users],
        "recovery_requests": [{"id": row.id, "email": row.email, "requested_at": row.requested_at}
                              for row in requests],
        "orchard_count": database.scalar(select(func.count(Field.id))),
        "reading_count": reading_count,
        "last_reading_at": latest_reading,
        "data_label": LABEL,
    }


@router.get("/fields")
def fields(actor: Actor, database: Database):
    query = select(Field).order_by(Field.id)
    if actor.role == "farmer":
        query = query.where(Field.owner_id == actor.id)
    return [field_view(field) for field in database.scalars(query)]


def require_team(actor):
    if actor.role not in ("officer", "admin"):
        raise HTTPException(403, "Officer or admin access required")


@router.get("/dashboard")
def dashboard(actor: Actor, database: Database):
    require_team(actor)
    fields = database.scalars(select(Field).order_by(Field.id)).all()
    results = []
    for field in fields:
        advice = evaluate_field(database, field)
        sensor_issue = any(alert.startswith(("Sensor", "Stale sensor", "Missing sensor", "Moisture spike"))
                           for alert in advice["alerts"])
        days = advice["days_to_next"]
        if advice["decision"] == "Irrigate now":
            status = "Irrigate now"
        elif sensor_issue:
            status = "Sensor issue"
        elif days is not None and days <= SCENARIOS["irrigate_soon_days"]:
            status = "Irrigate soon"
        else:
            status = "OK"
        results.append({**field_view(field), "status": status, "alerts": advice["alerts"],
                        "last_reading_at": advice["last_reading_at"]})
    return results


@router.post("/fields", status_code=201)
def create_field(body: FieldInput, actor: Actor, database: Database):
    validate_field(body)
    owner_id = field_owner(body, actor, database)
    field = Field(owner_id=owner_id, depletion_mm=0, **body.model_dump(exclude={"owner_id"}))
    database.add(field)
    database.flush()
    return field_view(field)


def validate_field(body):
    if (body.crop not in CROPS or body.orchard_age not in CROPS[body.crop]["ages"]
            or body.soil_type not in SOILS or body.irrigation_method not in METHODS):
        raise HTTPException(422, "Unknown crop, orchard age, soil or irrigation method")


def field_owner(body, actor, database, default=None):
    if body.owner_id is None or body.owner_id == actor.id:
        return default if body.owner_id is None and default is not None else actor.id
    require_team(actor)
    owner = database.get(User, body.owner_id)
    if owner is None or owner.role != "farmer":
        raise HTTPException(422, "Select a farmer account")
    return owner.id


@router.get("/orchard-setup/options")
def orchard_options(actor: Actor, database: Database):
    require_team(actor)
    farmers = database.execute(select(User.id, User.email).where(User.role == "farmer").order_by(User.email))
    return {
        "farmers": [{"id": farmer.id, "email": farmer.email} for farmer in farmers],
        "crops": {key: list(value["ages"]) for key, value in CROPS.items()},
        "soils": list(SOILS), "methods": list(METHODS),
        "location": {"lat": WEATHER_CONFIG["latitude"], "lon": WEATHER_CONFIG["longitude"]},
    }


@router.put("/fields/{field_id}")
def edit_field(field_id: int, body: FieldInput, actor: Actor, database: Database):
    require_team(actor)
    field = visible_field(database, actor, field_id)
    validate_field(body)
    owner_id = field_owner(body, actor, database, default=field.owner_id)
    soil_changed = (body.crop, body.orchard_age, body.soil_type) != (field.crop, field.orchard_age, field.soil_type)
    if soil_changed and database.get(SimulationState, field_id):
        raise HTTPException(409, "Reset the orchard scenario before changing crop, age or soil.")
    old_taw = total_available_water(*soil_parameters(field))
    for key, value in body.model_dump(exclude={"owner_id"}).items():
        setattr(field, key, value)
    field.owner_id = owner_id
    if soil_changed:
        field.depletion_mm *= total_available_water(*soil_parameters(field)) / old_taw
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
def field_weather(field_id: int, actor: Actor, database: Database,
                  source: Literal["demo", "live"] = "demo"):
    field = visible_field(database, actor, field_id)
    if source == "live":
        return asdict(weather.get(demo=False, latitude=field.lat, longitude=field.lon))
    state = database.get(SimulationState, field.id)
    return asdict(advisory_weather(field, state.active if state else {}))


@router.get("/fields/{field_id}/history")
def history(field_id: int, actor: Actor, database: Database,
            limit: int | None = Query(None, ge=1, le=250)):
    visible_field(database, actor, field_id)
    query = events_for(field_id)
    if limit is not None:
        query = query.limit(limit)
    return [{"id": event.id, "kind": event.kind, "timestamp": event.timestamp, **event.payload}
            for event in database.scalars(query)]


@router.post("/sensors/readings", status_code=201)
def ingest(body: ReadingInput, actor: Actor, database: Database):
    visible_field(database, actor, body.field_id)
    add_event(database, body.field_id, "reading", body.timestamp,
              body.model_dump(exclude={"field_id", "timestamp"}))
    return {"status": "recorded", "data_label": LABEL}


@router.post("/fields/{field_id}/irrigation", status_code=201)
def irrigate(field_id: int, body: IrrigationInput, actor: Actor, database: Database):
    field = visible_field(database, actor, field_id)
    state = database.get(SimulationState, field_id)
    now = datetime.now(timezone.utc)
    if state and state.active:
        now = max(now, datetime.fromisoformat(state.active["timestamp"]))
    applied_at = body.applied_at or now
    last_event = database.scalar(events_for(field_id).where(FieldEvent.kind == "irrigation").limit(1))
    latest_sample = database.scalar(events_for(field_id).where(FieldEvent.kind == "reading").limit(1))
    if applied_at > now:
        raise HTTPException(422, "Irrigation time cannot be in the future.")
    if last_event and applied_at < datetime.fromisoformat(last_event.timestamp):
        raise HTTPException(422, "Irrigation time cannot precede the last logged irrigation.")
    advice = evaluate_field(database, field)
    efficiency = METHODS[field.irrigation_method]["efficiency"]
    litres_per_mm = litres_per_acre(1) * field.area_acres
    actual_litres = body.litres
    net_mm = body.net_mm
    if body.runtime_minutes is not None:
        actual_litres = body.runtime_minutes * UNITS["seconds_per_minute"] * field.pump_discharge_lps
    if net_mm is None:
        net_mm = actual_litres / litres_per_mm * efficiency
    else:
        actual_litres = net_mm / efficiency * litres_per_mm
    if not isfinite(actual_litres) or not isfinite(net_mm):
        raise HTTPException(422, "The calculated irrigation amount is too large.")
    fc, wp, depth = soil_parameters(field)
    # Readings after a backdated entry already describe the post-irrigation field.
    affects_balance = latest_sample is None or applied_at >= datetime.fromisoformat(latest_sample.timestamp)
    next_depletion = (daily_depletion(field.depletion_mm, 0, 0, net_mm, total_available_water(fc, wp, depth))
                      if affects_balance else field.depletion_mm)
    changed = database.execute(update(Field).where(
        Field.id == field_id, Field.depletion_mm == field.depletion_mm,
        Field.rain_delays_used == field.rain_delays_used,
    ).values(depletion_mm=next_depletion, rain_delays_used=0 if affects_balance else field.rain_delays_used))
    if not changed.rowcount:
        raise HTTPException(409, "Field changed during irrigation logging. Retry the request.")
    if state and state.active and affects_balance:
        state.active = {**state.active, "delay_active": False, "rain_missed": False}
    recommendation = advice["litres_per_acre"]
    recorded = {"net_mm": net_mm, "applied_litres": actual_litres, "runtime_minutes": body.runtime_minutes,
                "recommended_litres": recommendation * field.area_acres if recommendation is not None else None,
                "recorded_by": actor.id, "affects_balance": affects_balance}
    add_event(database, field_id, "irrigation", applied_at, recorded)
    return {"status": "recorded", "depletion_mm": next_depletion, **recorded, "data_label": LABEL}


@router.get("/fields/{field_id}/advisory")
def field_advisory(field_id: int, actor: Actor, database: Database,
                   weather_source: Literal["demo", "live"] = "demo"):
    return evaluate_field(database, visible_field(database, actor, field_id),
                          live_preview=weather_source == "live")


@router.get("/fields/{field_id}/compare")
def compare_models(field_id: int, actor: Actor, database: Database):
    field = visible_field(database, actor, field_id)
    return compare(field.crop, field.orchard_age, field.soil_type)


@router.get("/fields/{field_id}/report.csv")
def download_report(field_id: int, actor: Actor, database: Database,
                    start: date | None = Query(None, alias="from"),
                    end: date | None = Query(None, alias="to")):
    visible_field(database, actor, field_id)
    if start and end and start > end:
        raise HTTPException(422, "Start date must be on or before end date.")
    return Response(make_report(database, field_id, actor.id, start, end),
                    media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="orchard-{field_id}.csv"'})


@router.get("/simulation/options")
def simulation_options(actor: Actor):
    require_team(actor)
    return {"scenarios": SCENARIOS["options"], "amount_mm": SCENARIOS["manual_water_mm"],
            "data_label": LABEL}


@router.post("/simulation/event")
def simulate(body: SimulationInput, actor: Actor, database: Database):
    require_team(actor)
    field = visible_field(database, actor, body.field_id)
    try:
        return {**run_event(database, field, actor, body), "field": field_view(field)}
    except ValueError as error:
        raise HTTPException(422, str(error))
    except (IntegrityError, StaleDataError):
        raise HTTPException(409, "The orchard changed during simulation. Refresh and retry.")


@router.get("/notifications")
def notifications(actor: Actor, database: Database):
    entries = database.scalars(select(Notification).where(Notification.user_id == actor.id)
                               .order_by(Notification.id.desc())).all()
    return [{"id": entry.id, "field_id": entry.field_id, "title": entry.title,
             "message": entry.message, "timestamp": entry.timestamp, "read": entry.read,
             "data_source": "demo", "data_label": LABEL} for entry in entries]


@router.post("/notifications/{notification_id}/read")
def read_notification(notification_id: int, actor: Actor, database: Database):
    entry = database.get(Notification, notification_id)
    if entry is None or entry.user_id != actor.id:
        raise HTTPException(404, "Notification not found")
    entry.read = True
    return {"id": entry.id, "read": True}


@router.post("/admin/reset-demo")
def reset_demo(actor: Actor, database: Database):
    if actor.role != "admin":
        raise HTTPException(403, "Admin access required")
    seed_demo(database, reset=True)
    return {"status": "reset", "data_label": LABEL}
