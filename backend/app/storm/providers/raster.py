"""Raster provider foundation for NOAA nowCOAST and the Iowa Mesonet.

Phase 5A never downloads imagery. Both providers are queried for catalog
metadata only: available products, frame timestamps, coordinate systems,
coverage, attribution and retrieval metadata. Those capabilities are the
contract the Phase 5B map layer will consume.
"""

import json
import re
import xml.etree.ElementTree as ET
from datetime import datetime
from urllib.parse import quote

from app.storm.providers.base import (
    IEM_NOTICE,
    NOWCOAST_NOTICE,
    RasterCatalog,
    RasterFrameRecord,
    RasterProductRecord,
    StormDataError,
)
from app.storm.units import parse_timestamp, valid_position

WMS = "{http://www.opengis.net/wms}"
NOWCOAST_ORIGIN = "https://nowcoast.noaa.gov"
NOWCOAST_RADAR_PATH = "/geoserver/observations/weather_radar/wms"
NOWCOAST_CAPABILITIES_URL = (
    f"{NOWCOAST_ORIGIN}{NOWCOAST_RADAR_PATH}"
    "?service=WMS&version=1.3.0&request=GetCapabilities"
)
IEM_ORIGIN = "https://mesonet.agron.iastate.edu"
IEM_CATALOG_URL = f"{IEM_ORIGIN}/json/tms.json"
IEM_PRODUCTS = {
    "ridge_uscomp_n0q": (
        "n0q",
        "CONUS NEXRAD base reflectivity (N0Q, 0.5 dBZ)",
    ),
    "ridge_uscomp_n0r": (
        "n0r",
        "CONUS NEXRAD base reflectivity (N0R, 5 dBZ)",
    ),
}
# Documented CONUS mosaic extent. IEM serves XYZ tiles; the mosaic itself is
# produced for the contiguous United States, so this is an approximate product
# coverage, not a per-tile bound.
IEM_CONUS_COVERAGE = (-130.0, 20.0, -60.0, 55.0)


def _reject_unsafe_xml(payload: bytes) -> None:
    head = payload[:4096].upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in payload[:65536].upper():
        raise StormDataError("unsafe_xml")


def _float_text(element: ET.Element, path: str) -> float | None:
    text = element.findtext(path)
    if text is None:
        return None
    try:
        value = float(text)
    except TypeError, ValueError:
        return None
    return value


def _time_values(element: ET.Element) -> list[datetime]:
    raw = element.text or ""
    values: dict[datetime, None] = {}
    for token in re.split(r"[,\s]+", raw.strip()):
        if not token:
            continue
        parsed = parse_timestamp(token)
        if parsed is not None:
            values[parsed] = None
    return sorted(values)


def _coverage(layer: ET.Element) -> tuple[float, float, float, float] | None:
    box = layer.find(f"{WMS}EX_GeographicBoundingBox")
    if box is not None:
        west = _float_text(box, f"{WMS}westBoundLongitude")
        south = _float_text(box, f"{WMS}southBoundLatitude")
        east = _float_text(box, f"{WMS}eastBoundLongitude")
        north = _float_text(box, f"{WMS}northBoundLatitude")
        if (
            None not in (west, south, east, north)
            and valid_position(south, west)
            and (valid_position(north, east))
        ):
            return west, south, east, north
    for candidate in layer.findall(f"{WMS}BoundingBox"):
        crs = candidate.get("CRS") or candidate.get("SRS") or ""
        if crs not in {"CRS:84", "EPSG:4326"}:
            continue
        try:
            west = float(candidate.get("minx", ""))
            south = float(candidate.get("miny", ""))
            east = float(candidate.get("maxx", ""))
            north = float(candidate.get("maxy", ""))
        except ValueError:
            continue
        if valid_position(south, west) and valid_position(north, east):
            return west, south, east, north
    return None


def _nowcoast_template(layer_name: str) -> str:
    return (
        f"{NOWCOAST_ORIGIN}{NOWCOAST_RADAR_PATH}"
        "?service=WMS&version=1.3.0&request=GetMap"
        f"&layers={quote(layer_name, safe='')}&styles=&crs=CRS%3A84"
        "&bbox={west},{south},{east},{north}&width={width}&height={height}"
        "&format=image%2Fpng&transparent=true&time={time}"
    )


def _nowcoast_frame_url(
    layer_name: str,
    coverage: tuple[float, float, float, float],
    frame_time: datetime,
) -> str:
    west, south, east, north = coverage
    return (
        f"{NOWCOAST_ORIGIN}{NOWCOAST_RADAR_PATH}"
        "?service=WMS&version=1.3.0&request=GetMap"
        f"&layers={quote(layer_name, safe='')}&styles=&crs=CRS%3A84"
        f"&bbox={west:.4f},{south:.4f},{east:.4f},{north:.4f}"
        "&width=1024&height=512&format=image%2Fpng&transparent=true"
        f"&time={quote(frame_time.isoformat().replace('+00:00', 'Z'), safe='')}"
    )


def nowcoast_catalog(payload: bytes, *, frame_limit: int = 36) -> RasterCatalog:
    _reject_unsafe_xml(payload)
    try:
        root = ET.fromstring(payload)
    except ET.ParseError as error:
        raise StormDataError("invalid_xml") from error
    products: list[RasterProductRecord] = []
    frames: list[RasterFrameRecord] = []
    invalid = 0
    for layer in root.iter(f"{WMS}Layer"):
        name = layer.findtext(f"{WMS}Name")
        if not name:
            continue
        time_dimension = None
        for dimension in layer.findall(f"{WMS}Dimension") + layer.findall(
            f"{WMS}Extent"
        ):
            if (dimension.get("name") or "").strip().lower() == "time":
                time_dimension = dimension
                break
        if time_dimension is None:
            continue
        times = _time_values(time_dimension)
        coverage = _coverage(layer)
        if not times or coverage is None:
            invalid += 1
            continue
        title = layer.findtext(f"{WMS}Title") or name
        abstract = layer.findtext(f"{WMS}Abstract")
        west, south, east, north = coverage
        template = _nowcoast_template(name)
        products.append(
            RasterProductRecord(
                provider=NOWCOAST_NOTICE.provider,
                product=name,
                title=title[:160],
                description=abstract,
                crs="CRS:84",
                image_format="image/png",
                temporal_support="time_dimension",
                attribution=NOWCOAST_NOTICE.attribution,
                license_name=NOWCOAST_NOTICE.license_name,
                license_url=NOWCOAST_NOTICE.license_url,
                homepage=NOWCOAST_NOTICE.homepage,
                coverage_min_lon=west,
                coverage_min_lat=south,
                coverage_max_lon=east,
                coverage_max_lat=north,
                url_template=template,
                source_metadata={
                    "service": "WMS",
                    "version": "1.3.0",
                    "workspace": "observations/weather_radar",
                    "time_units": time_dimension.get("units"),
                    "time_default": time_dimension.get("default"),
                    "time_count": len(times),
                    "imagery_downloaded": False,
                },
            )
        )
        for frame_time in times[-frame_limit:]:
            frames.append(
                RasterFrameRecord(
                    provider=NOWCOAST_NOTICE.provider,
                    product=name,
                    frame_time=frame_time,
                    frame_time_source="provider",
                    crs="CRS:84",
                    image_format="image/png",
                    url=_nowcoast_frame_url(name, coverage, frame_time),
                    attribution=NOWCOAST_NOTICE.attribution,
                    coverage_min_lon=west,
                    coverage_min_lat=south,
                    coverage_max_lon=east,
                    coverage_max_lat=north,
                    source_metadata={
                        "layer": name,
                        "time_parameter": "time",
                        "width": 1024,
                        "height": 512,
                    },
                )
            )
    if not products:
        raise StormDataError("no_radar_layers")
    return RasterCatalog(products=products, frames=frames, invalid_count=invalid)


def iem_catalog(payload: bytes, *, retrieved_at: datetime) -> RasterCatalog:
    try:
        data = json.loads(payload)
    except (ValueError, RecursionError) as error:
        raise StormDataError("invalid_json") from error
    if not isinstance(data, dict):
        raise StormDataError("unexpected_schema")
    services = data.get("services")
    if not isinstance(services, list):
        raise StormDataError("unexpected_schema")
    products: list[RasterProductRecord] = []
    frames: list[RasterFrameRecord] = []
    invalid = 0
    generated_at = parse_timestamp(data.get("generated_at"))
    for service in services:
        if not isinstance(service, dict):
            invalid += 1
            continue
        identifier = service.get("id")
        layer_name = service.get("layername")
        frame_time = parse_timestamp(service.get("utc_valid"))
        if not isinstance(identifier, str) or not isinstance(layer_name, str):
            invalid += 1
            continue
        mapping = IEM_PRODUCTS.get(identifier)
        if mapping is None:
            invalid += 1
            continue
        product, title = mapping
        match = re.fullmatch(r"(?P<prefix>.+)-(?P<stamp>\d{12})", layer_name)
        if match is None or frame_time is None:
            invalid += 1
            continue
        prefix = match.group("prefix")
        west, south, east, north = IEM_CONUS_COVERAGE
        products.append(
            RasterProductRecord(
                provider=IEM_NOTICE.provider,
                product=product,
                title=title,
                description=(
                    "IEM-generated CONUS NEXRAD mosaic served as cached XYZ "
                    "tiles in EPSG:3857; one rolling frame plus timestamped "
                    "archive layers."
                ),
                crs="EPSG:3857",
                image_format="image/png",
                temporal_support="latest_with_archive",
                attribution=IEM_NOTICE.attribution,
                license_name=IEM_NOTICE.license_name,
                license_url=IEM_NOTICE.license_url,
                homepage=IEM_NOTICE.homepage,
                coverage_min_lon=west,
                coverage_min_lat=south,
                coverage_max_lon=east,
                coverage_max_lat=north,
                url_template=(
                    f"{IEM_ORIGIN}/cache/tile.py/1.0.0/{prefix}-0/{{z}}/{{x}}/{{y}}.png"
                ),
                source_metadata={
                    "service": "IEM Tile Map Service",
                    "catalog": IEM_CATALOG_URL,
                    "latest_layer": f"{prefix}-0",
                    "archive_layer_pattern": f"{prefix}-YYYYMMDDHHMM",
                    "cache_headers": "latest=5m, immutable=14d",
                    "coverage_source": "documented CONUS mosaic extent",
                    "catalog_generated_at": generated_at.isoformat()
                    if generated_at
                    else None,
                    "imagery_downloaded": False,
                },
            )
        )
        frames.append(
            RasterFrameRecord(
                provider=IEM_NOTICE.provider,
                product=product,
                frame_time=frame_time,
                frame_time_source="provider",
                crs="EPSG:3857",
                image_format="image/png",
                url=f"{IEM_ORIGIN}/c/tile.py/1.0.0/{layer_name}/{{z}}/{{x}}/{{y}}.png",
                attribution=IEM_NOTICE.attribution,
                coverage_min_lon=west,
                coverage_min_lat=south,
                coverage_max_lon=east,
                coverage_max_lat=north,
                source_metadata={
                    "layer": layer_name,
                    "archive_immutable": True,
                    "tile_scheme": "XYZ",
                    "retrieved_from": IEM_CATALOG_URL,
                    "catalog_generated_at": generated_at.isoformat()
                    if generated_at
                    else None,
                    "retrieval_at": retrieved_at.isoformat(),
                },
            )
        )
    if not products:
        raise StormDataError("no_radar_layers")
    return RasterCatalog(products=products, frames=frames, invalid_count=invalid)
