"""Expose the non-sensitive release identity bundled with the application."""

import json
import os
import re
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

MANIFEST_PATH = Path(__file__).with_name("release_manifest.json")
COMMIT_PATTERN = re.compile(r"^[0-9a-f]{7,40}$")


class ReleaseManifest(BaseModel):
    version: str = Field(min_length=1, max_length=32)
    migration: str = Field(pattern=r"^[0-9a-z_]{1,64}$")
    upgrade_from: list[str] = Field(default_factory=list)
    modules: list[str] = Field(min_length=1)
    required_env: list[str] = Field(min_length=1)
    recommended_env: list[str] = Field(default_factory=list)
    known_limitations: list[str] = Field(default_factory=list)


class ReleaseInfo(ReleaseManifest):
    commit: str | None = None
    build_date: str | None = None
    source: Literal["image", "development"] = "development"


def _normalized_commit() -> str | None:
    value = os.environ.get("NEXUS_GIT_COMMIT", "").strip().lower()
    if not value or value == "unknown" or not COMMIT_PATTERN.fullmatch(value):
        return None
    return value


def _normalized_build_date() -> str | None:
    value = os.environ.get("NEXUS_BUILD_DATE", "").strip()
    if not value or value == "unknown":
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed.astimezone(UTC).isoformat().replace("+00:00", "Z")


def _read_manifest() -> ReleaseManifest:
    try:
        payload = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise ValueError("release manifest is unavailable") from error
    return ReleaseManifest.model_validate(payload)


@lru_cache
def load_release_info() -> ReleaseInfo:
    """Return the manifest plus build identity, never environment values."""
    manifest = _read_manifest()
    commit = _normalized_commit()
    build_date = _normalized_build_date()
    return ReleaseInfo(
        **manifest.model_dump(),
        commit=commit,
        build_date=build_date,
        source="image" if commit and build_date else "development",
    )
