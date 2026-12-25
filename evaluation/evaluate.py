"""Score the keyword baseline and the model approach on labelled reports.

    python evaluation/evaluate.py DATASET [DATASET ...]
        [--approach baseline|model|graph|both] [--save-replies PATH | --replay PATH]

graph is the model approach run through the LangGraph pipeline. both means
baseline and model.

Saved replies are JSON Lines, one object per report:
{"report_id": "R001", "model": "<name>", "messages_sha256": "<hex>",
 "replies": ["<raw model reply>", ...], "error": "<class name, if it failed>"}
Replaying them needs no network and no API key.

Report text is never printed, and the datasets are only read.
"""

import argparse
import hashlib
import json
import re
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass

from openai import APIError

from floodline.ai import (
    ChatModel,
    IntakeResult,
    IntakeStatus,
    Message,
    MissingAPIKeyError,
    deepseek_model,
    run_intake,
)
from floodline.ai.client import MODEL
from floodline.graph import build_graph
from floodline.priority import Priority, baseline_priority, prioritize
from floodline.schemas.report import (
    ExtractedFields,
    LabeledReport,
    Urgency,
    load_labeled_reports,
)

FIELD_NAMES = ("people", "vulnerable", "hazard", "need", "place_text")
URGENT = (Urgency.CRITICAL, Urgency.HIGH)
_RANK = {Urgency.LOW: 0, Urgency.MEDIUM: 1, Urgency.HIGH: 2, Urgency.CRITICAL: 3}


class ReplayError(RuntimeError):
    """The saved replies cannot reproduce this run."""


@dataclass(frozen=True)
class Outcome:
    """What one approach did with one report.

    A report sent to manual review has a manual_reason and no predicted level or
    fields. The baseline never has fields.
    """

    report_id: str
    expected: Urgency
    predicted: Urgency | None
    manual_reason: str | None = None
    expected_fields: ExtractedFields | None = None
    fields: ExtractedFields | None = None
    attempts: int = 0


@dataclass(frozen=True)
class UrgencyScore:
    total: int
    correct: int
    urgent_total: int
    urgent_too_low: list[str]
    urgent_manual_review: list[str]
    other_too_low: list[str]
    too_high: list[str]
    manual_review: list[tuple[str, str]]  # report id and reason


@dataclass(frozen=True)
class FieldScore:
    total: int
    correct: int
    mismatches: list[str]
    exact: int | None = None  # only for place_text, which is scored leniently


@dataclass(frozen=True)
class SavedRecord:
    """The saved model calls for one report."""

    report_id: str
    model: str
    messages_sha256: str
    replies: list[str]
    error: str | None = None  # class name of the request failure, if any


# Scoring: pure functions, no files or network


def score_urgency(outcomes: Sequence[Outcome]) -> UrgencyScore:
    """Compare predicted and expected levels.

    Manual review counts as not correct, but as neither too low nor too high.
    """
    correct = 0
    urgent_too_low: list[str] = []
    urgent_manual_review: list[str] = []
    other_too_low: list[str] = []
    too_high: list[str] = []
    manual_review: list[tuple[str, str]] = []
    for outcome in outcomes:
        if outcome.predicted is None:
            manual_review.append((outcome.report_id, outcome.manual_reason or ""))
            if outcome.expected in URGENT:
                urgent_manual_review.append(outcome.report_id)
        elif outcome.predicted == outcome.expected:
            correct += 1
        elif _RANK[outcome.predicted] > _RANK[outcome.expected]:
            too_high.append(outcome.report_id)
        elif outcome.expected in URGENT:
            urgent_too_low.append(outcome.report_id)
        else:
            other_too_low.append(outcome.report_id)
    return UrgencyScore(
        total=len(outcomes),
        correct=correct,
        urgent_total=sum(outcome.expected in URGENT for outcome in outcomes),
        urgent_too_low=urgent_too_low,
        urgent_manual_review=urgent_manual_review,
        other_too_low=other_too_low,
        too_high=too_high,
        manual_review=manual_review,
    )


def _contains_words(longer: str, shorter: str) -> bool:
    return re.search(rf"(?<!\w){re.escape(shorter)}(?!\w)", longer) is not None


def field_matches(name: str, expected: ExtractedFields, actual: ExtractedFields) -> bool:
    """Compare one field.

    vulnerable is a set. place_text matches if one side contains the other as
    whole words, ignoring case.
    """
    want = getattr(expected, name)
    got = getattr(actual, name)
    if name == "vulnerable":
        return set(want) == set(got)
    if name == "place_text":
        if want is None or got is None:
            return want is None and got is None
        want, got = want.casefold(), got.casefold()
        return _contains_words(want, got) or _contains_words(got, want)
    return want == got


def _same_place(expected: ExtractedFields, actual: ExtractedFields) -> bool:
    """Whether place_text is equal, ignoring case."""
    want, got = expected.place_text, actual.place_text
    if want is None or got is None:
        return want is None and got is None
    return want.casefold() == got.casefold()


def score_fields(outcomes: Sequence[Outcome]) -> dict[str, FieldScore]:
    """Score each extracted field. A report without fields counts as a mismatch."""
    scores = {}
    for name in FIELD_NAMES:
        mismatches = [
            outcome.report_id
            for outcome in outcomes
            if outcome.fields is None
            or not field_matches(name, outcome.expected_fields, outcome.fields)
        ]
        exact = None
        if name == "place_text":
            exact = sum(
                outcome.fields is not None
                and _same_place(outcome.expected_fields, outcome.fields)
                for outcome in outcomes
            )
        total = len(outcomes)
        scores[name] = FieldScore(total, total - len(mismatches), mismatches, exact)
    return scores


def _ratio(count: int, total: int) -> str:
    percent = f" ({100 * count / total:.1f}%)" if total else ""
    return f"{count}/{total}{percent}"


def _listed(ids: Sequence[str]) -> str:
    return f"  {', '.join(ids)}" if ids else ""


def format_report(
    approach: str,
    urgency: UrgencyScore,
    fields: dict[str, FieldScore] | None,
    seconds_per_report: float | None,
) -> str:
    """Build the plain-text table for one approach."""
    too_low = urgency.urgent_too_low
    manual_ids = [report_id for report_id, _ in urgency.manual_review]
    headline = f"{len(too_low)} of {urgency.urgent_total} urgent"
    headline += (
        f" ({len(urgency.urgent_manual_review)} more in manual review, not ranked)"
    )
    rows = [
        ("URGENT ranked too low", headline + _listed(too_low)),
        ("urgency exact", _ratio(urgency.correct, urgency.total)),
        (
            "other ranked too low",
            f"{len(urgency.other_too_low)}{_listed(urgency.other_too_low)}",
        ),
        ("ranked too high", f"{len(urgency.too_high)}{_listed(urgency.too_high)}"),
        ("manual review", f"{len(manual_ids)}{_listed(manual_ids)}"),
        (
            "seconds per report",
            "n/a" if seconds_per_report is None else f"{seconds_per_report:.4f}",
        ),
    ]
    if fields is not None:
        for name, score in fields.items():
            value = _ratio(score.correct, score.total)
            if score.exact is not None:
                value += f", exact {_ratio(score.exact, score.total)}"
            rows.append((f"field {name}", value + _listed(score.mismatches)))

    lines = [f"== {approach} =="]
    lines += [f"{label:<22} {value}" for label, value in rows]
    if urgency.manual_review:
        lines.append("manual review reasons:")
        lines += [f"  {report_id}: {why}" for report_id, why in urgency.manual_review]
    return "\n".join(lines)


# Saved replies


def hash_messages(messages: list[Message]) -> str:
    """Fingerprint the messages of one call without keeping their text."""
    data = json.dumps(messages, sort_keys=True)
    return hashlib.sha256(data.encode("ascii")).hexdigest()


def _parse_record(line: str) -> SavedRecord | None:
    try:
        record = SavedRecord(**json.loads(line))
    except (ValueError, TypeError):
        return None
    valid = (
        all(
            isinstance(value, str)
            for value in (record.report_id, record.model, record.messages_sha256)
        )
        and isinstance(record.replies, list)
        and all(isinstance(reply, str) for reply in record.replies)
        and (
            record.error is None
            or (isinstance(record.error, str) and record.error.isidentifier())
        )
    )
    return record if valid else None


def load_replies(path: str) -> dict[str, SavedRecord]:
    """Read saved replies, keyed by report id."""
    saved: dict[str, SavedRecord] = {}
    with open(path, "rb") as file:
        for number, raw in enumerate(file, start=1):
            at = f"{path}, line {number}"
            try:
                line = raw.decode("utf-8-sig" if number == 1 else "utf-8")
            except UnicodeDecodeError:
                raise ReplayError(f"{at}: not valid UTF-8") from None
            if not line.strip():
                continue
            record = _parse_record(line)
            if record is None:
                raise ReplayError(f"{at}: not a saved reply record")
            if record.report_id in saved:
                raise ReplayError(f"{at}: repeated id {record.report_id}")
            saved[record.report_id] = record
    return saved


def _request_failure(name: str) -> APIError:
    """An APIError with the saved class name, which run_intake puts in its reason."""

    def init(self: APIError) -> None:
        Exception.__init__(self, name)

    return type(name, (APIError,), {"__init__": init})()


class ReplayModel:
    """A ChatModel that repeats the saved calls for one report."""

    def __init__(self, record: SavedRecord) -> None:
        self._record = record
        self._replies = list(record.replies)
        self._error = record.error

    def __call__(self, messages: list[Message]) -> str:
        report_id = self._record.report_id
        if hash_messages(messages) != self._record.messages_sha256:
            raise ReplayError(
                f"the messages for {report_id} differ from the saved run "
                "(changed prompt or report)"
            )
        if self._replies:
            return self._replies.pop(0)
        if self._error:
            name, self._error = self._error, None
            raise _request_failure(name)
        raise ReplayError(f"saved replies ran out for {report_id}")

    def check_used(self) -> None:
        """Raise ReplayError if anything saved was not replayed."""
        if self._replies or self._error:
            raise ReplayError(f"unused saved replies for {self._record.report_id}")


def recording_model(model: ChatModel, record: dict) -> ChatModel:
    """A ChatModel that also notes each call of model in record.

    record needs a "replies" list. A failed request adds its class name only.
    """

    def complete(messages: list[Message]) -> str:
        # A retry sends the same messages, so one hash covers every call
        record.setdefault("messages_sha256", hash_messages(messages))
        try:
            reply = model(messages)
        except APIError as error:
            record["error"] = type(error).__name__
            raise
        record["replies"].append(reply)
        return reply

    return complete


# Running the approaches


def run_baseline(reports: Sequence[LabeledReport]) -> list[Outcome]:
    return [
        Outcome(
            report_id=item.report.id,
            expected=item.expected.urgency,
            predicted=baseline_priority(item.report.text).level,
        )
        for item in reports
    ]


def _outcome(
    item: LabeledReport, result: IntakeResult, priority: Priority | None
) -> Outcome:
    return Outcome(
        report_id=item.report.id,
        expected=item.expected.urgency,
        predicted=priority.level if priority else None,
        manual_reason=result.reason,
        expected_fields=item.expected.fields,
        fields=result.fields,
        attempts=result.attempts,
    )


def run_model(item: LabeledReport, model: ChatModel) -> Outcome:
    result = run_intake(item.report, model)
    extracted = result.status == IntakeStatus.EXTRACTED
    return _outcome(item, result, prioritize(result.fields) if extracted else None)


def run_graph(item: LabeledReport, model: ChatModel) -> Outcome:
    state = build_graph(model).invoke({"report": item.report})
    return _outcome(item, state["intake_result"], state["priority_result"])


# Runs one report with the given model
Runner = Callable[[LabeledReport, ChatModel], Outcome]


def run_live(
    reports: Sequence[LabeledReport],
    save_path: str | None = None,
    run: Runner = run_model,
) -> list[Outcome]:
    """Run a model approach against DeepSeek, saving replies if asked."""
    model = deepseek_model()  # first, so a missing key leaves no empty file
    # "x" never overwrites, so a dataset or an earlier run cannot be lost
    save = open(save_path, "x", encoding="utf-8") if save_path else None
    outcomes = []
    try:
        for item in reports:
            record = {"report_id": item.report.id, "model": MODEL, "replies": []}
            outcomes.append(run(item, recording_model(model, record)))
            if save:
                save.write(json.dumps(record) + "\n")
                save.flush()
    finally:
        if save:
            save.close()
    return outcomes


def run_replay(
    reports: Sequence[LabeledReport], path: str, run: Runner = run_model
) -> list[Outcome]:
    """Run a model approach on saved replies."""
    saved = load_replies(path)
    missing = [item.report.id for item in reports if item.report.id not in saved]
    if missing:
        raise ReplayError(f"{path} has no saved replies for {', '.join(missing)}")
    outcomes = []
    for item in reports:
        record = saved[item.report.id]
        if record.model != MODEL:
            raise ReplayError(
                f"saved replies for {record.report_id} are from a different model "
                f"than {MODEL}"
            )
        model = ReplayModel(record)
        outcomes.append(run(item, model))
        model.check_used()
    return outcomes


def _parse_args(argv: Sequence[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Score flood report priorities.")
    parser.add_argument("datasets", nargs="+", help="labelled JSON Lines files")
    parser.add_argument(
        "--approach", choices=("baseline", "model", "graph", "both"), default="both"
    )
    replies = parser.add_mutually_exclusive_group()
    replies.add_argument(
        "--save-replies", metavar="PATH", help="save raw model replies to a new file"
    )
    replies.add_argument(
        "--replay", metavar="PATH", help="use saved replies instead of calling the model"
    )
    args = parser.parse_args(argv)
    if args.approach == "baseline" and (args.save_replies or args.replay):
        parser.error("--save-replies and --replay need the model approach")
    return args


def main(argv: Sequence[str] | None = None) -> None:
    args = _parse_args(argv)
    try:
        reports = load_labeled_reports(*args.datasets)
        count = len(reports)
        print(f"{count} reports")

        if args.approach in ("baseline", "both"):
            start = time.perf_counter()
            outcomes = run_baseline(reports)
            seconds = (time.perf_counter() - start) / count if count else None
            print()
            print(format_report("baseline", score_urgency(outcomes), None, seconds))

        if args.approach != "baseline":
            approach = "graph" if args.approach == "graph" else "model"
            run = run_graph if approach == "graph" else run_model
            start = time.perf_counter()
            if args.replay:
                outcomes = run_replay(reports, args.replay, run)
                seconds = None
            else:
                outcomes = run_live(reports, args.save_replies, run)
                seconds = (time.perf_counter() - start) / count if count else None
            urgency = score_urgency(outcomes)
            print()
            print(format_report(approach, urgency, score_fields(outcomes), seconds))
    except (MissingAPIKeyError, ReplayError, OSError, ValueError) as error:
        sys.exit(f"error: {error}")


if __name__ == "__main__":
    main()
