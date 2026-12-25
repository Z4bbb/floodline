"""Rainfall (M8.5 stage 3), with injected fetches and a fixed clock.

No test uses the network: sockets and urlopen are blocked.
"""

import io
import json
import logging
import socket
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

import pytest
from fastapi.testclient import TestClient

from floodline.api import create_app, rainfall

BASE = "http://127.0.0.1:8000"
SECRET = "SECRETDETAIL"
MANILA = timezone(timedelta(hours=8))
NOW = datetime(2026, 1, 1, 12, 34, 56, tzinfo=MANILA)
HOUR = NOW.replace(minute=0, second=0)
NAMES = ["Cebu City", "Mandaue", "Talisay"]


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    real_connect = socket.socket.connect

    def forbidden(*args, **kwargs):
        raise AssertionError("a test tried to reach the network")

    def loopback_only(sock, address):
        if address[0] not in ("127.0.0.1", "::1"):
            forbidden()
        return real_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", loopback_only)
    monkeypatch.setattr(rainfall.urllib.request, "urlopen", forbidden)


@pytest.fixture
def clock(monkeypatch):
    """A fixed wall time and a monotonic clock the test moves."""
    state = SimpleNamespace(seconds=1000.0, now=NOW)

    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return state.now.astimezone(tz)

    monkeypatch.setattr(rainfall, "datetime", Clock)
    monkeypatch.setattr(
        rainfall, "time", SimpleNamespace(monotonic=lambda: state.seconds)
    )
    return state


def stamp(offset):
    return (HOUR + timedelta(hours=offset)).strftime("%Y-%m-%dT%H:%M")


def amount(offset):
    """A different value in each window, so a shifted total shows."""
    if offset == 0:
        return 7.0
    if offset == 1:
        return 3.0
    if -23 <= offset < 0:
        return 0.1
    if 2 <= offset <= 6:
        return 0.2
    # Outside every window
    return 500.0


def location(values=amount, offsets=range(-24, 7)):
    return {
        "latitude": 10.3,
        "utc_offset_seconds": 28800,
        "hourly_units": {"time": "iso8601", "precipitation": "mm"},
        "hourly": {
            "time": [stamp(n) for n in offsets],
            "precipitation": [values(n) for n in offsets],
        },
    }


def reply():
    return [location(), location(lambda n: 0.0), location()]


class Source:
    def __init__(self):
        self.calls = 0
        self.reply = reply()
        self.error = None

    def __call__(self):
        self.calls += 1
        if self.error:
            raise self.error
        return self.reply


@pytest.fixture
def source():
    return Source()


@pytest.fixture
def api(tmp_path, source, clock):
    app = create_app(
        db_path=tmp_path / "main.db",
        web_dir=tmp_path / "no-web",
        rain_fetch=source,
    )
    with TestClient(app, base_url=BASE) as test_client:
        yield test_client
    # Rainfall has nothing to do with reports
    assert not (tmp_path / "main.db").exists()


def get(api):
    response = api.get("/api/rainfall")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert set(body) == {"available", "stale", "fetched_at", "attribution", "points"}
    assert body["attribution"] == "Weather data by Open-Meteo.com (CC BY 4.0)"
    return body


UNAVAILABLE = {
    "available": False,
    "stale": False,
    "fetched_at": None,
    "points": [],
}


def without_attribution(body):
    return {k: v for k, v in body.items() if k != "attribution"}


def test_nothing_is_fetched_until_rainfall_is_asked_for(api, source):
    api.get("/api/meta")
    api.get("/api/reports")
    api.get("/api/layers/hazard")
    assert api.get("/api/rainfall", headers={"Host": "evil.example"}).status_code == 400
    assert source.calls == 0


def test_totals_cover_the_right_hours(api):
    body = get(api)
    assert (body["available"], body["stale"]) == (True, False)
    assert body["fetched_at"] == "2026-01-01T12:34:56+08:00"
    assert [p["name"] for p in body["points"]] == NAMES
    first, dry, _ = body["points"]
    assert first == {
        "name": "Cebu City",
        "latitude": 10.32,
        "longitude": 123.89,
        "last_hour_mm": 7.0,
        "past_24h_mm": 9.3,
        "next_6h_mm": 4.0,
    }
    assert (dry["last_hour_mm"], dry["past_24h_mm"], dry["next_6h_mm"]) == (0, 0, 0)


def test_a_clock_in_another_time_zone_gives_the_same_hours(api, clock):
    clock.now = NOW.astimezone(timezone.utc)
    assert get(api)["points"][0]["last_hour_mm"] == 7.0


def test_a_missing_value_outside_the_windows_is_fine(api, source):
    gap = location(lambda n: None if n == -24 else amount(n))
    source.reply = [gap, gap, gap]
    assert get(api)["points"][0]["past_24h_mm"] == 9.3


def changed(change):
    data = reply()
    change(data)
    return data


def set_value(value, hour=0):
    def change(data):
        data[1]["hourly"]["precipitation"][24 + hour] = value

    return change


MALFORMED = {
    "none": None,
    "text": SECRET,
    "error-object": {"error": True, "reason": SECRET},
    "one-location": location(),
    "empty": [],
    "two-locations": reply()[:2],
    "four-locations": [*reply(), location()],
    "wrong-unit": changed(
        lambda d: d[0]["hourly_units"].update(precipitation="inch")
    ),
    "no-unit": changed(lambda d: d[0].pop("hourly_units")),
    "wrong-offset": changed(lambda d: d[0].update(utc_offset_seconds=0)),
    "no-hourly": changed(lambda d: d[2].pop("hourly")),
    "negative": changed(set_value(-0.1)),
    "too-much": changed(set_value(2000.1)),
    "nan": changed(set_value(float("nan"))),
    "infinite": changed(set_value(float("inf"))),
    "words": changed(set_value(SECRET)),
    "null-last-hour": changed(set_value(None)),
    "null-past": changed(set_value(None, -23)),
    "null-ahead": changed(set_value(None, 6)),
    "lengths-differ": changed(lambda d: d[0]["hourly"]["precipitation"].pop()),
    "too-short": [location(offsets=range(-23, 6))] * 3,
    "another-day": [location(offsets=range(-72, -41))] * 3,
    "too-long": [location(offsets=range(-30, 19))] * 3,
}


@pytest.mark.parametrize("bad", MALFORMED.values(), ids=MALFORMED.keys())
def test_a_malformed_reply_is_unavailable(api, source, bad, caplog):
    source.reply = bad
    with caplog.at_level(logging.DEBUG):
        body = get(api)
    assert without_attribution(body) == UNAVAILABLE
    assert SECRET not in json.dumps(body) and SECRET not in caplog.text


@pytest.mark.parametrize("error", [OSError, TimeoutError, ValueError, RuntimeError])
def test_a_failed_fetch_is_unavailable_and_logs_only_the_type(
    api, source, error, caplog
):
    source.error = error(SECRET)
    body = get(api)
    assert without_attribution(body) == UNAVAILABLE
    assert error.__name__ in caplog.text and SECRET not in caplog.text


def test_a_good_reply_is_kept_for_ten_minutes(api, source, clock):
    first = get(api)
    clock.seconds += 599.9
    assert get(api) == first
    assert source.calls == 1
    clock.seconds += 0.2
    get(api)
    assert source.calls == 2


def test_a_failure_is_kept_for_one_minute(api, source, clock):
    source.error = OSError()
    get(api)
    clock.seconds += 59.9
    source.error = None
    assert get(api)["available"] is False
    assert source.calls == 1
    clock.seconds += 0.2
    assert get(api)["available"] is True
    assert source.calls == 2


@pytest.mark.parametrize("failure", ["raises", "malformed"])
def test_old_figures_are_marked_stale_until_the_next_good_reply(
    api, source, clock, failure
):
    good = get(api)
    if failure == "raises":
        source.error = OSError()
    else:
        source.reply = []
    clock.seconds += 601
    clock.now = NOW + timedelta(minutes=11)
    stale = get(api)
    assert stale == {**good, "stale": True}
    # Still stale from the cache, without another fetch
    clock.seconds += 30
    assert get(api) == stale
    assert source.calls == 2

    source.error, source.reply = None, reply()
    clock.seconds += 31
    again = get(api)
    assert again["stale"] is False and again["fetched_at"] != good["fetched_at"]


@pytest.mark.parametrize("had_figures", [False, True])
def test_a_reader_does_not_wait_for_ever_behind_a_slow_fetch(
    monkeypatch, source, clock, had_figures
):
    rain = rainfall.Rainfall(source)
    if had_figures:
        rain.latest()
    calls = source.calls
    monkeypatch.setattr(rainfall, "_TIMEOUT", -0.95)
    rain._lock.acquire()
    try:
        body = rain.latest()
    finally:
        rain._lock.release()
    assert source.calls == calls
    assert (body["available"], body["stale"]) == (had_figures, had_figures)


# The real fetch, with urlopen replaced


class Reply(io.BytesIO):
    def __init__(self, content, step=None):
        super().__init__(content)
        self.step = step

    def read1(self, size=-1):
        if self.step:
            self.step()
        return super().read1(size)


def serve(monkeypatch, content, step=None):
    seen = []

    def urlopen(request, timeout):
        seen.append((request, timeout))
        return Reply(content, step)

    monkeypatch.setattr(rainfall.urllib.request, "urlopen", urlopen)
    return seen


def test_the_request_is_fixed_and_carries_nothing_about_reports(monkeypatch):
    seen = serve(monkeypatch, json.dumps(reply()).encode())
    assert rainfall.fetch_open_meteo() == reply()
    ((request, timeout),) = seen
    assert timeout == 5
    assert request.data is None and request.get_method() == "GET"
    assert dict(request.header_items()) == {"User-agent": "floodline"}
    url = urlsplit(request.full_url)
    assert (url.scheme, url.netloc, url.path) == (
        "https",
        "api.open-meteo.com",
        "/v1/forecast",
    )
    assert parse_qs(url.query) == {
        "latitude": ["10.32,10.35,10.26"],
        "longitude": ["123.89,123.94,123.84"],
        "hourly": ["precipitation"],
        "past_hours": ["24"],
        "forecast_hours": ["7"],
        "timezone": ["Asia/Manila"],
    }


def test_an_oversized_reply_is_refused(monkeypatch):
    serve(monkeypatch, b" " * 200_001)
    with pytest.raises(ValueError):
        rainfall.fetch_open_meteo()


def test_a_reply_that_trickles_past_the_deadline_is_refused(monkeypatch, clock):
    def step():
        clock.seconds += 3

    serve(monkeypatch, b" " * 200_000, step)
    with pytest.raises(ValueError):
        rainfall.fetch_open_meteo()


def test_a_reply_that_is_not_json_is_refused(monkeypatch):
    serve(monkeypatch, b"<html>not json</html>")
    with pytest.raises(ValueError):
        rainfall.fetch_open_meteo()
