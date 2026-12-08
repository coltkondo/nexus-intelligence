from datetime import datetime

from geoalchemy2 import Geometry, WKBElement
from sqlalchemy import (
    BigInteger,
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    ForeignKeyConstraint,
    Identity,
    Index,
    Integer,
    String,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.models import Base


class SkylineRegion(Base):
    __tablename__ = "skyline_regions"

    slug: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(96))
    latitude: Mapped[float] = mapped_column(Float)
    longitude: Mapped[float] = mapped_column(Float)
    radius_nm: Mapped[int] = mapped_column(Integer)
    enabled: Mapped[bool] = mapped_column(Boolean)
    last_attempt_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    source_generated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True)
    )
    last_error: Mapped[str | None] = mapped_column(String(64))
    consecutive_failures: Mapped[int] = mapped_column(Integer, server_default="0")
    last_invalid_count: Mapped[int | None] = mapped_column(Integer)


class SkylineAircraft(Base):
    __tablename__ = "skyline_aircraft"

    identifier: Mapped[str] = mapped_column(String(7), primary_key=True)
    first_collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    last_collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), index=True
    )


class SkylinePosition(Base):
    __tablename__ = "skyline_positions"
    __table_args__ = (
        Index("ix_skyline_positions_location", "location", postgresql_using="gist"),
        # Airport proximity analytics compare geodesic distances.
        Index(
            "ix_nexus_skyline_positions_geography",
            text("(location::geography)"),
            postgresql_using="gist",
        ),
    )

    identifier: Mapped[str] = mapped_column(
        ForeignKey("nexus.skyline_aircraft.identifier"), primary_key=True
    )
    observed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True, index=True
    )
    collected_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    location: Mapped[WKBElement] = mapped_column(
        Geometry("POINT", srid=4326, spatial_index=False)
    )
    callsign: Mapped[str | None] = mapped_column(String(32))
    aircraft_type: Mapped[str | None] = mapped_column(String(12))
    position_source: Mapped[str | None] = mapped_column(String(32))
    barometric_altitude_m: Mapped[float | None] = mapped_column(Float)
    geometric_altitude_m: Mapped[float | None] = mapped_column(Float)
    ground_speed_mps: Mapped[float | None] = mapped_column(Float)
    ground_track_deg: Mapped[float | None] = mapped_column(Float)
    vertical_rate_mps: Mapped[float | None] = mapped_column(Float)
    vertical_rate_source: Mapped[str | None] = mapped_column(String(10))
    on_ground: Mapped[bool | None] = mapped_column(Boolean)


class SkylineLatest(Base):
    __tablename__ = "skyline_latest"
    __table_args__ = (
        ForeignKeyConstraint(
            ["identifier", "observed_at"],
            [
                "nexus.skyline_positions.identifier",
                "nexus.skyline_positions.observed_at",
            ],
            ondelete="CASCADE",
        ),
        Index("ix_skyline_latest_position", "identifier", "observed_at"),
    )

    region_slug: Mapped[str] = mapped_column(
        ForeignKey("nexus.skyline_regions.slug"), primary_key=True
    )
    identifier: Mapped[str] = mapped_column(String(7), primary_key=True)
    observed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class SkylineRegionSnapshot(Base):
    __tablename__ = "skyline_region_snapshots"
    __table_args__ = (
        Index(
            "ix_nexus_skyline_region_snapshots_collected_at",
            "collected_at",
        ),
    )

    region_slug: Mapped[str] = mapped_column(
        ForeignKey("nexus.skyline_regions.slug"), primary_key=True
    )
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), primary_key=True
    )
    total: Mapped[int] = mapped_column(Integer)
    airborne: Mapped[int] = mapped_column(Integer)
    on_ground: Mapped[int] = mapped_column(Integer)
    ground_status_unknown: Mapped[int] = mapped_column(Integer)


class SkylineProviderState(Base):
    __tablename__ = "skyline_provider_state"

    provider: Mapped[str] = mapped_column(String(32), primary_key=True)
    cooldown_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_pruned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SkylineRequest(Base):
    __tablename__ = "skyline_requests"

    id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    provider: Mapped[str] = mapped_column(
        ForeignKey("nexus.skyline_provider_state.provider")
    )
    region_slug: Mapped[str] = mapped_column(ForeignKey("nexus.skyline_regions.slug"))
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        Index("ix_skyline_requests_provider_time", "provider", "requested_at"),
    )
