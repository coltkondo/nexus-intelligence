from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field

PROVIDER = "adsb.lol"
ORIGIN = "https://api.adsb.lol"
ATTRIBUTION = "Aircraft data from adsb.lol, available under ODbL 1.0"
LICENSE_URL = "https://opendatacommons.org/licenses/odbl/1-0/"


class RegionConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    slug: Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,31}$")]
    name: Annotated[str, Field(min_length=1, max_length=96)]
    latitude: Annotated[float, Field(ge=-90, le=90)]
    longitude: Annotated[float, Field(ge=-180, le=180)]
    radius_nm: Annotated[int, Field(ge=1, le=250)]


DEFAULT_REGIONS = [
    RegionConfig(
        slug="washington-dc",
        name="Washington metropolitan area",
        latitude=38.9072,
        longitude=-77.0369,
        radius_nm=45,
    ),
    RegionConfig(
        slug="atlanta",
        name="Atlanta metropolitan area",
        latitude=33.7490,
        longitude=-84.3880,
        radius_nm=40,
    ),
]
