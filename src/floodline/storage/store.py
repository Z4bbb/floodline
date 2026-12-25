"""SQLite storage for reports, their results and the coordinator's decisions.

A report, its results and its decision are each written once. Nothing is updated or
deleted.
"""

import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from os import PathLike

from pydantic import BaseModel, ConfigDict, TypeAdapter

from floodline.ai import DuplicateResult, IntakeResult
from floodline.matching import (
    HistoryEntry,
    LocationResult,
    LocationStatus,
    load_barangays,
)
from floodline.priority import Priority
from floodline.schemas import Action, Decision, Report

_SCHEMA = (
    """CREATE TABLE IF NOT EXISTS reports (
        id TEXT NOT NULL PRIMARY KEY,
        report TEXT NOT NULL
    )""",
    """CREATE TABLE IF NOT EXISTS results (
        report_id TEXT NOT NULL PRIMARY KEY REFERENCES reports (id),
        intake TEXT,
        location TEXT,
        duplicate TEXT,
        priority TEXT
    )""",
    """CREATE TABLE IF NOT EXISTS decisions (
        report_id TEXT NOT NULL PRIMARY KEY REFERENCES reports (id),
        decision TEXT NOT NULL
    )""",
)

_SELECT = """
    SELECT reports.report, results.intake, results.location, results.duplicate,
        results.priority, decisions.decision
    FROM reports
    LEFT JOIN results ON results.report_id = reports.id
    LEFT JOIN decisions ON decisions.report_id = reports.id
"""

_EXISTS = "SELECT 1 FROM reports WHERE id = ?"

# In the order of the results columns
_RESULTS = (
    TypeAdapter(IntakeResult),
    TypeAdapter(LocationResult),
    TypeAdapter(DuplicateResult),
    TypeAdapter(Priority),
)


class ReportExistsError(ValueError):
    """A report with this id is already stored."""


class UnknownReportError(ValueError):
    """No report with this id is stored."""


class ResultsExistError(ValueError):
    """The report already has results."""


class AlreadyDecidedError(ValueError):
    """The report already has a decision."""


class Record(BaseModel):
    """One stored report. The results are as first produced, never edited.

    The results are all None for a report that was claimed and has none saved.
    """

    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)

    report: Report
    intake_result: IntakeResult | None
    location_result: LocationResult | None
    duplicate_result: DuplicateResult | None
    priority: Priority | None
    decision: Decision | None


def _record(row: tuple[str | None, ...]) -> Record:
    report, *results, decision = row
    intake, location, duplicate, priority = (
        None if text is None else adapter.validate_json(text)
        for adapter, text in zip(_RESULTS, results, strict=True)
    )
    return Record(
        report=Report.model_validate_json(report),
        intake_result=intake,
        location_result=location,
        duplicate_result=duplicate,
        priority=priority,
        decision=None if decision is None else Decision.model_validate_json(decision),
    )


def _dump_results(*results: object) -> list[str | None]:
    return [
        None if result is None else adapter.dump_json(result).decode()
        for adapter, result in zip(_RESULTS, results, strict=True)
    ]


def _insert_report(connection: sqlite3.Connection, report: Report) -> None:
    try:
        connection.execute(
            "INSERT INTO reports (id, report) VALUES (?, ?)",
            (report.id, report.model_dump_json()),
        )
    except sqlite3.IntegrityError:
        raise ReportExistsError(f"report {report.id} already exists") from None


def _insert_results(
    connection: sqlite3.Connection, report_id: str, texts: list[str | None]
) -> None:
    try:
        connection.execute(
            "INSERT INTO results (report_id, intake, location, duplicate, priority)"
            " VALUES (?, ?, ?, ?, ?)",
            (report_id, *texts),
        )
    except sqlite3.IntegrityError:
        raise ResultsExistError(f"report {report_id} already has results") from None


def _is_rejected(record: Record | None) -> bool:
    return (
        record is not None
        and record.decision is not None
        and record.decision.action == Action.REJECT
    )


def _link(record: Record) -> str | None:
    """The report this one duplicates, with the coordinator's correction."""
    decision = record.decision
    if decision is not None:
        if decision.clear_duplicate:
            return None
        if decision.duplicate_of is not None:
            return decision.duplicate_of
    duplicate = record.duplicate_result
    return None if duplicate is None else duplicate.duplicate_of


def _chain(record: Record, by_id: dict[str, Record]) -> list[str]:
    """The ids reached by following duplicate links from record, nearest first."""
    seen = {record.report.id}
    chain: list[str] = []
    link = _link(record)
    while link is not None and link not in seen:
        seen.add(link)
        chain.append(link)
        linked = by_id.get(link)
        link = None if linked is None else _link(linked)
    return chain


def _location(record: Record) -> LocationResult | None:
    """The coordinator's barangay if there is one, else the original location."""
    decision = record.decision
    if decision is not None and decision.barangay_code is not None:
        for _, barangay in load_barangays():
            # A code since removed from the list matches nothing
            if barangay.code == decision.barangay_code:
                return LocationResult(
                    status=LocationStatus.MATCHED, candidates=[barangay]
                )
    return record.location_result


class Store:
    """Reports and decisions in one SQLite file. Each call opens its own connection."""

    def __init__(self, path: str | PathLike[str]) -> None:
        self._path = path
        with self._connect() as connection:
            for statement in _SCHEMA:
                connection.execute(statement)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        """Commit on success, roll back on an error, and always close."""
        connection = sqlite3.connect(self._path)
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    def claim(self, report: Report) -> None:
        """Queue a report before it has results.

        Raises ReportExistsError if the id is already stored.
        """
        with self._connect() as connection:
            _insert_report(connection, report)

    def save_results(
        self,
        report_id: str,
        intake_result: IntakeResult | None,
        location_result: LocationResult | None,
        duplicate_result: DuplicateResult | None,
        priority: Priority | None,
    ) -> None:
        """Store the results of a claimed report, once.

        Raises UnknownReportError or ResultsExistError.
        """
        texts = _dump_results(
            intake_result, location_result, duplicate_result, priority
        )
        with self._connect() as connection:
            if connection.execute(_EXISTS, (report_id,)).fetchone() is None:
                raise UnknownReportError("no report with this id")
            _insert_results(connection, report_id, texts)

    def add(
        self,
        report: Report,
        intake_result: IntakeResult | None,
        location_result: LocationResult | None,
        duplicate_result: DuplicateResult | None,
        priority: Priority | None,
    ) -> None:
        """Claim a report and save its results, all or nothing.

        Raises ReportExistsError if the id is already stored.
        """
        texts = _dump_results(
            intake_result, location_result, duplicate_result, priority
        )
        with self._connect() as connection:
            _insert_report(connection, report)
            _insert_results(connection, report.id, texts)

    def get(self, report_id: str) -> Record | None:
        with self._connect() as connection:
            row = connection.execute(
                _SELECT + " WHERE reports.id = ?", (report_id,)
            ).fetchone()
        return None if row is None else _record(row)

    def records(self) -> list[Record]:
        """All reports, oldest received first."""
        with self._connect() as connection:
            rows = connection.execute(_SELECT).fetchall()
        # Sorted here because times with different offsets do not sort as text
        return sorted(
            (_record(row) for row in rows),
            key=lambda record: (record.report.received_at, record.report.id),
        )

    def pending(self) -> list[Record]:
        """Reports without a decision, oldest received first."""
        return [record for record in self.records() if record.decision is None]

    def check_decision(self, report_id: str, decision: Decision) -> None:
        """Raise if the decision cannot be recorded. Nothing is written.

        Raises UnknownReportError, AlreadyDecidedError, or ValueError for a
        decision that does not fit the report.
        """
        by_id = {record.report.id: record for record in self.records()}
        record = by_id.get(report_id)
        if record is None:
            raise UnknownReportError("no report with this id")
        if record.decision is not None:
            raise AlreadyDecidedError("the report already has a decision")

        # Manual review, or no results yet: no priority to approve or keep
        if record.priority is None:
            if decision.action == Action.APPROVE:
                raise ValueError("a report without a priority cannot be approved")
            if decision.action == Action.EDIT and decision.urgency is None:
                raise ValueError("an edit of a report without a priority needs urgency")

        code = decision.barangay_code
        if code is not None and all(b.code != code for _, b in load_barangays()):
            raise ValueError("barangay_code is not in the barangay list")

        if decision.duplicate_of is not None:
            original = by_id.get(decision.duplicate_of)
            if original is None:
                raise ValueError("duplicate_of is not a stored report")
            if decision.duplicate_of == report_id:
                raise ValueError("duplicate_of must not be the report's own id")
            if _is_rejected(original):
                raise ValueError("duplicate_of must not be a rejected report")
            if original.report.received_at > record.report.received_at:
                raise ValueError("duplicate_of must not be received after the report")
            if report_id in _chain(original, by_id):
                raise ValueError("duplicate_of already leads back to this report")

    def record_decision(self, report_id: str, decision: Decision) -> None:
        """Store the one decision for a report. Raises as check_decision does."""
        self.check_decision(report_id, decision)
        with self._connect() as connection:
            try:
                connection.execute(
                    "INSERT INTO decisions (report_id, decision) VALUES (?, ?)",
                    (report_id, decision.model_dump_json()),
                )
            except sqlite3.IntegrityError:
                raise AlreadyDecidedError(
                    f"report {report_id} already has a decision"
                ) from None

    def history(self) -> list[HistoryEntry]:
        """Earlier reports for duplicate checks, with the coordinator's corrections.

        Leaves out rejected reports and reports with no location from either the
        results or the decision. duplicate_of is the end of the chain of links,
        passing over rejected reports.
        """
        records = self.records()
        by_id = {record.report.id: record for record in records}
        entries = []
        for record in records:
            location = _location(record)
            if location is None or _is_rejected(record):
                continue
            kept = [
                link
                for link in _chain(record, by_id)
                if not _is_rejected(by_id.get(link))
            ]
            entries.append(
                HistoryEntry(
                    report=record.report,
                    location=location,
                    duplicate_of=kept[-1] if kept else None,
                )
            )
        return entries
