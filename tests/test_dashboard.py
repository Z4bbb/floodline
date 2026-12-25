"""The dashboard and map (M7), driven with Streamlit's AppTest and fake models only.

No test reads .env or uses the network. Every database is in a temporary folder.
All report content here is fictional.
"""

import json
import re
import socket
import tomllib
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from html.parser import HTMLParser
from pathlib import Path

import folium
import pytest
import streamlit as st
from streamlit import config
from streamlit.testing.v1 import AppTest

import floodline.matching
from floodline.ai import DuplicateResult, IntakeResult, IntakeStatus, client
from floodline.graph.review import DEFAULT_DB_PATH, ReviewService
from floodline.matching import (
    Barangay,
    LocationResult,
    LocationStatus,
    load_barangays,
    load_centres,
    locate,
)
from floodline.priority import Priority
from floodline.schemas import Action, Decision, Report, Urgency
from floodline.storage import Store
from floodline.ui import actions, mapview, model_factory, view
from floodline.ui.mapview import check_assets, map_html

ROOT = Path(__file__).resolve().parents[1]
APP = str(ROOT / "src" / "floodline" / "ui" / "app.py")
MARK = "ZZMARK"
HOSTILE = (
    f"{MARK} <script>alert('{MARK}')</script> **bold {MARK}** "
    f"[{MARK}](http://example.invalid) <img src=x onerror=alert(1)> `{MARK}` $x$"
)
SECRET = "SECRETDETAIL"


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
    monkeypatch.setattr(model_factory, "make_model", forbidden)
    monkeypatch.setenv("FLOODLINE_DB", str(tmp_path / "ui.db"))
    # The app refuses to run otherwise, whatever folder the tests are started from
    with server_address("localhost"):
        yield


@contextmanager
def server_address(value):
    """Set the real option. patch_config_options does not reach st.get_option."""
    before = config.get_option("server.address")
    config.set_option("server.address", value)
    try:
        yield
    finally:
        config.set_option("server.address", before)


@pytest.fixture
def db(tmp_path):
    return tmp_path / "ui.db"


class Fake:
    """One fake for both extraction and comparison. Counts builds and calls."""

    def __init__(self, place="Lahug", need="rescue", *, same=False, reply=None):
        self.place, self.need, self.same, self.reply = place, need, same, reply
        self.built = 0
        self.calls = 0
        self.error = None

    def __call__(self, messages):
        self.calls += 1
        if self.error:
            raise self.error
        if "same_incident" in messages[0]["content"]:
            return json.dumps({"same_incident": self.same})
        if self.reply is not None:
            return self.reply
        return json.dumps(
            {
                "place_text": self.place,
                "people": 2,
                "vulnerable": ["child"],
                "hazard": "flood",
                "need": self.need,
            }
        )

    def make(self):
        self.built += 1
        return self


@pytest.fixture
def fake(monkeypatch):
    model = Fake()
    monkeypatch.setattr(model_factory, "make_model", model.make)
    return model


@pytest.fixture
def broken_factory(monkeypatch):
    builds = []

    def make():
        builds.append(1)
        raise RuntimeError(f"{SECRET} could not build")

    monkeypatch.setattr(model_factory, "make_model", make)
    return builds


def code_of(name, city="Cebu City"):
    (code,) = {
        b.code for _, b in load_barangays() if b.name == name and b.city == city
    }
    return code


def add(
    db,
    number,
    *,
    hour=8,
    urgency=Urgency.HIGH,
    place="Lahug",
    text=None,
    duplicate_of=None,
):
    """Store a processed report directly. urgency None means manual review."""
    report = Report(
        id=f"R{number:03d}",
        received_at=f"2026-01-01T{hour:02d}:00:00+08:00",
        text=text or f"Fictional flood, report {number}.",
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
    return report


def claim(db, number=1, *, hour=8, text=None):
    report = Report(
        id=f"R{number:03d}",
        received_at=f"2026-01-01T{hour:02d}:00:00+08:00",
        text=text or f"Fictional unprocessed report {number}.",
    )
    Store(db).claim(report)
    return report


def open_app():
    at = AppTest.from_file(APP, default_timeout=60)
    at.run()
    assert not at.exception
    return at


def click(at, key):
    at.button(key=key).click().run()
    assert not at.exception
    return at


def paste(at, text):
    at.text_area(key="paste").input(text)
    return click(at, "submit_report")


def box(at):
    return at.text_area(key="paste").value


def walk(node):
    yield node
    for child in (getattr(node, "children", None) or {}).values():
        yield from walk(child)


def tab(at, label):
    (found,) = [t for t in at.tabs if t.label == label]
    return found


def texts(node):
    return [element.value for element in node.get("text")]


def cards(node):
    return [element.label for element in node.get("expander")]


def map_page(at):
    return at.get("iframe")[0].proto.srcdoc


def keys(at):
    return {button.key for button in at.button}


def messages(at, kind):
    return [element.value for element in getattr(at, kind)]


def assert_only_plain(at, marker=MARK):
    """The marker appears, and only in st.text or st.code elements."""
    seen = 0
    for node in walk(at._tree):
        proto = getattr(node, "proto", None)
        if proto is not None and marker in str(proto):
            assert node.type in ("text", "code"), (node.type, str(proto)[:200])
            seen += 1
    assert seen


# End to end: the milestone's done condition


def test_a_pasted_report_shows_in_the_queue_and_on_the_map(db, fake):
    at = open_app()
    assert any("No reports are waiting" in v for v in messages(at, "info"))
    assert "No report has a confirmed place." in texts(tab(at, "Map"))
    assert fake.built == 0

    text = "Fictional: two people and a child need rescue at Lahug."
    paste(at, text)

    assert messages(at, "success") == ["R001 is in the queue for your decision."]
    queue = tab(at, "Queue")
    assert cards(queue) == ["R001 | CRITICAL"]
    assert text in texts(queue)
    assert "approve_R001" in keys(at)
    map_tab = tab(at, "Map")
    assert (
        "Lahug, Cebu City: 1 report(s). Highest urgency: CRITICAL." in texts(map_tab)
    )
    page = map_page(at)
    latitude, longitude = load_centres()[code_of("Lahug")]
    assert "Lahug, Cebu City: 1 report(s)" in page
    assert "CRITICAL: 1" in page
    assert str(latitude) in page and str(longitude) in page
    assert text not in page
    record = Store(db).get("R001")
    assert record.report.text == text and record.decision is None
    assert record.report.received_at.utcoffset() == timedelta(hours=8)
    assert fake.built == 1
    # The box is emptied
    assert box(at) == ""


def test_a_second_report_of_the_same_event_is_flagged_and_both_stay(db, fake):
    fake.same = True
    at = open_app()
    paste(at, "Fictional: rescue needed at Lahug.")
    paste(at, "Fictional: still waiting for rescue at Lahug.")
    assert cards(tab(at, "Queue")) == [
        "R001 | CRITICAL",
        "R002 | CRITICAL | POSSIBLE DUPLICATE of R001",
    ]
    assert any("Nothing is merged or removed" in v for v in messages(at, "warning"))
    assert "Lahug, Cebu City: 2 report(s). Highest urgency: CRITICAL." in texts(
        tab(at, "Map")
    )


@pytest.mark.parametrize("text", ["", "   \n\t "])
def test_blank_text_is_refused_and_nothing_is_stored(db, fake, text):
    at = open_app()
    paste(at, text)
    assert messages(at, "error")[1:] == ["Enter the report text first."]
    assert Store(db).records() == []
    assert fake.calls == 0


REPEAT = "Fictional: rescue needed at Lahug."


def repeat_warnings(at):
    return [v for v in messages(at, "warning") if "NOT been sent again" in v]


def test_a_repeated_text_is_kept_in_the_box_and_not_sent(db, fake):
    at = open_app()
    paste(at, REPEAT)
    assert "submit_anyway" not in keys(at)
    calls = fake.calls
    for _ in range(2):
        paste(at, REPEAT)
        assert box(at) == REPEAT
        (warning,) = repeat_warnings(at)
        assert "submitted as R001" in warning
        assert "submit_anyway" in keys(at)
        assert fake.calls == calls
        assert len(Store(db).records()) == 1


def test_submit_anyway_stores_the_second_report(db, fake):
    at = open_app()
    paste(at, REPEAT)
    paste(at, REPEAT)
    click(at, "submit_anyway")
    assert [r.report.text for r in Store(db).records()] == [REPEAT, REPEAT]
    assert box(at) == ""
    assert repeat_warnings(at) == []
    assert "submit_anyway" not in keys(at)
    # The next repeat is held again, and names the latest id
    paste(at, REPEAT)
    assert "submitted as R002" in repeat_warnings(at)[0]
    assert len(Store(db).records()) == 2


def test_other_text_after_a_repeat_warning_is_sent(db, fake):
    at = open_app()
    paste(at, REPEAT)
    paste(at, REPEAT)
    paste(at, "Fictional: another report at Lahug.")
    assert len(Store(db).records()) == 2
    assert repeat_warnings(at) == []
    assert "submit_anyway" not in keys(at)


def test_a_new_session_does_not_hold_back_the_same_text(db, fake):
    paste(open_app(), REPEAT)
    paste(open_app(), REPEAT)
    assert len(Store(db).records()) == 2


def test_text_stays_in_the_box_when_it_could_not_be_saved(db, fake, monkeypatch):
    at = open_app()

    def fail(*args, **kwargs):
        raise RuntimeError(SECRET)

    with monkeypatch.context() as patch:
        patch.setattr(Store, "claim", fail)
        paste(at, REPEAT)
        assert "The report was not saved." in messages(at, "error")
        assert box(at) == REPEAT
    # Nothing was stored, so sending it again is not a repeat
    click(at, "submit_report")
    assert [r.report.text for r in Store(db).records()] == [REPEAT]


def test_the_report_box_has_a_length_limit_and_a_fictional_data_warning(fake):
    at = open_app()
    assert at.text_area(key="paste").proto.max_chars == 2000
    assert any("Fictional data only" in v for v in messages(at, "warning"))
    assert any("PROTOTYPE" in v for v in messages(at, "error"))


def test_an_unusable_reply_goes_to_manual_review_and_cannot_be_approved(db, fake):
    fake.reply = "not json"
    at = open_app()
    paste(at, "Fictional: help at Lahug.")
    assert any("MANUAL REVIEW" in v for v in messages(at, "warning"))
    assert cards(tab(at, "Queue")) == [
        "R001 | MANUAL REVIEW | NO URGENCY | PLACE NOT CONFIRMED"
    ]
    assert "approve_R001" not in keys(at)
    assert "retry_R001" not in keys(at)
    assert "R001 | MANUAL REVIEW | NO URGENCY | PLACE NOT CONFIRMED" in texts(
        tab(at, "Map")
    )


def test_a_model_failure_while_processing_leaves_the_report_queued(db, fake):
    fake.error = RuntimeError(f"{SECRET} boom")
    at = open_app()
    paste(at, "Fictional: help at Lahug.")
    assert any("NOT PROCESSED" in v for v in messages(at, "warning"))
    assert "Details: RuntimeError" in texts(at)
    assert not any(SECRET in str(getattr(n, "proto", "")) for n in walk(at._tree))
    record = Store(db).get("R001")
    assert record.intake_result is None
    assert "retry_R001" in keys(at)


# The model factory failing, and retry


def test_without_a_model_the_report_is_queued_not_processed(db, broken_factory):
    at = open_app()
    assert broken_factory == []
    paste(at, "Fictional: help at Lahug.")
    assert any("NOT PROCESSED" in v for v in messages(at, "warning"))
    assert "Details: RuntimeError" in texts(at)
    assert not any(SECRET in str(getattr(n, "proto", "")) for n in walk(at._tree))
    assert cards(tab(at, "Queue")) == [
        "R001 | NOT PROCESSED | NO URGENCY | PLACE NOT CONFIRMED"
    ]
    assert any("NOT PROCESSED" in v and "R001" in v for v in messages(at, "error"))
    assert "approve_R001" not in keys(at)

    click(at, "retry_R001")
    assert "Retry failed. R001 was not changed." in messages(at, "error")
    assert "Details: RuntimeError" in texts(at)
    record = Store(db).get("R001")
    assert record.intake_result is None and record.decision is None


def test_retry_processes_an_unprocessed_report_without_deciding(db, fake):
    claim(db)
    at = open_app()
    assert fake.built == 0
    click(at, "retry_R001")
    assert messages(at, "success") == ["R001 is in the queue for your decision."]
    record = Store(db).get("R001")
    assert record.intake_result.status == IntakeStatus.EXTRACTED
    assert record.decision is None
    assert "retry_R001" not in keys(at)
    assert "approve_R001" in keys(at)


def test_a_stale_retry_changes_nothing(db, fake):
    claim(db)
    assert actions.retry_report("R001").level == "success"
    before = Store(db).get("R001")
    calls = fake.calls
    outcome = actions.retry_report("R001")
    assert (outcome.level, outcome.detail) == (
        "error",
        "report R001 already has results",
    )
    assert fake.calls == calls
    assert Store(db).get("R001") == before


@pytest.mark.parametrize("report_id", ["R999", "nonsense"])
def test_retrying_an_unknown_report_is_an_error(fake, report_id):
    outcome = actions.retry_report(report_id)
    assert outcome.level == "error"
    assert fake.calls == 0


# Decisions


def test_approve_through_the_dashboard(db):
    add(db, 1)
    at = open_app()
    click(at, "approve_R001")
    assert messages(at, "success") == ["Decision saved for R001."]
    assert Store(db).get("R001").decision.action == Action.APPROVE
    assert cards(tab(at, "Queue")) == []
    assert cards(tab(at, "Decided")) == ["R001 | APPROVED | HIGH"]
    assert "approve_R001" not in keys(at)


def test_edit_through_the_dashboard_keeps_the_originals(db):
    add(db, 1)
    add(db, 2, hour=9)
    original = Store(db).get("R002")
    at = open_app()
    at.selectbox(key="urgency_R002").set_value(Urgency.LOW)
    at.selectbox(key="barangay_R002").set_value(code_of("Apas"))
    at.selectbox(key="duplicate_R002").set_value("R001")
    click(at, "save_R002")
    assert messages(at, "success") == ["Decision saved for R002."]
    record = Store(db).get("R002")
    assert record.decision.urgency == Urgency.LOW
    assert record.decision.barangay_code == code_of("Apas")
    assert record.decision.duplicate_of == "R001"
    assert record.priority == original.priority
    assert record.location_result == original.location_result
    done = tab(at, "Decided")
    assert cards(done) == ["R002 | EDITED | LOW | DUPLICATE of R001"]
    shown = "\n".join(texts(done))
    assert "Urgency: LOW (set by coordinator)" in shown
    assert "Original from the rules: HIGH" in shown
    assert "Barangay: Apas, Cebu City (set by coordinator)" in shown
    assert "Original: Lahug, Cebu City" in shown
    # One st.text holds a line for every barangay
    assert "\n".join(texts(tab(at, "Map"))).splitlines()[:2] == [
        "Apas, Cebu City: 1 report(s). Highest urgency: LOW.",
        "Lahug, Cebu City: 1 report(s). Highest urgency: HIGH.",
    ]


def test_clearing_a_duplicate_link_through_the_dashboard(db):
    add(db, 1)
    add(db, 2, hour=9, duplicate_of="R001")
    at = open_app()
    at.selectbox(key="duplicate_R002").set_value("clear")
    click(at, "save_R002")
    assert Store(db).get("R002").decision.clear_duplicate is True
    done = tab(at, "Decided")
    assert cards(done) == ["R002 | EDITED | HIGH"]
    assert "Coordinator: duplicate link cleared" in texts(done)


def test_reject_through_the_dashboard_removes_it_from_the_map(db):
    add(db, 1)
    at = open_app()
    at.text_input(key="reason_R001").input("  Fictional prank  ")
    click(at, "rejectbtn_R001")
    assert messages(at, "success") == ["Decision saved for R001."]
    record = Store(db).get("R001")
    assert record.decision.action == Action.REJECT
    assert record.decision.reason == "Fictional prank"
    assert cards(tab(at, "Decided")) == ["R001 | REJECTED | HIGH"]
    assert "No report has a confirmed place." in texts(tab(at, "Map"))
    assert "None" in texts(tab(at, "Map"))
    assert len(at.get("iframe")) == 0


def test_an_unprocessed_report_can_be_edited_with_an_urgency_only(db):
    claim(db)
    at = open_app()
    at.selectbox(key="barangay_R001").set_value(code_of("Lahug"))
    click(at, "save_R001")
    assert "Details: an edit of a report without a priority needs urgency" in texts(at)
    assert Store(db).get("R001").decision is None

    at.selectbox(key="urgency_R001").set_value(Urgency.CRITICAL)
    click(at, "save_R001")
    assert Store(db).get("R001").decision.urgency == Urgency.CRITICAL
    assert "Lahug, Cebu City: 1 report(s). Highest urgency: CRITICAL." in texts(
        tab(at, "Map")
    )


@pytest.mark.parametrize("reason", ["", "    "])
def test_rejecting_without_a_reason_saves_nothing(db, reason):
    add(db, 1)
    at = open_app()
    at.text_input(key="reason_R001").input(reason)
    click(at, "rejectbtn_R001")
    assert "The decision for R001 was not saved." in messages(at, "error")
    assert "Details: a rejection needs a reason" in texts(at)
    assert Store(db).get("R001").decision is None


def test_an_edit_that_changes_nothing_saves_nothing(db):
    add(db, 1)
    at = open_app()
    click(at, "save_R001")
    assert "Details: an edit must change something" in texts(at)
    assert Store(db).get("R001").decision is None


def test_a_link_to_a_later_report_is_refused(db):
    add(db, 1)
    add(db, 2, hour=9)
    at = open_app()
    at.selectbox(key="duplicate_R001").set_value("R002")
    click(at, "save_R001")
    assert "The decision for R001 was not saved." in messages(at, "error")
    assert "Details: duplicate_of must not be received after the report" in texts(at)
    assert Store(db).get("R001").decision is None


def test_a_report_is_never_offered_as_its_own_duplicate(db):
    add(db, 1)
    add(db, 2, hour=9)
    at = open_app()
    assert at.selectbox(key="duplicate_R002").options == [
        "Clear the duplicate link",
        "Duplicate of R001",
    ]


@pytest.mark.parametrize("second", ["approve", "reject", "edit"])
def test_a_stale_second_session_cannot_decide_again(db, second):
    add(db, 1)
    first, stale = open_app(), open_app()
    click(first, "approve_R001")
    saved = Store(db).get("R001").decision
    if second == "approve":
        click(stale, "approve_R001")
    elif second == "reject":
        stale.text_input(key="reason_R001").input("Fictional")
        click(stale, "rejectbtn_R001")
    else:
        stale.selectbox(key="urgency_R001").set_value(Urgency.LOW)
        click(stale, "save_R001")
    assert Store(db).get("R001").decision == saved
    assert messages(stale, "error")[1:] == [ALREADY]
    assert messages(stale, "success") == []
    assert cards(tab(stale, "Decided")) == ["R001 | APPROVED | HIGH"]


ALREADY = "R001 was already decided. Nothing was changed."


def test_deciding_twice_is_refused_with_a_message(db):
    add(db, 1)
    assert actions.decide_report("R001", Action.APPROVE).level == "success"
    saved = Store(db).get("R001").decision
    outcome = actions.decide_report("R001", Action.REJECT, reason="Fictional")
    assert (outcome.level, outcome.message) == ("error", ALREADY)
    assert Store(db).get("R001").decision == saved


def test_a_stale_retry_of_a_decided_report_says_so(db, fake):
    claim(db)
    first, stale = open_app(), open_app()
    click(first, "retry_R001")
    click(first, "approve_R001")
    saved = Store(db).get("R001")
    calls = fake.calls
    click(stale, "retry_R001")
    assert messages(stale, "error")[1:] == [ALREADY]
    assert fake.calls == calls
    assert Store(db).get("R001") == saved


def test_a_stale_approve_with_edit_fields_set_changes_nothing(db):
    add(db, 1)
    first, stale = open_app(), open_app()
    click(first, "approve_R001")
    saved = Store(db).get("R001").decision
    stale.selectbox(key="urgency_R001").set_value(Urgency.LOW)
    click(stale, "approve_R001")
    assert Store(db).get("R001").decision == saved


@pytest.mark.parametrize(
    "key, value",
    [
        ("urgency_R002", Urgency.LOW),
        ("barangay_R002", "APAS"),
        ("duplicate_R002", "R001"),
        ("duplicate_R002", "clear"),
    ],
)
def test_approve_with_an_edit_field_set_warns_and_does_not_approve(db, key, value):
    add(db, 1)
    add(db, 2, hour=9)
    value = code_of("Apas") if value == "APAS" else value
    at = open_app()
    at.selectbox(key=key).set_value(value)
    click(at, "approve_R002")
    assert any("R002 was NOT approved" in v for v in messages(at, "warning"))
    assert messages(at, "success") == []
    assert Store(db).get("R002").decision is None
    assert at.selectbox(key=key).value == value


def test_clear_empties_the_edit_fields_of_one_report_only(db):
    add(db, 1)
    add(db, 2, hour=9)
    at = open_app()
    at.selectbox(key="urgency_R001").set_value(Urgency.MEDIUM)
    at.selectbox(key="urgency_R002").set_value(Urgency.LOW)
    at.selectbox(key="barangay_R002").set_value(code_of("Apas"))
    at.selectbox(key="duplicate_R002").set_value("R001")
    click(at, "clear_R002")
    for name in ("urgency", "barangay", "duplicate"):
        assert at.selectbox(key=f"{name}_R002").value is None
    assert at.selectbox(key="urgency_R001").value == Urgency.MEDIUM
    assert all(r.decision is None for r in Store(db).records())
    click(at, "approve_R002")
    assert Store(db).get("R002").decision.action == Action.APPROVE


# A link to a rejected report


def test_a_rejected_duplicate_target_is_marked(db):
    add(db, 1)
    add(db, 2, hour=9, duplicate_of="R001")
    add(db, 3, hour=10, duplicate_of="R001", place="nowhere known")
    at = open_app()
    assert "was REJECTED" not in " ".join(cards(tab(at, "Queue")))
    at.text_input(key="reason_R001").input("Fictional prank")
    click(at, "rejectbtn_R001")

    note = "(R001 was REJECTED)"
    queue = tab(at, "Queue")
    assert cards(queue)[0] == f"R002 | HIGH | POSSIBLE DUPLICATE of R001 {note}"
    assert any(f"Possible duplicate of R001 {note}." in v for v in messages(at, "warning"))
    assert f"Model or rule result: R001 {note}" in "\n".join(texts(queue))
    assert f"POSSIBLE DUPLICATE of R001 {note}" in "\n".join(texts(tab(at, "Map")))

    click(at, "approve_R002")
    done = tab(at, "Decided")
    assert f"R002 | APPROVED | HIGH | POSSIBLE DUPLICATE of R001 {note}" in cards(done)


def test_a_coordinator_link_to_a_report_rejected_later_is_marked(db):
    add(db, 1)
    add(db, 2, hour=9)
    store = Store(db)
    store.record_decision("R002", made(Action.EDIT, duplicate_of="R001"))
    store.record_decision("R001", made(Action.REJECT))
    done = tab(open_app(), "Decided")
    assert "R002 | EDITED | HIGH | DUPLICATE of R001 (R001 was REJECTED)" in cards(done)
    assert "Coordinator: duplicate of R001 (R001 was REJECTED)" in texts(done)


def test_rejected_helpers(db):
    add(db, 1)
    add(db, 2)
    add(db, 3)
    store = Store(db)
    store.record_decision("R001", made(Action.REJECT))
    store.record_decision("R002", made(Action.APPROVE))
    rejected = view.rejected_ids(store.records())
    assert rejected == frozenset({"R001"})
    assert view.rejected_note("R001", rejected) == " (R001 was REJECTED)"
    assert view.rejected_note("R002", rejected) == ""
    assert view.rejected_note(None, rejected) == ""


# The app only serves this computer


@pytest.mark.parametrize("address", [None, "", "0.0.0.0", "192.168.1.20", "::"])
def test_the_app_refuses_a_network_address(db, monkeypatch, address):
    add(db, 1, text=f"{MARK} fictional")
    loads = []
    monkeypatch.setattr(actions, "load_records", lambda: loads.append(1) or [])
    with server_address(address):
        assert st.get_option("server.address") == address
        at = open_app()
    assert any("only runs on this computer" in v for v in messages(at, "error"))
    assert loads == []
    assert len(at.tabs) == 0 and len(at.button) == 0 and len(at.text_area) == 0
    assert not any(MARK in str(getattr(n, "proto", "")) for n in walk(at._tree))


def test_the_app_runs_on_the_loopback_address(db):
    add(db, 1)
    with server_address("127.0.0.1"):
        at = open_app()
        assert cards(tab(at, "Queue")) == ["R001 | HIGH"]


# A map that cannot be built


def assert_other_tabs_work(at):
    assert cards(tab(at, "Queue")) == ["R001 | HIGH"]
    assert "submit_report" in keys(at) and "approve_R001" in keys(at)
    assert not any(SECRET in str(getattr(n, "proto", "")) for n in walk(at._tree))


def test_bad_centres_only_affect_the_map_tab(db, tmp_path, monkeypatch):
    add(db, 1)
    (tmp_path / "centres.csv").write_text(
        f"code,latitude,longitude\nA,{SECRET},1\n", encoding="utf-8"
    )
    real = floodline.matching.load_centres
    monkeypatch.setattr(floodline.matching, "load_centres", lambda: real(tmp_path))
    at = open_app()
    assert any("map could not be built" in v for v in messages(at, "error"))
    assert "Details: ValueError" in texts(tab(at, "Map"))
    assert len(at.get("iframe")) == 0
    assert_other_tabs_work(at)


def test_a_map_that_cannot_be_drawn_still_lists_the_places(db, monkeypatch):
    add(db, 1)

    def fail(points):
        raise ValueError(SECRET)

    monkeypatch.setattr(mapview, "map_html", fail)
    at = open_app()
    assert any("map could not be drawn" in v for v in messages(at, "error"))
    assert "Lahug, Cebu City: 1 report(s). Highest urgency: HIGH." in texts(
        tab(at, "Map")
    )
    assert_other_tabs_work(at)


# Only pinned files are loaded by the map


PINNED = {
    "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.js",
    "https://cdn.jsdelivr.net/npm/leaflet@1.9.4/dist/leaflet.css",
    "https://code.jquery.com/jquery-3.7.1.min.js",
}


class Assets(HTMLParser):
    def __init__(self):
        super().__init__()
        self.found = []

    def handle_starttag(self, tag, attrs):
        values = dict(attrs)
        if tag == "link" or (tag == "script" and "src" in values):
            self.found.append(values)


@pytest.mark.parametrize("count", [0, 1, 3])
def test_the_map_loads_only_the_three_pinned_files(count):
    barangay = Barangay(code="X", name="Sample", city="Sample City")
    points = [
        view.MapPoint(barangay, 10.3 + n / 10, 123.9, 1, Urgency.LOW, 0)
        for n in range(count)
    ]
    page = map_html(points)
    parser = Assets()
    parser.feed(page)
    urls = [a.get("src") or a.get("href") for a in parser.found]
    assert sorted(urls) == sorted(PINNED)
    for asset in parser.found:
        assert re.fullmatch(r"sha384-[A-Za-z0-9+/]{64}", asset["integrity"])
        assert asset["crossorigin"] == "anonymous"
    assert "@import" not in page and "AwesomeMarkers" not in page
    check_assets(page)


def test_building_the_map_leaves_folium_defaults_alone():
    before = list(folium.Map.default_js), list(folium.Map.default_css)
    map_html([])
    assert (list(folium.Map.default_js), list(folium.Map.default_css)) == before
    assert before[0] and before[1]


JS = "https://code.jquery.com/jquery-3.7.1.min.js"
HASH = "sha384-1H217gwSVyLSIfaLxHbE7dRb3v4mYCKbpQvzx0cegeju1MVsGrX5xXxAvs/HgeFs"
PIN = f'integrity="{HASH}" crossorigin="anonymous"'


@pytest.mark.parametrize(
    "tag",
    [
        '<script src="https://example.invalid/x.js"></script>',
        f'<script src="https://example.invalid/x.js" {PIN}></script>',
        f'<SCRIPT SRC="https://example.invalid/x.js" {PIN}></SCRIPT>',
        f'<script src="{JS}"></script>',
        f'<script src="{JS}" integrity="{HASH}"></script>',
        f'<script src="{JS}" crossorigin="anonymous"></script>',
        f'<script src="{JS}" integrity="sha384-wrong" crossorigin="anonymous">',
        f'<script src="{JS}" integrity="{HASH}" crossorigin="use-credentials">',
        "<script src></script>",
        f'<link rel="stylesheet" href="{JS}" {PIN}/>',
        '<link rel="stylesheet" href="https://example.invalid/x.css"/>',
        '<link rel="preconnect" href="https://example.invalid"/>',
        "<link rel='stylesheet'/>",
    ],
)
def test_check_assets_refuses_anything_not_pinned(tag):
    with pytest.raises(ValueError):
        check_assets(f"<html><head>{tag}</head></html>")


def test_check_assets_accepts_pinned_and_inline():
    check_assets(f'<script src="{JS}" {PIN}></script><script>var x = 1;</script>')


def test_map_html_fails_if_the_page_would_load_an_unpinned_file(monkeypatch):
    monkeypatch.setattr(
        mapview, "_asset_tags", lambda: '<script src="https://example.invalid/x.js">'
    )
    with pytest.raises(ValueError):
        map_html([])


@pytest.mark.parametrize(
    "report_id, action, values",
    [
        ("R999", Action.APPROVE, {}),
        ("R001", Action.EDIT, {"barangay_code": "NOPE"}),
        ("R001", Action.EDIT, {"duplicate_of": "R001"}),
        ("R001", Action.EDIT, {"duplicate_of": "R555"}),
        ("R001", Action.REJECT, {"reason": "x" * 501}),
        ("R001", Action.APPROVE, {"urgency": Urgency.LOW}),
    ],
)
def test_a_bad_decision_is_an_error_message(db, report_id, action, values):
    add(db, 1)
    outcome = actions.decide_report(report_id, action, **values)
    assert outcome.level == "error"
    assert outcome.detail
    assert Store(db).get("R001").decision is None


def test_approving_a_report_without_urgency_is_refused(db):
    add(db, 1, urgency=None)
    outcome = actions.decide_report("R001", Action.APPROVE)
    assert outcome.detail == "a report without a priority cannot be approved"
    assert Store(db).get("R001").decision is None


def test_an_unexpected_decision_error_shows_its_type_only(db, monkeypatch):
    add(db, 1)

    def fail(*args, **kwargs):
        raise RuntimeError(SECRET)

    monkeypatch.setattr(ReviewService, "decide", fail)
    outcome = actions.decide_report("R001", Action.APPROVE)
    assert (outcome.level, outcome.detail) == ("error", "RuntimeError")


def test_no_model_is_built_on_load_or_for_decisions(db, fake):
    add(db, 1)
    add(db, 2, hour=9)
    add(db, 3, hour=10)
    claim(db, 4, hour=11)
    at = open_app()
    click(at, "approve_R001")
    at.selectbox(key="urgency_R002").set_value(Urgency.LOW)
    click(at, "save_R002")
    at.text_input(key="reason_R003").input("Fictional")
    click(at, "rejectbtn_R003")
    assert [r.decision is not None for r in Store(db).records()] == [
        True,
        True,
        True,
        False,
    ]
    assert fake.built == 0 and fake.calls == 0


def test_an_unreadable_database_is_reported_without_details(db):
    db.write_bytes(f"{SECRET} this is not a database".encode() * 100)
    at = open_app()
    assert "The reports could not be loaded." in messages(at, "error")
    assert texts(at) == ["Details: DatabaseError"]


# Report and place text is only ever shown as plain text


def assert_map_is_clean(at):
    page = map_page(at)
    assert MARK not in page and "onerror" not in page and "alert(" not in page


def test_hostile_report_and_place_text_stay_plain(db, fake):
    fake.place = f"Lahug <b>{MARK}</b> **{MARK}** <script>{MARK}</script>"
    fake.same = True
    at = open_app()
    paste(at, HOSTILE)
    assert_only_plain(at)
    assert_map_is_clean(at)
    paste(at, HOSTILE + " again")
    assert_only_plain(at)

    at.text_input(key="reason_R002").input(HOSTILE)
    click(at, "rejectbtn_R002")
    assert Store(db).get("R002").decision.reason == HOSTILE
    assert_only_plain(at)
    click(at, "approve_R001")
    assert_only_plain(at)
    assert_map_is_clean(at)


@pytest.mark.parametrize("kind", ["unprocessed", "manual", "unplaced"])
def test_hostile_text_stays_plain_in_attention_and_unplaced_lists(db, kind):
    if kind == "unprocessed":
        claim(db, text=HOSTILE)
    elif kind == "manual":
        add(db, 1, urgency=None, text=HOSTILE)
    else:
        add(db, 1, place=f"{MARK} nowhere", text=HOSTILE)
    assert_only_plain(open_app())


def test_map_html_escapes_names(tmp_path):
    point = view.MapPoint(
        barangay=Barangay(code="X", name="<img src=x>", city="<b>City</b>"),
        latitude=10.3,
        longitude=123.9,
        count=1,
        highest=None,
        without_urgency=1,
    )
    page = map_html([point])
    assert "<img src=x>" not in page and "<b>City</b>" not in page
    assert "NO URGENCY: 1" in page


def test_map_html_with_no_points_and_several_points():
    assert "floodline-marker" not in map_html([])
    barangay = Barangay(code="X", name="Sample", city="Sample City")
    points = [
        view.MapPoint(barangay, 10.3, 123.9, 2, Urgency.LOW, 0),
        view.MapPoint(barangay, 10.4, 124.0, 3, Urgency.CRITICAL, 0),
    ]
    page = map_html(points)
    assert "LOW: 2" in page and "CRITICAL: 3" in page
    assert "fitBounds" in page or "fit_bounds" in page


def test_the_streamlit_config_is_local_and_hides_error_messages():
    with open(ROOT / ".streamlit" / "config.toml", "rb") as file:
        config = tomllib.load(file)
    assert config["server"]["address"] == "localhost"
    assert config["browser"]["gatherUsageStats"] is False
    assert config["client"]["showErrorDetails"] == "type"


# Queue order, effective values and map aggregation


def test_queue_order(db):
    add(db, 1, urgency=Urgency.LOW, hour=1)
    add(db, 2, urgency=Urgency.MEDIUM, hour=2)
    add(db, 3, urgency=Urgency.HIGH, hour=3)
    add(db, 4, urgency=Urgency.CRITICAL, hour=5)
    add(db, 5, urgency=Urgency.CRITICAL, hour=4)
    add(db, 6, urgency=None, hour=7)
    claim(db, 7, hour=6)
    add(db, 8, urgency=Urgency.CRITICAL, hour=4)
    add(db, 9, urgency=Urgency.CRITICAL, hour=0)
    assert actions.decide_report("R009", Action.APPROVE).saved
    expected = ["R007", "R006", "R005", "R008", "R004", "R003", "R002", "R001"]
    assert [r.report.id for r in view.queue(Store(db).records())] == expected
    at = open_app()
    assert [c.split(" | ")[0] for c in cards(tab(at, "Queue"))] == expected


def made(action, at="2026-01-02T00:00:00+08:00", **values):
    if action == Action.REJECT:
        values.setdefault("reason", "Fictional")
    return Decision(action=action, decided_at=at, **values)


def test_effective_values(db):
    add(db, 1)
    add(db, 2, hour=9, duplicate_of="R001")
    record = Store(db).get("R002")
    assert view.effective(record) == view.Effective(
        Urgency.HIGH, False, code_of("Lahug"), False, "R001", False
    )
    edited = record.model_copy(
        update={
            "decision": made(
                Action.EDIT,
                urgency=Urgency.LOW,
                barangay_code=code_of("Apas"),
                clear_duplicate=True,
            )
        }
    )
    assert view.effective(edited) == view.Effective(
        Urgency.LOW, True, code_of("Apas"), True, None, True
    )
    approved = record.model_copy(update={"decision": made(Action.APPROVE)})
    assert view.effective(approved) == view.effective(record)


def test_an_unconfirmed_place_has_no_barangay_and_an_incomplete_check_shows(db):
    add(db, 1, place="nowhere known")
    record = Store(db).get("R001")
    assert view.effective(record).barangay_code is None
    ambiguous = record.model_copy(
        update={
            "location_result": LocationResult(
                status=LocationStatus.AMBIGUOUS,
                candidates=list(locate("Lahug").candidates),
            ),
            "duplicate_result": DuplicateResult(None, False, "location not confirmed"),
        }
    )
    assert view.effective(ambiguous).barangay_code is None
    assert view.card_label(ambiguous) == (
        "R001 | HIGH | DUPLICATE CHECK INCOMPLETE | PLACE NOT CONFIRMED"
    )


def test_decided_reports_are_latest_decision_first(db):
    for number in (1, 2, 3):
        add(db, number)
    store = Store(db)
    store.record_decision("R002", made(Action.APPROVE, "2026-01-02T01:00:00+08:00"))
    store.record_decision("R001", made(Action.APPROVE, "2026-01-02T03:00:00+08:00"))
    assert [r.report.id for r in view.decided(store.records())] == ["R001", "R002"]


def test_map_data_aggregates_and_leaves_rejected_off(db):
    add(db, 1, urgency=Urgency.LOW)
    add(db, 2, urgency=Urgency.HIGH)
    add(db, 3, urgency=Urgency.CRITICAL)  # rejected
    add(db, 4, urgency=Urgency.MEDIUM, place="Apas")
    add(db, 5, place="nowhere known")
    add(db, 6, urgency=None)
    add(db, 7, place="nowhere known")  # rejected
    store = Store(db)
    for report_id in ("R003", "R007"):
        store.record_decision(report_id, made(Action.REJECT))
    barangays = {b.code: b for _, b in load_barangays()}
    points, unplaced = view.map_data(store.records(), barangays, load_centres())
    assert [(p.barangay.name, p.count, p.highest) for p in points] == [
        ("Apas", 1, Urgency.MEDIUM),
        ("Lahug", 2, Urgency.HIGH),
    ]
    assert [r.report.id for r in unplaced] == ["R005", "R006"]


def test_map_data_counts_reports_without_urgency_and_missing_centres(db):
    claim(db)
    add(db, 2)
    store = Store(db)
    store.record_decision(
        "R001", made(Action.EDIT, urgency=Urgency.LOW, barangay_code=code_of("Lahug"))
    )
    barangays = {b.code: b for _, b in load_barangays()}
    records = store.records()
    points, unplaced = view.map_data(records, barangays, {})
    assert points == [] and len(unplaced) == 2
    none_set = view.MapPoint(barangays[code_of("Lahug")], 10, 123, 2, None, 2)
    assert view.point_summary(none_set) == (
        "Lahug, Cebu City: 2 report(s). Highest urgency: none set. Without urgency: 2."
    )


# Ids and paths


def test_next_report_id(db):
    assert actions.next_report_id([]) == "R001"
    add(db, 2)
    add(db, 7)
    assert actions.next_report_id(Store(db).records()) == "R008"
    add(db, 999)
    assert actions.next_report_id(Store(db).records()) == "R001"


def test_every_id_in_use_is_an_error(db):
    add(db, 1)
    record = Store(db).get("R001")
    records = [
        record.model_copy(
            update={"report": record.report.model_copy(update={"id": f"R{n:03d}"})}
        )
        for n in range(1, 1000)
    ]
    with pytest.raises(ValueError):
        actions.next_report_id(records)


def test_an_id_taken_by_another_session_is_skipped(db, fake, monkeypatch):
    add(db, 1)
    real = actions.load_records
    stale = [[]]
    monkeypatch.setattr(
        actions, "load_records", lambda: stale.pop() if stale else real()
    )
    outcome = actions.submit_report("Fictional: rescue at Lahug.")
    assert outcome.saved
    assert [r.report.id for r in Store(db).records()] == ["R001", "R002"]
    assert Store(db).get("R001").report.text == "Fictional flood, report 1."


def test_a_report_that_cannot_be_stored_is_not_called_saved(tmp_path, fake, monkeypatch):
    monkeypatch.setenv("FLOODLINE_DB", str(tmp_path / "missing" / "x.db"))
    outcome = actions.submit_report("Fictional: rescue at Lahug.")
    assert (outcome.level, outcome.saved) == ("error", False)
    assert outcome.message == "The report was not saved."
    assert outcome.detail == "OperationalError"


def test_the_database_path(monkeypatch, tmp_path):
    assert actions.db_path() == str(tmp_path / "ui.db")
    monkeypatch.delenv("FLOODLINE_DB")
    assert actions.db_path() == str(DEFAULT_DB_PATH)


def test_the_times_the_dashboard_writes_are_philippine_time(db):
    add(db, 1)
    before = datetime.now(timezone.utc)
    actions.decide_report("R001", Action.APPROVE)
    decided = Store(db).get("R001").decision.decided_at
    assert decided.utcoffset() == timedelta(hours=8)
    assert before <= decided <= datetime.now(timezone.utc)
