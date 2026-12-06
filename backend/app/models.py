from datetime import datetime

from sqlalchemy import DateTime, MetaData, String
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
