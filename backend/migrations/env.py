import logging

from alembic import context
from sqlalchemy import create_engine, pool, text

from app import skyline_models  # noqa: F401 - register SKYLINE tables for Alembic
from app.aviation import models as aviation_models  # noqa: F401 - register airport tables
from app.config import Settings
from app.db import SCHEMA
from app.models import Base
from app.storm import models as storm_models  # noqa: F401 - register STORM tables for Alembic

logging.basicConfig(level=logging.INFO)


def include_name(name, type_, parent_names):
    if type_ == "schema":
        return name == SCHEMA
    if type_ == "table":
        return parent_names["schema_name"] == SCHEMA
    return True


def run_migrations():
    options = {
        "target_metadata": Base.metadata,
        "version_table_schema": SCHEMA,
        "include_schemas": True,
        "include_name": include_name,
    }
    if context.is_offline_mode():
        context.configure(dialect_name="postgresql", literal_binds=True, **options)
        with context.begin_transaction():
            context.run_migrations()
        return

    engine = create_engine(
        Settings().database_url,
        poolclass=pool.NullPool,
        connect_args={"connect_timeout": 3},
        hide_parameters=True,
    )
    try:
        with engine.begin() as connection:
            connection.execute(text("SET LOCAL lock_timeout = '30s'"))
            connection.execute(
                text(
                    "SELECT pg_advisory_xact_lock(hashtextextended('nexus.alembic', 0))"
                )
            )
            context.configure(connection=connection, **options)
            with context.begin_transaction():
                context.run_migrations()
    finally:
        engine.dispose()


run_migrations()
