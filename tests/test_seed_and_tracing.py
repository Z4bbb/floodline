"""The demo seed script, the barangay centres and tracing staying off (M7).

No test reads .env or uses the network. Every database is in a temporary folder.
All report content here is fictional.
"""

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from langsmith import Client
from langsmith import utils as langsmith_utils

from evaluation import evaluate, seed_demo
from floodline.ai import client
from floodline.api import create_app
from floodline.graph import ReviewService
from floodline.graph import nodes as graph_nodes
from floodline.matching import load_barangays, load_centres
from floodline.schemas import Action, Decision, Report
from floodline.schemas.report import load_labeled_reports
from floodline.storage import Store

ROOT = Path(__file__).resolve().parents[1]
LINKS = {"R011": "R001", "R019": "R002", "R023": "R003", "R027": "R008"}


@pytest.fixture(autouse=True)
def offline(monkeypatch, tmp_path):
    real_connect = socket.socket.connect

    def forbidden(*args, **kwargs):
        raise AssertionError("a test tried to reach the real model or the network")

    def loopback_only(sock, address):
        if address[0] not in ("127.0.0.1", "::1"):
            forbidden()
        return real_connect(sock, address)

    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setattr(client, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setattr(client, "OpenAI", forbidden)
    monkeypatch.setattr(evaluate, "deepseek_model", forbidden)
    monkeypatch.setattr(socket.socket, "connect", loopback_only)
    monkeypatch.setenv("FLOODLINE_DB", str(tmp_path / "demo.db"))


@pytest.fixture
def db(tmp_path):
    return tmp_path / "demo.db"


def links(records):
    return {
        r.report.id: r.duplicate_result.duplicate_of
        for r in records
        if r.duplicate_result and r.duplicate_result.duplicate_of
    }


def items():
    return load_labeled_reports(*seed_demo.DATASETS)


# seed_demo


def test_seed_fills_an_empty_database(db):
    records = seed_demo.seed_demo(db)
    assert len(records) == 30
    assert links(records) == LINKS
    assert all(r.decision is None for r in records)
    stored = Store(db).records()
    assert sorted(r.report.id for r in stored) == [f"R{n:03d}" for n in range(1, 31)]
    assert links(stored) == LINKS
    assert {r.report.id: r.report for r in stored} == {
        i.report.id: i.report for i in items()
    }


def test_the_seeded_reports_can_be_decided_and_shown(db, tmp_path):
    seed_demo.seed_demo(db)

    def no_model():
        raise AssertionError("reading or deciding built a model")

    app = create_app(db, tmp_path / "no-web", no_model)
    with TestClient(app, base_url="http://127.0.0.1:8000") as api:
        body = api.get("/api/reports").json()
        shown = body["reports"]
        assert sorted(i["id"] for i in shown) == [f"R{n:03d}" for n in range(1, 31)]
        assert {i["id"]: i["text"] for i in shown} == {
            i.report.id: i.report.text for i in items()
        }
        assert any(i["barangay"] and i["barangay"]["lat"] for i in shown)
        ready = next(i["id"] for i in shown if i["urgency"] is not None)
        response = api.post(
            f"/api/reports/{ready}/decision",
            json={"dataset": body["dataset"], "action": "approve"},
        )
        assert response.status_code == 200, response.text
    assert Store(db).get(ready).decision.action == Action.APPROVE


def test_seed_refuses_a_database_with_reports(db):
    Store(db).claim(
        Report(id="R500", received_at="2026-01-01T08:00:00+08:00", text="Fictional.")
    )
    before = Store(db).records()
    with pytest.raises(seed_demo.DatabaseNotEmptyError):
        seed_demo.seed_demo(db)
    assert Store(db).records() == before


def test_seeding_twice_changes_nothing(db, capsys):
    seed_demo.main(["--db", str(db)])
    out = capsys.readouterr().out
    assert "added 30 reports" in out
    for later, first in LINKS.items():
        assert f"{later} -> {first}" in out
    assert not [i for i in items() if i.report.text in out]
    before = Store(db).records()
    with pytest.raises(SystemExit) as stopped:
        seed_demo.main(["--db", str(db)])
    assert "already has reports" in str(stopped.value.code)
    assert Store(db).records() == before


def test_seed_accepts_an_existing_empty_database(db):
    Store(db)
    assert len(seed_demo.seed_demo(db)) == 30


def altered(tmp_path, source, change):
    lines = source.read_text(encoding="utf-8").splitlines()
    path = tmp_path / source.name
    path.write_text("\n".join(change(lines)) + "\n", encoding="utf-8")
    return path


def wrong_hash(lines):
    last = json.loads(lines[-1])
    last["messages_sha256"] = "0" * 64
    return [*lines[:-1], json.dumps(last)]


def missing_last(lines):
    return lines[:-1]


def not_json(lines):
    return [*lines, "not json"]


def extra_reply(lines):
    last = json.loads(lines[-1])
    last["replies"].append("{}")
    return [*lines[:-1], json.dumps(last)]


@pytest.mark.parametrize("which", ["REPLIES", "COMPARE_REPLIES"])
@pytest.mark.parametrize("change", [wrong_hash, missing_last, not_json, extra_reply])
def test_bad_saved_replies_create_nothing(db, tmp_path, monkeypatch, which, change):
    path = altered(tmp_path, getattr(seed_demo, which), change)
    monkeypatch.setattr(seed_demo, which, path)
    with pytest.raises(seed_demo.ReplayError):
        seed_demo.seed_demo(db)
    assert not db.exists()


@pytest.mark.parametrize("which", ["REPLIES", "COMPARE_REPLIES"])
def test_a_missing_replies_file_exits_with_an_error(db, tmp_path, monkeypatch, which):
    monkeypatch.setattr(seed_demo, which, tmp_path / "gone.jsonl")
    with pytest.raises(SystemExit) as stopped:
        seed_demo.main(["--db", str(db)])
    assert str(stopped.value.code).startswith("error:")
    assert not db.exists()


def test_a_changed_report_no_longer_matches_and_creates_nothing(
    db, tmp_path, make_item, write_jsonl
):
    path = write_jsonl("changed.jsonl", make_item("R001", text="Changed fictional."))
    with pytest.raises(SystemExit) as stopped:
        seed_demo.main([str(path), "--db", str(db)])
    assert "Changed fictional" not in str(stopped.value.code)
    assert not db.exists()


@pytest.mark.parametrize("line", ["{broken", None])
def test_a_bad_dataset_creates_nothing(db, tmp_path, write_jsonl, line):
    path = write_jsonl("bad.jsonl", line) if line else tmp_path / "none.jsonl"
    with pytest.raises(SystemExit) as stopped:
        seed_demo.main([str(path), "--db", str(db)])
    assert str(stopped.value.code).startswith("error:")
    assert not db.exists()


def test_a_file_that_is_not_a_database_is_left_as_it_is(db):
    content = b"fictional text, not a database " * 100
    db.write_bytes(content)
    with pytest.raises(SystemExit):
        seed_demo.main(["--db", str(db)])
    assert db.read_bytes() == content


def test_the_script_runs_from_the_command_line_without_a_key(db, tmp_path):
    env = {k: v for k, v in os.environ.items() if k != "DEEPSEEK_API_KEY"}
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    done = subprocess.run(
        [sys.executable, str(ROOT / "evaluation" / "seed_demo.py"), "--db", str(db)],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert done.returncode == 0, done.stderr
    assert "added 30 reports" in done.stdout
    assert len(Store(db).records()) == 30


# Barangay centres


def test_every_listed_barangay_has_a_centre_in_metro_cebu():
    centres = load_centres()
    assert set(centres) == {b.code for _, b in load_barangays()}
    for latitude, longitude in centres.values():
        assert 10.0 < latitude < 10.8
        assert 123.6 < longitude < 124.2


def test_centres_cannot_be_changed():
    centres = load_centres()
    with pytest.raises(TypeError):
        centres["X"] = (0.0, 0.0)


def centres_folder(tmp_path, *rows, header="code,latitude,longitude"):
    (tmp_path / "centres.csv").write_text(
        "\n".join([header, *rows]) + "\n", encoding="utf-8"
    )
    return tmp_path


def test_centres_load_from_a_folder(tmp_path):
    folder = centres_folder(tmp_path, " A ,10.5,123.5", "B,-90,180")
    assert dict(load_centres(folder)) == {"A": (10.5, 123.5), "B": (-90.0, 180.0)}


@pytest.mark.parametrize(
    "rows",
    [
        ["A,91,123"],
        ["A,10,181"],
        ["A,nan,123"],
        ["A,10,inf"],
        ["A,north,123"],
        ["A,,123"],
        ["A,10"],
        [",10,123"],
        ["A,10,123", "A,11,123"],
    ],
)
def test_bad_centres_are_refused(tmp_path, rows):
    with pytest.raises(ValueError):
        load_centres(centres_folder(tmp_path, *rows))


def test_missing_centre_column_or_file(tmp_path):
    with pytest.raises(OSError):
        load_centres(tmp_path / "nowhere")
    with pytest.raises(ValueError):
        load_centres(centres_folder(tmp_path, "A,10", header="code,latitude"))


# Tracing stays off


TRACING_VARS = (
    "LANGSMITH_TRACING",
    "LANGSMITH_TRACING_V2",
    "LANGCHAIN_TRACING_V2",
    "LANGCHAIN_TRACING",
)


@pytest.fixture(params=[*TRACING_VARS, "LANGCHAIN_HANDLER"])
def tracing_on(request, monkeypatch):
    """Switch tracing on in the environment and record anything that would leave."""
    leaks = []

    def blocked(*args, **kwargs):
        leaks.append("network or run")
        raise OSError("blocked by the test")

    for name in (*TRACING_VARS, "LANGCHAIN_HANDLER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv(
        request.param, "langchain" if request.param.endswith("HANDLER") else "true"
    )
    monkeypatch.setenv("LANGSMITH_API_KEY", "fictional-key")
    monkeypatch.setattr(socket, "getaddrinfo", blocked)
    monkeypatch.setattr(Client, "create_run", blocked)
    monkeypatch.setattr(Client, "update_run", blocked)
    langsmith_utils.get_env_var.cache_clear()
    yield request.param, leaks
    monkeypatch.undo()
    langsmith_utils.get_env_var.cache_clear()


def test_every_graph_run_is_untraced(db, monkeypatch, tracing_on):
    name, leaks = tracing_on
    if name in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2"):
        # Without this, the test would prove nothing
        assert langsmith_utils.tracing_is_enabled()
    seen = []

    def model(messages):
        seen.append(("model", langsmith_utils.tracing_is_enabled()))
        return json.dumps(
            {
                "place_text": "Lahug",
                "people": 1,
                "vulnerable": [],
                "hazard": "flood",
                "need": "rescue",
            }
        )

    real_interrupt = graph_nodes.interrupt

    def interrupt(value):
        seen.append(("approval", langsmith_utils.tracing_is_enabled()))
        return real_interrupt(value)

    monkeypatch.setattr(graph_nodes, "interrupt", interrupt)
    at = "2026-01-01T12:00:00+08:00"
    first = Report(id="R001", received_at=at, text="Fictional.")
    second = Report(id="R002", received_at=at, text="Fictional again.")
    with ReviewService(db, model) as service:
        service.submit(first)
        Store(db).claim(second)
        service.retry("R002")
        service.decide("R001", Decision(action="approve", decided_at=at))

    # submit and retry reach the model and the pause, the resume reaches the pause
    assert [kind for kind, _ in seen].count("model") == 2
    assert [kind for kind, _ in seen].count("approval") == 3
    assert not any(enabled for _, enabled in seen)
    assert leaks == []


def test_every_run_through_the_api_is_untraced(db, tmp_path, tracing_on):
    """The API runs the graph in worker threads."""
    _, leaks = tracing_on
    seen = []

    def model(messages):
        seen.append(langsmith_utils.tracing_is_enabled())
        if "same_incident" in messages[0]["content"]:
            return json.dumps({"same_incident": False})
        return json.dumps(
            {
                "place_text": "Lahug",
                "people": 1,
                "vulnerable": [],
                "hazard": "flood",
                "need": "rescue",
            }
        )

    Store(db).claim(
        Report(id="R001", received_at="2026-01-01T08:00:00+08:00", text="Fictional.")
    )
    app = create_app(db, tmp_path / "no-web", lambda: model)
    with TestClient(app, base_url="http://127.0.0.1:8000") as api:
        dataset = api.get("/api/reports").json()["dataset"]
        for path, body in (
            ("/api/reports", {"text": "Fictional: help at Lahug."}),
            ("/api/reports/R001/retry", {}),
            ("/api/reports/R001/decision", {"action": "approve"}),
        ):
            response = api.post(path, json={**body, "dataset": dataset})
            assert response.json()["level"] == "success", response.text

    assert seen and not any(seen)
    assert leaks == []
