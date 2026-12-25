"""The local API (M8.5), with fake models and saved replies only.

No test reads .env or uses the network. Every database is in a temporary folder.
All report content here is fictional.
"""

import json
import logging
import os
import shutil
import socket
import sys
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from floodline.ai import DuplicateResult, IntakeResult, IntakeStatus, client
from floodline.api import __main__ as api_main
from floodline.api import app as app_module
from floodline.api import create_app, simulation
from floodline.graph.review import ReviewService
from floodline.matching import load_barangays, locate
from floodline.priority import Priority
from floodline.schemas import Action, Decision, Report, Urgency
from floodline.storage import Store

ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:8000"
SECRET = "SECRETDETAIL"
MARK = "ZZMARK"
SIM = "floodline-sim.db"
JSON = {"Content-Type": "application/json"}
ITEM_KEYS = set(
    "id received_at text state processing urgency urgency_edited original_urgency "
    "place_text barangay place_status candidates need hazard people vulnerable "
    "reasons intake_attempts manual_reason duplicate_of duplicate_edited "
    "duplicate_rejected duplicate_checked duplicate_note decision".split()
)


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    """Keep every test away from .env, DeepSeek, the network and the repo database."""
    real_connect = socket.socket.connect

    def forbidden(*args, **kwargs):
        raise AssertionError("a test tried to reach the real model or the network")

    def loopback_only(sock, address):
        # asyncio on Windows connects to itself over loopback
        if address[0] not in ("127.0.0.1", "::1"):
            forbidden()
        return real_connect(sock, address)

    for name in (
        "DEEPSEEK_API_KEY",
        "LANGSMITH_TRACING",
        "LANGSMITH_TRACING_V2",
        "LANGCHAIN_TRACING",
        "LANGCHAIN_TRACING_V2",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(client, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setattr(client, "OpenAI", forbidden)
    monkeypatch.setattr(socket.socket, "connect", loopback_only)
    monkeypatch.setenv("FLOODLINE_DB", str(tmp_path / "env.db"))

    repo_db = ROOT / "floodline.db"

    def stamp():
        if not repo_db.exists():
            return None
        info = repo_db.stat()
        return info.st_size, info.st_mtime_ns

    before = stamp()
    yield
    assert stamp() == before, "the repo database was touched"
    assert feed_threads() == []


def feed_threads():
    return [t for t in threading.enumerate() if t.name == "floodline-simulation"]


class Fake:
    """A model factory and model in one. Counts builds and calls."""

    def __init__(self):
        self.built = self.calls = 0
        self.build_error = self.error = self.reply = None
        self.place = "Lahug"

    def __call__(self):
        self.built += 1
        if self.build_error:
            raise self.build_error
        return self.complete

    def complete(self, messages):
        self.calls += 1
        if self.error:
            raise self.error
        if "same_incident" in messages[0]["content"]:
            return json.dumps({"same_incident": False})
        if self.reply is not None:
            return self.reply
        return json.dumps(
            {
                "place_text": self.place,
                "people": 2,
                "vulnerable": ["child"],
                "hazard": "flood",
                "need": "rescue",
            }
        )


@pytest.fixture
def fake():
    return Fake()


@pytest.fixture
def db(tmp_path):
    return tmp_path / "main.db"


@pytest.fixture
def web(tmp_path):
    folder = tmp_path / "web"
    folder.mkdir()
    (folder / "index.html").write_text("<p>fictional page</p>", encoding="utf-8")
    (folder / "app.js").write_text("var x = 1;", encoding="utf-8")
    return folder


@pytest.fixture
def api(db, web, fake):
    app = create_app(db_path=db, web_dir=web, model_factory=fake)
    with TestClient(app, base_url=BASE) as test_client:
        yield test_client


@pytest.fixture
def fast_feed(monkeypatch):
    real = simulation.Simulation._feed

    def fast(self, texts, model, interval_seconds, stop):
        real(self, texts, model, 0, stop)

    monkeypatch.setattr(simulation.Simulation, "_feed", fast)


def add(db, number, *, hour=8, urgency=Urgency.HIGH, place="Lahug", duplicate_of=None):
    """Store a processed report directly. urgency None means manual review."""
    report = Report(
        id=f"R{number:03d}",
        received_at=f"2026-01-01T{hour:02d}:00:00+08:00",
        text=f"Fictional {MARK} flood, report {number}.",
    )
    manual = urgency is None
    Store(db).add(
        report,
        IntakeResult(
            report.id,
            IntakeStatus.MANUAL_REVIEW if manual else IntakeStatus.EXTRACTED,
            None,
            "model reply did not match the required format" if manual else None,
            2 if manual else 1,
        ),
        None if manual else locate(place),
        None if manual else DuplicateResult(duplicate_of, True),
        None if manual else Priority(urgency, ["hazard is flood"]),
    )


def claim(db, number=1, *, hour=8):
    Store(db).claim(
        Report(
            id=f"R{number:03d}",
            received_at=f"2026-01-01T{hour:02d}:00:00+08:00",
            text=f"Fictional {MARK} unprocessed report {number}.",
        )
    )


def made(action, **values):
    if action == Action.REJECT:
        values.setdefault("reason", "Fictional")
    return Decision(action=action, decided_at="2026-01-02T00:00:00+08:00", **values)


def code_of(name):
    (code,) = {
        b.code for _, b in load_barangays() if b.name == name and b.city == "Cebu City"
    }
    return code


def view_of(api):
    response = api.get("/api/reports")
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"reports", "dataset", "simulation"}
    return body


def listed(api):
    return view_of(api)["reports"]


def token(api):
    return view_of(api)["dataset"]


# Each write names the current database unless the test gives an older token


def submit(api, text="Fictional: rescue needed at Lahug.", dataset=None):
    body = {"dataset": dataset or token(api), "text": text}
    return api.post("/api/reports", json=body)


def decide(api, report_id, *, dataset=None, **body):
    body = {"dataset": dataset or token(api), **body}
    return api.post(f"/api/reports/{report_id}/decision", json=body)


def retry(api, report_id, dataset=None):
    body = {"dataset": dataset or token(api)}
    return api.post(f"/api/reports/{report_id}/retry", json=body)


def with_dataset(api, content):
    """Put the current token in a raw JSON object, so only the rest is wrong."""
    if not content.startswith(b'{"'):
        return content
    return f'{{"dataset": "{token(api)}", '.encode() + content[1:]


def start(api, body=None):
    if body is None:
        return api.post("/api/simulation/start", headers=JSON)
    return api.post("/api/simulation/start", json=body)


def stop(api):
    return api.post("/api/simulation/stop", headers=JSON)


def sim_status(api):
    return api.get("/api/meta").json()["simulation"]


def wait_for(api, done, seconds=60):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        status = sim_status(api)
        if done(status):
            return status
        time.sleep(0.02)
    raise AssertionError(f"timed out: {sim_status(api)}")


def assert_envelope(response, status, ok):
    assert response.status_code == status, response.text
    body = response.json()
    assert set(body) == {"ok", "level", "message", "report"}
    assert body["ok"] is ok
    assert (body["level"] == "error") is not ok
    assert response.headers["cache-control"] == "no-store"
    return body


def assert_safe_headers(response):
    headers = response.headers
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["x-frame-options"] == "DENY"
    assert headers["referrer-policy"] == "strict-origin-when-cross-origin"
    csp = headers["content-security-policy"]
    for part in ("default-src 'self'", "script-src 'self'", "frame-ancestors 'none'"):
        assert part in csp
    assert "access-control-allow-origin" not in headers


# Guard


@pytest.mark.parametrize(
    "host", ["127.0.0.1", "127.0.0.1:8000", "localhost", "LocalHost:5173"]
)
def test_local_hosts_are_allowed(api, host):
    response = api.get("/api/reports", headers={"Host": host})
    assert response.status_code == 200
    assert_safe_headers(response)


@pytest.mark.parametrize(
    "host",
    [
        "",
        "evil.example",
        "localhost.evil.example",
        "127.0.0.1.evil.example",
        "127.0.0.2",
        "0.0.0.0:8000",
        "[::1]:8000",
        "localhost:8000@evil.example",
        "localhost:123456",
    ],
)
def test_other_hosts_are_refused_on_every_path(api, db, fake, host):
    for response in (
        api.get("/api/reports", headers={"Host": host}),
        api.get("/", headers={"Host": host}),
        api.post("/api/reports", json={"text": "x"}, headers={"Host": host}),
    ):
        assert response.status_code == 400
        assert response.json() == {"detail": "host not allowed"}
        assert_safe_headers(response)
    assert fake.built == 0 and not db.exists()


def test_two_host_headers_are_refused(api):
    headers = [("Host", "127.0.0.1:8000"), ("Host", "evil.example")]
    assert api.get("/api/reports", headers=headers).status_code == 400


@pytest.mark.parametrize(
    "origin",
    [
        "null",
        "http://evil.example",
        "https://127.0.0.1:8000",
        "http://localhost:8000",
        "http://127.0.0.1:9999",
        "http://127.0.0.1:8000.evil.example",
    ],
)
def test_a_foreign_origin_cannot_change_anything(api, db, fake, origin):
    add(db, 1)
    before = db.read_bytes()
    for path, body in (
        ("/api/reports", {"text": "x"}),
        ("/api/reports/R001/decision", {"action": "approve"}),
        ("/api/reports/R001/retry", {}),
        ("/api/simulation/start", {}),
        ("/api/simulation/stop", {}),
    ):
        response = api.post(path, json=body, headers={"Origin": origin})
        assert response.status_code == 403, path
        assert_safe_headers(response)
    assert api.delete("/api/reports", headers={"Origin": origin}).status_code == 403
    assert db.read_bytes() == before and fake.built == 0
    assert not db.with_name(SIM).exists()


def test_the_own_origin_is_allowed(api):
    response = api.post("/api/simulation/stop", headers={**JSON, "Origin": BASE})
    assert response.status_code == 200


@pytest.mark.parametrize(
    "content_type",
    [
        None,
        "text/plain",
        "application/x-www-form-urlencoded",
        "multipart/form-data; boundary=x",
        "application/jsonx",
        "text/plain; application/json",
    ],
)
def test_a_post_must_be_json(api, db, fake, content_type):
    headers = {} if content_type is None else {"Content-Type": content_type}
    response = api.post("/api/reports", content=b'{"text":"x"}', headers=headers)
    assert response.status_code == 415
    assert_safe_headers(response)
    assert api.post("/api/simulation/start", headers=headers).status_code == 415
    assert fake.built == 0 and not db.exists()
    assert not db.with_name(SIM).exists()


def test_json_with_a_charset_is_allowed_but_two_types_are_not(api):
    ok = api.post(
        "/api/simulation/stop",
        headers={"Content-Type": "Application/JSON; charset=utf-8"},
    )
    assert ok.status_code == 200
    two = [("Content-Type", "application/json"), ("Content-Type", "text/plain")]
    assert api.post("/api/simulation/stop", headers=two).status_code == 415


@pytest.mark.parametrize("chunked", [False, True])
def test_a_body_over_the_limit_is_refused(api, db, fake, chunked):
    def send(size):
        body = b" " * size
        content = iter([body[:1000], body[1000:]]) if chunked else body
        return api.post("/api/reports", content=content, headers=JSON)

    too_big = send(32 * 1024 + 1)
    assert too_big.status_code == 413
    assert_safe_headers(too_big)
    # At the limit it reaches the app, which finds no JSON
    assert send(32 * 1024).status_code == 422
    assert fake.built == 0 and not db.exists()


def test_a_fully_escaped_longest_report_fits(api):
    body = '{"text":"' + "\\ud83c\\udf0a" * 2000 + '"}'
    content = with_dataset(api, body.encode())
    response = api.post("/api/reports", content=content, headers=JSON)
    assert_envelope(response, 200, True)


def test_every_response_has_the_headers(api):
    for response in (
        api.get("/"),
        api.get("/app.js"),
        api.get("/nothing-here"),
        api.get("/api/meta"),
        api.put("/api/reports", json={}),
        decide(api, "R001", action="approve"),
        api.post("/api/reports", content=b"{", headers=JSON),
    ):
        assert_safe_headers(response)
    assert api.get("/app.js").headers["content-type"].startswith("text/javascript")
    assert "fictional page" in api.get("/").text


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_there_are_no_docs_pages(api, path):
    assert api.get(path).status_code == 404


@pytest.mark.parametrize(
    "path", ["/../main.db", "/%2e%2e/main.db", "/..%5cmain.db", "/%2e%2e%2fmain.db"]
)
def test_static_files_cannot_leave_the_web_folder(api, db, path):
    add(db, 1)
    response = api.get(path)
    assert response.status_code == 404
    assert MARK not in response.text


def test_there_are_no_websockets(api):
    with pytest.raises(WebSocketDisconnect) as refused:
        with api.websocket_connect("/api/reports"):
            pass
    assert refused.value.code == 1008


def test_the_server_only_binds_to_this_computer(monkeypatch):
    calls = []
    monkeypatch.setattr(api_main, "create_app", lambda: "app")
    monkeypatch.setattr(api_main.uvicorn, "run", lambda app, **kw: calls.append(kw))
    monkeypatch.setattr(sys, "argv", ["api", "--port", "8123"])
    api_main.main()
    assert calls == [{"host": "127.0.0.1", "port": 8123, "access_log": False}]
    for bad in (["--port", "0"], ["--port", "70000"], ["--host", "0.0.0.0"]):
        monkeypatch.setattr(sys, "argv", ["api", *bad])
        with pytest.raises(SystemExit):
            api_main.main()
    assert len(calls) == 1


# List, meta and barangays


def test_reading_a_missing_database_does_not_create_it(api, db, fake):
    assert listed(api) == []
    assert api.get("/api/reports").headers["cache-control"] == "no-store"
    assert decide(api, "R001", action="approve").status_code == 404
    assert retry(api, "R001").status_code == 404
    assert not db.exists() and fake.built == 0


def test_the_database_comes_from_the_environment(tmp_path, web, fake):
    add(tmp_path / "env.db", 4)
    with TestClient(create_app(web_dir=web, model_factory=fake), base_url=BASE) as c:
        assert [item["id"] for item in listed(c)] == ["R004"]


def test_without_a_web_folder_the_api_still_runs(db, tmp_path, fake):
    app = create_app(db_path=db, web_dir=tmp_path / "none", model_factory=fake)
    with TestClient(app, base_url=BASE) as c:
        assert listed(c) == []
        assert c.get("/").status_code == 404


def test_the_list_is_ranked_and_shaped(api, db, fake):
    add(db, 1, urgency=Urgency.LOW, hour=1)
    add(db, 2, urgency=Urgency.CRITICAL, hour=5)
    add(db, 3, urgency=Urgency.CRITICAL, hour=4)
    add(db, 4, urgency=None, hour=7)
    claim(db, 5, hour=6)
    add(db, 6, urgency=Urgency.HIGH, hour=2)
    add(db, 7, urgency=Urgency.HIGH, hour=8, duplicate_of="R006")
    add(db, 8, urgency=Urgency.CRITICAL, hour=0, place="nowhere known")
    store = Store(db)
    store.record_decision("R006", made(Action.REJECT))
    store.record_decision(
        "R008",
        Decision(
            action=Action.EDIT,
            decided_at="2026-01-03T00:00:00+08:00",
            urgency=Urgency.LOW,
            barangay_code=code_of("Apas"),
        ),
    )

    items = listed(api)
    assert [item["id"] for item in items] == [
        "R005",
        "R004",
        "R003",
        "R002",
        "R007",
        "R001",
        "R008",
        "R006",
    ]
    assert all(set(item) == ITEM_KEYS for item in items)
    by_id = {item["id"]: item for item in items}

    unprocessed = by_id["R005"]
    assert (unprocessed["processing"], unprocessed["urgency"]) == ("unprocessed", None)
    assert unprocessed["barangay"] is None and unprocessed["reasons"] == []
    assert by_id["R004"]["processing"] == "manual_review"
    assert by_id["R004"]["intake_attempts"] == 2 and by_id["R004"]["manual_reason"]

    ordinary = by_id["R003"]
    assert ordinary["state"] == "open" and ordinary["decision"] is None
    assert ordinary["barangay"]["name"] == "Lahug"
    assert isinstance(ordinary["barangay"]["lat"], float)
    assert isinstance(ordinary["barangay"]["lon"], float)

    assert by_id["R007"]["duplicate_of"] == "R006"
    assert by_id["R007"]["duplicate_rejected"] is True
    assert by_id["R006"]["state"] == "rejected"

    edited = by_id["R008"]
    assert (edited["state"], edited["urgency"]) == ("edited", "low")
    assert (edited["original_urgency"], edited["urgency_edited"]) == ("critical", True)
    assert edited["barangay"]["name"] == "Apas"
    assert edited["decision"]["action"] == "edit"
    assert fake.built == 0


def test_an_unreadable_database_gives_no_details(api, db, caplog):
    db.write_bytes(f"{SECRET} this is not a database".encode() * 100)
    response = api.get("/api/reports")
    assert response.status_code == 500
    assert response.json() == {"detail": "internal error"}
    assert_safe_headers(response)
    assert SECRET not in caplog.text


def test_meta_and_barangays(api, db, monkeypatch, tmp_path):
    meta = api.get("/api/meta")
    assert meta.json() == {"demo": True, "simulation": None}
    assert meta.headers["cache-control"] == "no-store"
    assert not db.exists()

    boundaries = tmp_path / "b.geojson"
    boundaries.write_text('{"type":"FeatureCollection","features":[]}')
    monkeypatch.setattr(app_module, "_BOUNDARIES", boundaries)
    found = api.get("/api/barangays")
    assert found.status_code == 200
    assert found.headers["content-type"].startswith("application/geo+json")

    monkeypatch.setattr(app_module, "_BOUNDARIES", tmp_path / "missing.geojson")
    assert api.get("/api/barangays").status_code == 404


# Submit


def test_submit_stores_and_processes_without_deciding(api, db, fake):
    before = datetime.now(timezone.utc)
    body = assert_envelope(submit(api), 200, True)
    assert body["level"] == "success"
    assert body["message"] == "R001 is in the queue for your decision."
    assert body["report"] == listed(api)[0]
    record = Store(db).get("R001")
    assert record.decision is None and record.priority is not None
    assert record.report.received_at.utcoffset() == timedelta(hours=8)
    assert before <= record.report.received_at <= datetime.now(timezone.utc)
    assert fake.built == 1
    assert submit(api).json()["report"]["id"] == "R002"


def test_submit_of_2000_characters_is_accepted(api):
    assert_envelope(submit(api, "x" * 2000), 200, True)


@pytest.mark.parametrize(
    "content",
    [
        b'{"text": ""}',
        b'{"text": "  \\n\\t "}',
        json.dumps({"text": MARK + "x" * 2000}).encode(),
        json.dumps({"text": MARK, "id": "R900"}).encode(),
        json.dumps({"text": MARK, MARK: 1}).encode(),
        json.dumps({"text": [MARK]}).encode(),
        b'{"text": 5}',
        b'{"text": null}',
        json.dumps([MARK]).encode(),
        json.dumps(MARK).encode(),
        b"{}",
        b"",
        f'{{"text": "{MARK}"'.encode(),
        f'{{"text": "{MARK} \\ud800"}}'.encode(),
    ],
)
def test_a_bad_submit_is_422_and_repeats_nothing(api, db, fake, content, caplog):
    content = with_dataset(api, content)
    response = api.post("/api/reports", content=content, headers=JSON)
    body = assert_envelope(response, 422, False)
    assert body["message"] == "The request is not valid. Nothing was changed."
    assert MARK not in response.text and MARK not in caplog.text
    assert fake.built == 0 and not db.exists()


@pytest.mark.parametrize(
    "content",
    [b'{"text": "\xff\xfe ZZMARK"}', b"[" * 20000],
    ids=["not-utf8", "deeply-nested"],
)
def test_an_unparsable_body_is_a_client_error(api, db, content):
    response = api.post("/api/reports", content=content, headers=JSON)
    assert 400 <= response.status_code < 500
    assert MARK not in response.text and not db.exists()


def test_without_a_model_the_report_is_queued(api, db, fake, caplog):
    fake.build_error = RuntimeError(SECRET)
    response = submit(api, f"Fictional {MARK} help.")
    body = assert_envelope(response, 200, True)
    assert body["level"] == "warning" and "NOT PROCESSED" in body["message"]
    assert body["report"]["processing"] == "unprocessed"
    assert MARK not in body["message"]
    assert SECRET not in response.text and SECRET not in caplog.text
    assert Store(db).get("R001").intake_result is None


def test_a_failure_while_processing_leaves_the_report_pending(api, db, fake, caplog):
    fake.error = RuntimeError(SECRET)
    with caplog.at_level(logging.DEBUG):
        response = submit(api, f"Fictional {MARK} help.")
    body = assert_envelope(response, 200, True)
    assert body["level"] == "warning" and "NOT PROCESSED" in body["message"]
    assert SECRET not in response.text
    assert SECRET not in caplog.text and MARK not in caplog.text
    record = Store(db).get("R001")
    assert record.intake_result is None and record.decision is None


def test_an_unusable_reply_is_manual_review(api, fake):
    fake.reply = f"not json {SECRET}"
    response = submit(api)
    body = assert_envelope(response, 200, True)
    assert body["level"] == "warning" and "MANUAL REVIEW" in body["message"]
    assert body["report"]["urgency"] is None
    assert SECRET not in response.text


def test_a_report_that_cannot_be_saved_is_500(api, db, monkeypatch, caplog):
    def fail(*args, **kwargs):
        raise RuntimeError(f"{SECRET} {MARK}")

    monkeypatch.setattr(Store, "claim", fail)
    response = submit(api, f"Fictional {MARK}.")
    body = assert_envelope(response, 500, False)
    assert body["message"] == "The report was not saved." and body["report"] is None
    for text in (response.text, caplog.text):
        assert SECRET not in text and MARK not in text


def test_an_id_taken_by_another_program_is_409(api, db, monkeypatch):
    add(db, 1)
    monkeypatch.setattr(Store, "records", lambda self: [])
    body = assert_envelope(submit(api, f"Fictional {MARK}."), 409, False)
    assert body["report"] is None and MARK not in body["message"]


def test_a_failed_read_after_saving_still_reports_the_outcome(api, db, monkeypatch):
    add(db, 1)

    def fail(records):
        raise RuntimeError(SECRET)

    dataset = token(api)
    monkeypatch.setattr(app_module, "report_items", fail)
    response = decide(api, "R001", action="approve", dataset=dataset)
    body = assert_envelope(response, 200, True)
    assert body["report"] is None and SECRET not in response.text
    assert Store(db).get("R001").decision is not None


# Decisions


def test_approve_and_deciding_twice(api, db, fake):
    add(db, 1)
    body = assert_envelope(decide(api, "R001", action="approve"), 200, True)
    assert body["message"] == "Decision saved for R001."
    assert body["report"]["state"] == "approved"
    saved = Store(db).get("R001").decision
    assert saved.decided_at.utcoffset() == timedelta(hours=8)

    second = decide(api, "R001", action="reject", reason="Fictional")
    body = assert_envelope(second, 409, False)
    assert body["message"] == "R001 was already decided. Nothing was changed."
    assert Store(db).get("R001").decision == saved
    assert fake.built == 0


def test_edit_and_reject(api, db):
    add(db, 1)
    add(db, 2, hour=9)
    edit = decide(
        api,
        "R002",
        action="edit",
        urgency="low",
        barangay_code=code_of("Apas"),
        duplicate_of="R001",
    )
    assert assert_envelope(edit, 200, True)["report"]["state"] == "edited"
    record = Store(db).get("R002")
    assert record.decision.urgency == Urgency.LOW
    assert record.priority.level == Urgency.HIGH
    rejected = decide(api, "R001", action="reject", reason="  Fictional prank  ")
    assert_envelope(rejected, 200, True)
    assert Store(db).get("R001").decision.reason == "Fictional prank"


@pytest.mark.parametrize("report_id", ["R999", "r001", "R1", "R0001", "nonsense"])
def test_an_unknown_report_is_404(api, db, fake, report_id):
    add(db, 1)
    for response in (
        decide(api, report_id, action="approve"),
        retry(api, report_id),
    ):
        body = assert_envelope(response, 404, False)
        assert body["report"] is None
        assert body["message"] == "There is no report with this id."
    assert fake.built == 0 and Store(db).get("R001").decision is None


RULES = [
    ("R001", {"action": "approve"}),
    ("R003", {"action": "approve"}),
    ("R004", {"action": "approve"}),
    ("R003", {"action": "edit", "barangay_code": "APAS"}),
    ("R004", {"action": "edit", "duplicate_of": "R001"}),
    ("R003", {"action": "edit", "urgency": "high"}),
    ("R004", {"action": "reject", "reason": "Fictional"}),
    ("R001", {"action": "edit", "barangay_code": "NOPE"}),
    ("R001", {"action": "edit", "duplicate_of": "R001"}),
    ("R001", {"action": "edit", "duplicate_of": "R555"}),
    ("R001", {"action": "edit", "duplicate_of": "R002"}),
    ("R002", {"action": "edit", "duplicate_of": "R005"}),
    ("R006", {"action": "approve"}),
]


@pytest.mark.parametrize("report_id, body", RULES)
def test_decisions_follow_the_store_rules(api, db, tmp_path, report_id, body):
    add(db, 1, hour=1)
    add(db, 2, hour=2)
    add(db, 3, hour=3, urgency=None)
    claim(db, 4, hour=4)
    add(db, 5, hour=0)
    add(db, 6, hour=6)
    Store(db).record_decision("R005", made(Action.REJECT))
    Store(db).record_decision("R006", made(Action.APPROVE))
    if body.get("barangay_code") == "APAS":
        body = {**body, "barangay_code": code_of("Apas")}

    copy = tmp_path / "copy.db"
    shutil.copy(db, copy)
    try:
        Store(copy).check_decision(report_id, made(**body))
        problem = None
    except ValueError as error:
        problem = str(error)

    before = Store(db).get(report_id)
    response = decide(api, report_id, **body)
    if problem is None:
        assert_envelope(response, 200, True)
        assert Store(db).get(report_id).decision is not None
    else:
        status = 409 if before.decision is not None else 422
        message = assert_envelope(response, status, False)["message"]
        if status == 422:
            assert message == f"The decision was not saved. {problem}."
        assert MARK not in message
        assert Store(db).get(report_id) == before


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"action": MARK},
        {"action": "approve", MARK: MARK},
        {"action": "approve", "decided_at": "2000-01-01T00:00:00+08:00"},
        {"action": "edit", "urgency": MARK},
        {"action": "edit", "duplicate_of": MARK},
        {"action": "edit", "barangay_code": MARK * 10},
        {"action": "edit", "clear_duplicate": "true"},
        {"action": "edit", "clear_duplicate": 1},
        {"action": "reject", "reason": MARK + "x" * 500},
        {"action": "reject", "reason": [MARK]},
        # Shapes the Decision schema refuses
        {"action": "reject"},
        {"action": "reject", "reason": "   "},
        {"action": "edit"},
        {"action": "approve", "urgency": "low"},
        {"action": "edit", "duplicate_of": "R001", "clear_duplicate": True},
        {"action": "edit", "barangay_code": "   "},
    ],
)
def test_a_bad_decision_body_is_422(api, db, body):
    add(db, 1)
    add(db, 2, hour=9)
    response = decide(api, "R002", **body)
    message = assert_envelope(response, 422, False)["message"]
    assert MARK not in message
    assert response.json()["report"] is None or MARK in response.json()["report"]["text"]
    assert Store(db).get("R002").decision is None


@pytest.mark.parametrize("field", ["reason", "barangay_code"])
def test_a_lone_surrogate_in_a_decision_is_422(api, db, field):
    add(db, 1)
    action = "reject" if field == "reason" else "edit"
    content = f'{{"action": "{action}", "{field}": "\\ud800"}}'.encode()
    content = with_dataset(api, content)
    response = api.post("/api/reports/R001/decision", content=content, headers=JSON)
    assert_envelope(response, 422, False)
    assert Store(db).get("R001").decision is None


@pytest.mark.parametrize("error", [RuntimeError, ValueError])
def test_an_unexpected_decision_error_is_hidden(api, db, monkeypatch, caplog, error):
    add(db, 1)

    def fail(*args, **kwargs):
        # A ValueError from reading a stored record must not be taken for a rule
        if error is ValueError:
            Report.model_validate({"id": SECRET})
        raise error(SECRET)

    monkeypatch.setattr(ReviewService, "decide", fail)
    response = decide(api, "R001", action="approve")
    body = assert_envelope(response, 500, False)
    assert body["message"] == "The decision was not saved."
    assert SECRET not in response.text and SECRET not in caplog.text


# Retry


def test_retry_processes_without_deciding_then_is_409(api, db, fake):
    claim(db)
    body = assert_envelope(retry(api, "R001"), 200, True)
    assert body["report"]["processing"] == "ok"
    assert Store(db).get("R001").decision is None

    before, calls, built = Store(db).get("R001"), fake.calls, fake.built
    again = assert_envelope(retry(api, "R001"), 409, False)
    assert again["message"] == "R001 already has results. Nothing was changed."
    assert (fake.calls, fake.built) == (calls, built)
    assert Store(db).get("R001") == before

    assert_envelope(decide(api, "R001", action="approve"), 200, True)
    decided = assert_envelope(retry(api, "R001"), 409, False)
    assert "already decided" in decided["message"]


def test_retry_without_a_model_is_503(api, db, fake, caplog):
    claim(db)
    fake.build_error = RuntimeError(SECRET)
    response = retry(api, "R001")
    body = assert_envelope(response, 503, False)
    assert "model is not available" in body["message"]
    assert SECRET not in response.text and SECRET not in caplog.text
    assert Store(db).get("R001").intake_result is None


def test_a_failed_retry_is_500(api, db, fake, caplog):
    claim(db)
    fake.error = RuntimeError(SECRET)
    response = retry(api, "R001")
    body = assert_envelope(response, 500, False)
    assert body["message"] == "Retry failed. The report was not changed."
    for text in (response.text, caplog.text):
        assert SECRET not in text and MARK not in text
    assert Store(db).get("R001").intake_result is None


# The dataset token


STALE = "The database changed. Nothing was changed."
WRITES = [
    ("/api/reports", {"text": "Fictional: help at Lahug."}),
    ("/api/reports/R001/decision", {"action": "approve"}),
    ("/api/reports/R002/retry", {}),
]


def test_the_list_names_its_database_and_simulation(api, db):
    first = view_of(api)
    assert first["simulation"] is None and first["dataset"]
    assert token(api) == first["dataset"]
    assert not db.exists()

    assert_envelope(start(api, {"interval_seconds": 30}), 200, True)
    wait_for(api, lambda s: s["sent"] == 1)
    during = view_of(api)
    assert during["simulation"] == {"running": True, "sent": 1, "total": 30}
    assert during["dataset"] != first["dataset"]

    assert_envelope(stop(api), 200, True)
    after = view_of(api)
    assert after["simulation"] is None
    assert after["dataset"] not in (first["dataset"], during["dataset"])


@pytest.mark.parametrize("change", ["start", "restart", "stop"])
def test_an_old_dataset_token_cannot_write(api, db, fake, change):
    sim = db.with_name(SIM)
    add(db, 1)
    claim(db, 2)

    def begin():
        assert_envelope(start(api, {"interval_seconds": 30}), 200, True)
        wait_for(api, lambda s: s["sent"] == 1)
        # Something for a retry to act on, if it were let through
        claim(sim, 2)

    if change != "start":
        begin()
    old = token(api)
    if change == "stop":
        assert_envelope(stop(api), 200, True)
    else:
        begin()

    paths = [db, sim]
    before = [path.read_bytes() for path in paths]
    for path, body in WRITES:
        response = api.post(path, json={**body, "dataset": old})
        reply = assert_envelope(response, 409, False)
        assert reply["message"] == STALE and reply["report"] is None, path
    assert [path.read_bytes() for path in paths] == before
    assert fake.built == 0 and fake.calls == 0


@pytest.mark.parametrize("path, body", WRITES)
@pytest.mark.parametrize(
    "extra, status",
    [
        ({}, 422),
        ({"dataset": None}, 422),
        ({"dataset": 5}, 422),
        ({"dataset": "x" * 65}, 422),
        ({"dataset": ""}, 409),
        ({"dataset": "0" * 32}, 409),
    ],
)
def test_a_write_needs_the_right_token(api, db, fake, path, body, extra, status):
    add(db, 1)
    claim(db, 2)
    before = db.read_bytes()
    response = api.post(path, json={**body, **extra})
    assert_envelope(response, status, False)
    assert db.read_bytes() == before and fake.built == 0


# Simulation


@pytest.mark.parametrize(
    "content",
    [
        b'{"interval_seconds": 1.9}',
        b'{"interval_seconds": 30.1}',
        b'{"interval_seconds": 0}',
        b'{"interval_seconds": "5"}',
        b'{"interval_seconds": true}',
        b'{"interval_seconds": NaN}',
        b'{"interval_seconds": Infinity}',
        b'{"interval": 5}',
    ],
)
def test_a_bad_start_is_422_and_starts_nothing(api, db, content):
    response = api.post("/api/simulation/start", content=content, headers=JSON)
    assert_envelope(response, 422, False)
    assert sim_status(api) is None and not db.with_name(SIM).exists()


def test_start_stop_restart_leaves_the_main_database_alone(api, db, tmp_path, fake):
    add(db, 1)
    before = db.read_bytes()
    bystanders = [tmp_path / name for name in (SIM + ".bak", "other-sim.db", "a-wal")]
    for path in bystanders:
        path.write_text("keep", encoding="utf-8")
    stale = [tmp_path / (SIM + suffix) for suffix in ("", "-wal", "-shm", "-journal")]
    for path in stale:
        path.write_bytes(b"stale junk " * 100)

    assert_envelope(start(api, {"interval_seconds": 30}), 200, True)
    status = wait_for(api, lambda s: s["sent"] == 1)
    assert status == {"running": True, "sent": 1, "total": 30}
    assert [item["id"] for item in listed(api)] == ["R001"]
    assert MARK not in listed(api)[0]["text"]
    for path in stale[1:]:
        assert not path.exists() or not path.read_bytes().startswith(b"stale junk")

    # A decision during the demo goes to the demo database
    assert_envelope(decide(api, "R001", action="approve"), 200, True)
    pasted = assert_envelope(submit(api), 200, True)
    assert pasted["report"]["id"] == "R031"

    # Restart while the feed is waiting
    began = time.monotonic()
    assert_envelope(start(api, {"interval_seconds": 30}), 200, True)
    assert time.monotonic() - began < 10
    wait_for(api, lambda s: s["sent"] == 1)
    assert len(feed_threads()) == 1
    assert [(i["id"], i["state"]) for i in listed(api)] == [("R001", "open")]

    assert_envelope(stop(api), 200, True)
    assert feed_threads() == [] and sim_status(api) is None
    assert db.read_bytes() == before
    assert [item["id"] for item in listed(api)] == ["R001"]
    assert MARK in listed(api)[0]["text"]
    assert all(path.read_text(encoding="utf-8") == "keep" for path in bystanders)
    assert_envelope(stop(api), 200, True)
    assert submit(api).json()["report"]["id"] == "R002"


def test_shutting_down_stops_the_feed(db, web, fake):
    with TestClient(create_app(db, web, fake), base_url=BASE) as c:
        assert_envelope(start(c), 200, True)
        assert len(feed_threads()) == 1
    assert feed_threads() == []
    assert not db.exists() and fake.built == 0


def test_a_start_that_cannot_load_changes_nothing(api, db, monkeypatch, tmp_path):
    sim = db.with_name(SIM)
    sim.write_bytes(b"left as it was")
    monkeypatch.setattr(simulation, "_DATASETS", (tmp_path / f"{SECRET}.jsonl",))
    response = start(api)
    body = assert_envelope(response, 500, False)
    assert body["message"] == "The simulation could not be started."
    assert SECRET not in response.text
    assert sim.read_bytes() == b"left as it was" and sim_status(api) is None


@pytest.mark.parametrize("name", [SIM, "FloodLine-Sim.DB"])
def test_a_main_database_with_the_simulation_name_is_refused(tmp_path, web, fake, name):
    path = tmp_path / name
    add(path, 1)
    before = path.read_bytes()
    with pytest.raises(ValueError):
        create_app(path, web, fake)
    assert path.read_bytes() == before


def test_a_simulation_file_that_is_the_main_database_is_not_deleted(api, db):
    add(db, 1)
    before = db.read_bytes()
    os.link(db, db.with_name(SIM))
    assert_envelope(start(api), 500, False)
    assert db.with_name(SIM).exists() and db.read_bytes() == before
    assert sim_status(api) is None


def test_the_full_replay_needs_no_model(api, db, fake, fast_feed, monkeypatch):
    empty, answered = [], []
    real = simulation._replay_model

    def spy():
        complete = real()

        def recorded(messages):
            reply = complete(messages)
            (answered if reply else empty).append(1)
            return reply

        return recorded

    monkeypatch.setattr(simulation, "_replay_model", spy)

    # Twice, so a restart replays just as well
    for _ in range(2):
        empty.clear()
        answered.clear()
        assert_envelope(start(api), 200, True)
        status = wait_for(api, lambda s: not s["running"])
        assert status == {"running": False, "sent": 30, "total": 30}
        items = listed(api)
        assert sorted(i["id"] for i in items) == [f"R{n:03d}" for n in range(1, 31)]
        assert len(answered) >= 30
        assert empty == [], f"{len(empty)} calls had no saved reply"
        assert [i["id"] for i in items if i["processing"] != "ok"] == []
        assert all(i["state"] == "open" and i["decision"] is None for i in items)
    assert fake.built == 0 and not db.exists()


def test_a_pasted_report_during_the_feed_keeps_ids_apart(api, fake, fast_feed):
    assert_envelope(start(api), 200, True)
    first = submit(api).json()["report"]["id"]
    wait_for(api, lambda s: not s["running"])
    second = submit(api).json()["report"]["id"]
    assert (first, second) == ("R031", "R032")
    assert sim_status(api)["sent"] == 30
    assert len(listed(api)) == 32


# Guarantees first tested through the Streamlit dashboard

HOSTILE = (
    f"{MARK} <script>alert('{MARK}')</script> **bold** "
    "[x](http://example.invalid) <img src=x onerror=alert(1)> `x` $x$"
)


def by_id(api):
    return {item["id"]: item for item in listed(api)}


def test_a_second_report_of_the_same_event_is_flagged_and_both_stay(
    api, db, fake, monkeypatch
):
    real = fake.complete

    def same(messages):
        if "same_incident" in messages[0]["content"]:
            return json.dumps({"same_incident": True})
        return real(messages)

    monkeypatch.setattr(fake, "complete", same)
    assert_envelope(submit(api, "Fictional: rescue needed at Lahug."), 200, True)
    assert_envelope(submit(api, "Fictional: still waiting at Lahug."), 200, True)
    items = by_id(api)
    assert set(items) == {"R001", "R002"}
    assert items["R002"]["duplicate_of"] == "R001"
    assert items["R002"]["duplicate_edited"] is False
    assert [i["state"] for i in items.values()] == ["open", "open"]
    assert all(r.decision is None for r in Store(db).records())


def test_clearing_a_duplicate_link_keeps_the_original(api, db):
    add(db, 1)
    add(db, 2, hour=9, duplicate_of="R001")
    response = decide(api, "R002", action="edit", clear_duplicate=True)
    item = assert_envelope(response, 200, True)["report"]
    assert (item["duplicate_of"], item["duplicate_edited"]) == (None, True)
    record = Store(db).get("R002")
    assert record.decision.clear_duplicate is True
    assert record.duplicate_result.duplicate_of == "R001"


def test_an_edit_keeps_the_original_results(api, db):
    add(db, 1)
    add(db, 2, hour=9)
    before = Store(db).get("R002")
    response = decide(
        api,
        "R002",
        action="edit",
        urgency="low",
        barangay_code=code_of("Apas"),
        duplicate_of="R001",
    )
    assert_envelope(response, 200, True)
    record = Store(db).get("R002")
    assert record.report == before.report
    assert record.priority == before.priority
    assert record.location_result == before.location_result
    assert record.duplicate_result == before.duplicate_result
    assert record.decision.duplicate_of == "R001"
    assert record.decision.barangay_code == code_of("Apas")


def test_an_unprocessed_report_can_be_edited_with_an_urgency_only(api, db):
    claim(db)
    refused = decide(api, "R001", action="edit", barangay_code=code_of("Lahug"))
    assert "needs urgency" in assert_envelope(refused, 422, False)["message"]
    assert Store(db).get("R001").decision is None

    saved = decide(
        api, "R001", action="edit", urgency="critical", barangay_code=code_of("Lahug")
    )
    item = assert_envelope(saved, 200, True)["report"]
    assert (item["urgency"], item["original_urgency"]) == ("critical", None)
    assert item["processing"] == "unprocessed"
    assert item["barangay"]["name"] == "Lahug"


@pytest.mark.parametrize(
    "extra",
    [
        {"urgency": "low"},
        {"barangay_code": "APAS"},
        {"duplicate_of": "R001"},
        {"clear_duplicate": True},
    ],
)
def test_an_approval_that_carries_an_edit_does_not_approve(api, db, extra):
    add(db, 1)
    add(db, 2, hour=9)
    if extra.get("barangay_code") == "APAS":
        extra = {"barangay_code": code_of("Apas")}
    assert_envelope(decide(api, "R002", action="approve", **extra), 422, False)
    assert Store(db).get("R002").decision is None


@pytest.mark.parametrize(
    "body", [{"action": "approve"}, {"action": "edit", "urgency": "low"}]
)
def test_an_approved_report_cannot_be_decided_again(api, db, body):
    add(db, 1)
    assert_envelope(decide(api, "R001", action="approve"), 200, True)
    saved = Store(db).get("R001").decision
    assert_envelope(decide(api, "R001", **body), 409, False)
    assert Store(db).get("R001").decision == saved


def test_a_manual_review_report_cannot_be_retried_or_approved(api, db, fake):
    fake.reply = "not json"
    assert_envelope(submit(api), 200, True)
    calls = fake.calls
    message = assert_envelope(retry(api, "R001"), 409, False)["message"]
    assert "already has results" in message
    assert fake.calls == calls
    assert_envelope(decide(api, "R001", action="approve"), 422, False)
    assert Store(db).get("R001").decision is None


def test_links_to_a_rejected_report_are_marked(api, db):
    add(db, 1)
    add(db, 2, hour=9, duplicate_of="R001")
    add(db, 3, hour=10)
    assert_envelope(
        decide(api, "R003", action="edit", duplicate_of="R001"), 200, True
    )
    assert not any(i["duplicate_rejected"] for i in listed(api))
    # Rejected after both links were made
    assert_envelope(decide(api, "R001", action="reject", reason="x"), 200, True)
    items = by_id(api)
    for report_id in ("R002", "R003"):
        assert items[report_id]["duplicate_of"] == "R001"
        assert items[report_id]["duplicate_rejected"] is True
    assert items["R001"]["duplicate_rejected"] is False


def test_an_incomplete_duplicate_check_is_visible(api, db):
    report = Report(
        id="R001", received_at="2026-01-01T08:00:00+08:00", text="Fictional."
    )
    Store(db).add(
        report,
        IntakeResult("R001", IntakeStatus.EXTRACTED, None, None, 1),
        locate("nowhere known"),
        DuplicateResult(None, False, "location not confirmed"),
        Priority(Urgency.HIGH, ["hazard is flood"]),
    )
    (item,) = listed(api)
    assert item["duplicate_checked"] is False
    assert item["duplicate_note"] == "location not confirmed"
    assert item["barangay"] is None


def test_no_model_is_built_for_reading_or_deciding(db, web, monkeypatch):
    """With the real default factory: no .env is read and no client is made."""

    def forbidden(*args, **kwargs):
        raise AssertionError(".env was read or a model was built")

    monkeypatch.setattr(client, "load_dotenv", forbidden)
    add(db, 1)
    add(db, 2, hour=9)
    add(db, 3, hour=10)
    claim(db, 4, hour=11)
    with TestClient(create_app(db_path=db, web_dir=web), base_url=BASE) as c:
        assert len(listed(c)) == 4
        assert_envelope(decide(c, "R001", action="approve"), 200, True)
        assert_envelope(decide(c, "R002", action="edit", urgency="low"), 200, True)
        assert_envelope(decide(c, "R003", action="reject", reason="x"), 200, True)
    decisions = [r.decision is not None for r in Store(db).records()]
    assert decisions == [True, True, True, False]


def test_the_default_database_path(web, fake, tmp_path, monkeypatch):
    monkeypatch.delenv("FLOODLINE_DB")
    monkeypatch.setattr(app_module, "DEFAULT_DB_PATH", tmp_path / "default.db")
    add(tmp_path / "default.db", 7)
    with TestClient(create_app(web_dir=web, model_factory=fake), base_url=BASE) as c:
        assert [item["id"] for item in listed(c)] == ["R007"]


def test_hostile_text_is_only_ever_data(api, db, fake, caplog):
    fake.place = f"Lahug <b>{MARK}</b> <script>{MARK}</script>"
    with caplog.at_level(logging.DEBUG):
        first = submit(api, HOSTILE)
        second = submit(api, HOSTILE + " again")
        rejected = decide(api, "R002", action="reject", reason=HOSTILE)
        approved = decide(api, "R001", action="approve")
        listing = api.get("/api/reports")
    for response in (first, second, rejected, approved):
        assert MARK not in assert_envelope(response, 200, True)["message"]
    assert listing.headers["content-type"] == "application/json"
    assert_safe_headers(listing)
    items = {item["id"]: item for item in listing.json()["reports"]}
    assert items["R001"]["text"] == HOSTILE
    assert items["R001"]["place_text"] == fake.place
    assert items["R002"]["decision"]["reason"] == HOSTILE
    assert Store(db).get("R002").decision.reason == HOSTILE
    assert MARK not in caplog.text


def test_the_web_console_never_renders_raw_html():
    sources = sorted((ROOT / "web" / "src").rglob("*.ts*"))
    assert sources
    unsafe = ("dangerouslySetInnerHTML", "innerHTML", "insertAdjacentHTML", "setHTML")
    found = [
        (path.name, word)
        for path in sources
        for word in unsafe
        if word in path.read_text(encoding="utf-8")
    ]
    assert found == []
