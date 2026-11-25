import os
from contextlib import contextmanager
from functools import lru_cache
from pathlib import Path

from sqlalchemy import JSON, ForeignKey, create_engine, event
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(unique=True)
    password_hash: Mapped[str]
    role: Mapped[str]


class Field(Base):
    __tablename__ = "fields"
    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id"))
    name: Mapped[str]
    crop: Mapped[str]
    orchard_age: Mapped[str]
    soil_type: Mapped[str]
    irrigation_method: Mapped[str]
    area_acres: Mapped[float]
    pump_discharge_lps: Mapped[float]
    lat: Mapped[float]
    lon: Mapped[float]
    depletion_mm: Mapped[float]
    rain_delays_used: Mapped[int] = mapped_column(default=0)


class FieldEvent(Base):
    __tablename__ = "field_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    field_id: Mapped[int] = mapped_column(ForeignKey("fields.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str]
    timestamp: Mapped[str]
    payload: Mapped[dict] = mapped_column(JSON)


class SimulationState(Base):
    __tablename__ = "simulation_state"
    field_id: Mapped[int] = mapped_column(ForeignKey("fields.id", ondelete="CASCADE"), primary_key=True)
    version: Mapped[int] = mapped_column()
    snapshot: Mapped[dict] = mapped_column(JSON)
    active: Mapped[dict] = mapped_column(JSON)

    __mapper_args__ = {"version_id_col": version}


class SeededOrchard(Base):
    __tablename__ = "seeded_orchards"
    key: Mapped[str] = mapped_column(primary_key=True)
    field_id: Mapped[int] = mapped_column(ForeignKey("fields.id", ondelete="CASCADE"), unique=True)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    field_id: Mapped[int] = mapped_column(ForeignKey("fields.id", ondelete="CASCADE"))
    timestamp: Mapped[str]
    title: Mapped[str]
    message: Mapped[str]
    read: Mapped[bool] = mapped_column(default=False)


class RecoveryRequest(Base):
    __tablename__ = "recovery_requests"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), primary_key=True)
    requested_at: Mapped[str]


DEFAULT_DB = Path(__file__).resolve().parents[2] / "irrigation.db"


@lru_cache
def engine_for(url: str):
    engine = create_engine(url)
    if engine.dialect.name == "sqlite":
        @event.listens_for(engine, "connect")
        def enable_foreign_keys(connection, _):
            connection.execute("PRAGMA foreign_keys=ON")
    return engine


def get_engine():
    return engine_for(os.environ.get("DATABASE_URL", f"sqlite:///{DEFAULT_DB}"))


def initialize_db():
    Base.metadata.create_all(get_engine())


@contextmanager
def session_scope():
    with Session(get_engine()) as session, session.begin():
        yield session


def get_session():
    with session_scope() as session:
        yield session
