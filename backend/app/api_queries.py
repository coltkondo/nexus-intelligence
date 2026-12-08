import math
from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.responses import JSONResponse
from sqlalchemy import Connection, func, or_, text
from sqlalchemy.exc import SQLAlchemyError


def bounds(value: str) -> tuple[float, float, float, float]:
    try:
        west, south, east, north = (float(item) for item in value.split(","))
    except ValueError as error:
        raise ValueError("bbox must be west,south,east,north") from error
    if not all(map(math.isfinite, (west, south, east, north))) or not (
        -180 <= west <= 180
        and -180 <= east <= 180
        and west != east
        and -90 <= south < north <= 90
    ):
        raise ValueError("bbox must have valid longitude and increasing latitude edges")
    return west, south, east, north


def intersects_bounds(column, value: str):
    west, south, east, north = bounds(value)
    boxes = [(west, east)] if west < east else [(west, 180), (-180, east)]
    return or_(
        *(
            func.ST_Intersects(
                column, func.ST_MakeEnvelope(left, south, right, north, 4326)
            )
            for left, right in boxes
        )
    )


class GeoJSONResponse(JSONResponse):
    media_type = "application/geo+json"


def get_connection(request: Request) -> Iterator[Connection]:
    try:
        with request.app.state.engine.connect().execution_options(
            isolation_level="REPEATABLE READ"
        ) as connection:
            with connection.begin():
                connection.execute(text("SET TRANSACTION READ ONLY"))
                connection.execute(text("SET LOCAL statement_timeout = '5s'"))
                yield connection
    except SQLAlchemyError as error:
        raise HTTPException(503, "Event storage is unavailable") from error


Database = Annotated[Connection, Depends(get_connection)]
