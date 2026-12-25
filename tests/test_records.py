"""Effective values, queue order and report ids, worked out from stored records.

Every database is in a temporary folder. All report content here is fictional.
"""

import pytest

from floodline.ai import DuplicateResult, IntakeResult, IntakeStatus
from floodline.api import records
from floodline.matching import (
    LocationResult,
    LocationStatus,
    load_barangays,
    locate,
)
from floodline.priority import Priority
from floodline.schemas import Action, Decision, Report, Urgency
from floodline.storage import Store


@pytest.fixture
def db(tmp_path):
    return tmp_path / "records.db"


def add(db, number, *, hour=8, urgency=Urgency.HIGH, place="Lahug", duplicate_of=None):
    """Store a processed report directly. urgency None means manual review."""
    report = Report(
        id=f"R{number:03d}",
        received_at=f"2026-01-01T{hour:02d}:00:00+08:00",
        text=f"Fictional flood, report {number}.",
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
            text=f"Fictional unprocessed report {number}.",
        )
    )


def made(action, at="2026-01-02T00:00:00+08:00", **values):
    if action == Action.REJECT:
        values.setdefault("reason", "Fictional")
    return Decision(action=action, decided_at=at, **values)


def code_of(name):
    (code,) = {
        b.code for _, b in load_barangays() if b.name == name and b.city == "Cebu City"
    }
    return code


def test_rejected_ids(db):
    for number in (1, 2, 3):
        add(db, number)
    store = Store(db)
    store.record_decision("R001", made(Action.REJECT))
    store.record_decision("R002", made(Action.APPROVE))
    assert records.rejected_ids(store.records()) == frozenset({"R001"})
    assert records.rejected_ids([]) == frozenset()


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
    Store(db).record_decision("R009", made(Action.APPROVE))
    expected = ["R007", "R006", "R005", "R008", "R004", "R003", "R002", "R001"]
    assert [r.report.id for r in records.queue(Store(db).records())] == expected


def test_a_decided_report_leaves_the_queue(db):
    add(db, 1)
    Store(db).record_decision("R001", made(Action.EDIT, urgency=Urgency.LOW))
    assert records.queue(Store(db).records()) == []


def test_effective_values(db):
    add(db, 1)
    add(db, 2, hour=9, duplicate_of="R001")
    record = Store(db).get("R002")
    assert records.effective(record) == records.Effective(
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
    assert records.effective(edited) == records.Effective(
        Urgency.LOW, True, code_of("Apas"), True, None, True
    )
    relinked = record.model_copy(
        update={"decision": made(Action.EDIT, duplicate_of="R000")}
    )
    assert records.effective(relinked).duplicate_of == "R000"
    assert records.effective(relinked).duplicate_edited is True
    approved = record.model_copy(update={"decision": made(Action.APPROVE)})
    assert records.effective(approved) == records.effective(record)
    # The originals are untouched by an edit
    assert records.original_urgency(edited) == Urgency.HIGH
    assert records.original_barangay_code(edited) == code_of("Lahug")
    assert records.original_duplicate_of(edited) == "R001"


def test_an_unconfirmed_place_has_no_barangay(db):
    add(db, 1, place="nowhere known")
    record = Store(db).get("R001")
    assert records.effective(record).barangay_code is None
    ambiguous = record.model_copy(
        update={
            "location_result": LocationResult(
                status=LocationStatus.AMBIGUOUS,
                candidates=list(locate("Lahug").candidates),
            )
        }
    )
    assert records.effective(ambiguous).barangay_code is None


def test_unprocessed_and_manual_review_have_no_values(db):
    claim(db, 1)
    add(db, 2, urgency=None)
    unprocessed, manual = Store(db).get("R001"), Store(db).get("R002")
    assert records.is_unprocessed(unprocessed)
    assert not records.is_manual_review(unprocessed)
    assert records.is_manual_review(manual) and not records.is_unprocessed(manual)
    for record in (unprocessed, manual):
        assert records.effective(record) == records.Effective(
            None, False, None, False, None, False
        )


def test_decided_reports_are_latest_decision_first(db):
    for number in (1, 2, 3):
        add(db, number)
    store = Store(db)
    store.record_decision("R002", made(Action.APPROVE, "2026-01-02T01:00:00+08:00"))
    store.record_decision("R001", made(Action.APPROVE, "2026-01-02T03:00:00+08:00"))
    assert [r.report.id for r in records.decided(store.records())] == ["R001", "R002"]


def test_next_report_id(db):
    assert records.next_report_id([]) == "R001"
    add(db, 2)
    add(db, 7)
    assert records.next_report_id(Store(db).records()) == "R008"
    add(db, 999)
    assert records.next_report_id(Store(db).records()) == "R001"


def test_every_id_in_use_is_an_error(db):
    add(db, 1)
    record = Store(db).get("R001")
    everything = [
        record.model_copy(
            update={"report": record.report.model_copy(update={"id": f"R{n:03d}"})}
        )
        for n in range(1, 1000)
    ]
    with pytest.raises(ValueError):
        records.next_report_id(everything)
