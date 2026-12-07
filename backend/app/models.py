from datetime import datetime

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import (
    BigInteger,
    DateTime,
    Float,
    Identity,
    Index,
    Integer,
    MetaData,
    String,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.db import SCHEMA


class Base(DeclarativeBase):
    metadata = MetaData(schema=SCHEMA)


class WorkerRun(Base):
    __tablename__ = "worker_runs"

    job_name: Mapped[str] = mapped_column(String(64), primary_key=True)
    scheduled_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True
    )


class Earthquake(Base):
    __tablename__ = "earthquakes"
    __table_args__ = (
        UniqueConstraint(
            "source_name", "source_event_id", name="uq_earthquakes_source_event"
        ),
        Index("ix_earthquakes_location", "location", postgresql_using="gist"),
        Index("ix_earthquakes_occurred", "occurred_at", "id"),
    )

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    source_event_id: Mapped[str] = mapped_column(String(128))
    source_name: Mapped[str] = mapped_column(String(32))
    event_type: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(String(512))
    place: Mapped[str | None] = mapped_column(String(512))
    location: Mapped[WKBElement] = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=False)
    )
    magnitude: Mapped[float | None] = mapped_column(Float)
    depth_km: Mapped[float | None] = mapped_column(Float)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_updated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    first_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    source_url: Mapped[str] = mapped_column(String(512))
    source_metadata: Mapped[dict] = mapped_column(JSONB)


class CollectionState(Base):
    __tablename__ = "collection_state"

    source_name: Mapped[str] = mapped_column(String(32), primary_key=True)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    feed_generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    consecutive_failures: Mapped[int] = mapped_column(Integer, server_default="0")
    total_failures: Mapped[int] = mapped_column(Integer, server_default="0")
    last_error: Mapped[str | None] = mapped_column(String(64))
    last_event_count: Mapped[int | None] = mapped_column(Integer)
    last_invalid_count: Mapped[int | None] = mapped_column(Integer)
