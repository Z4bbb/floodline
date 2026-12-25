"""Live rainfall from Open-Meteo, fetched by the server and cached.

The request is a fixed URL. Nothing about any report is ever sent. The reply from
outside is checked before use.
"""

import json
import logging
import threading
import time
import urllib.request
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from urllib.parse import urlencode

from pydantic import BaseModel, Field, TypeAdapter

_log = logging.getLogger(__name__)

# Name, latitude, longitude
_POINTS = (
    ("Cebu City", 10.32, 123.89),
    ("Mandaue", 10.35, 123.94),
    ("Talisay", 10.26, 123.84),
)
_URL = "https://api.open-meteo.com/v1/forecast?" + urlencode(
    {
        "latitude": ",".join(str(point[1]) for point in _POINTS),
        "longitude": ",".join(str(point[2]) for point in _POINTS),
        "hourly": "precipitation",
        "past_hours": 24,
        # The first is the hour just ended, so this gives 6 hours ahead
        "forecast_hours": 7,
        "timezone": "Asia/Manila",
    },
    safe=",/",
)
ATTRIBUTION = "Weather data by Open-Meteo.com (CC BY 4.0)"
_TIMEOUT = 5.0
_MAX_BYTES = 200_000
_KEEP_GOOD = 600.0
_KEEP_FAILURE = 60.0
_MANILA = timezone(timedelta(hours=8))

# Returns the decoded JSON of the reply
Fetch = Callable[[], object]

_Millimetres = Annotated[float, Field(ge=0, le=2000, allow_inf_nan=False)]


class _Units(BaseModel):
    precipitation: Literal["mm"]


class _Hourly(BaseModel):
    time: Annotated[list[str], Field(max_length=48)]
    precipitation: Annotated[list[_Millimetres | None], Field(max_length=48)]


class _Location(BaseModel):
    utc_offset_seconds: Literal[28800]
    hourly_units: _Units
    hourly: _Hourly


_REPLY = TypeAdapter(
    Annotated[
        list[_Location], Field(min_length=len(_POINTS), max_length=len(_POINTS))
    ]
)


def fetch_open_meteo() -> object:
    deadline = time.monotonic() + _TIMEOUT
    request = urllib.request.Request(_URL, headers={"User-Agent": "floodline"})
    body = bytearray()
    with urllib.request.urlopen(request, timeout=_TIMEOUT) as response:
        while chunk := response.read1(65536):
            body += chunk
            # The socket timeout alone does not limit a slow trickle
            if len(body) > _MAX_BYTES or time.monotonic() > deadline:
                raise ValueError("the rainfall reply is too large or too slow")
    return json.loads(body)


def _points(reply: object, now: datetime) -> list[dict]:
    """Totals around the last full hour. Raises ValueError if an hour is missing.

    Open-Meteo gives the rain of the hour ending at each time.
    """
    hour = now.astimezone(_MANILA).replace(minute=0, second=0, microsecond=0)

    def key(offset: int) -> str:
        return (hour + timedelta(hours=offset)).strftime("%Y-%m-%dT%H:%M")

    points = []
    for (name, latitude, longitude), location in zip(
        _POINTS, _REPLY.validate_python(reply), strict=True
    ):
        hourly = location.hourly
        rain = dict(zip(hourly.time, hourly.precipitation, strict=True))

        def total(first: int, last: int, rain: dict = rain) -> float:
            values = [rain.get(key(offset)) for offset in range(first, last + 1)]
            if None in values:
                raise ValueError("the rainfall reply does not cover every hour")
            return round(sum(values), 1)

        points.append(
            {
                "name": name,
                "latitude": latitude,
                "longitude": longitude,
                "last_hour_mm": total(0, 0),
                "past_24h_mm": total(-23, 0),
                "next_6h_mm": total(1, 6),
            }
        )
    return points


class Rainfall:
    """The latest rainfall, fetched at most once per cache period."""

    def __init__(self, fetch: Fetch = fetch_open_meteo) -> None:
        self._fetch = fetch
        self._lock = threading.Lock()
        self._good: tuple[str, list[dict]] | None = None
        self._failed = False
        self._expires = 0.0

    def latest(self) -> dict:
        # One fetch at a time; the others wait for its result, but not for ever
        if self._lock.acquire(timeout=_TIMEOUT + 1):
            try:
                if time.monotonic() >= self._expires:
                    self._refresh()
                return self._reply(stale=self._failed)
            finally:
                self._lock.release()
        return self._reply(stale=True)

    def _refresh(self) -> None:
        now = datetime.now(_MANILA)
        try:
            points = _points(self._fetch(), now)
        except Exception as error:
            _log.warning("rainfall fetch failed (%s)", type(error).__name__)
            self._failed = True
            self._expires = time.monotonic() + _KEEP_FAILURE
            return
        self._good = now.isoformat(timespec="seconds"), points
        self._failed = False
        self._expires = time.monotonic() + _KEEP_GOOD

    def _reply(self, stale: bool) -> dict:
        good = self._good
        fetched_at, points = (None, []) if good is None else good
        return {
            "available": good is not None,
            "stale": stale and good is not None,
            "fetched_at": fetched_at,
            "attribution": ATTRIBUTION,
            "points": points,
        }
