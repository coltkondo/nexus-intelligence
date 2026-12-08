from functools import cache
from pathlib import Path

from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import Engine, create_engine

from app.config import Settings

SCHEMA = "nexus"


def make_engine(
    settings: Settings, *, pool_size: int = 3, max_overflow: int = 1
) -> Engine:
    return create_engine(
        settings.database_url,
        pool_pre_ping=True,
        pool_size=pool_size,
        max_overflow=max_overflow,
        pool_timeout=2,
        connect_args={"connect_timeout": 3},
        hide_parameters=True,
    )


@cache
def expected_schema_heads() -> frozenset[str]:
    root = Path(__file__).resolve().parents[1]
    return frozenset(
        ScriptDirectory.from_config(Config(root / "alembic.ini")).get_heads()
    )
