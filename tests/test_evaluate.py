"""Evaluation script (M3), with fake model replies only.

No test reads .env or uses the network. All report content here is fictional.
"""

import json
import os
import socket
import subprocess
import sys
from pathlib import Path

import httpx2
import openai
import pytest

from evaluation import evaluate
from evaluation.evaluate import (
    FIELD_NAMES,
    Outcome,
    ReplayError,
    ReplayModel,
    SavedRecord,
    field_matches,
    format_report,
    hash_messages,
    load_replies,
    recording_model,
    score_fields,
    score_urgency,
)
from floodline.ai import client, deepseek_model
from floodline.ai.client import MODEL
from floodline.ai.extract import build_messages
from floodline.schemas.report import ExtractedFields, Urgency, load_labeled_reports

ROOT = Path(__file__).resolve().parents[1]
DEV_FILES = [ROOT / "data" / "reports" / name for name in ("dev_01.jsonl", "dev_02.jsonl")]
REPORT_MARKER = "REPORTMARKER"
REPLY_MARKER = "REPLYMARKER"

FIELDS = {
    "place_text": "Sample Street",
    "people": 2,
    "vulnerable": ["child"],
    "hazard": "flood",
    "need": "rescue",
}


def reply(**changes):
    return json.dumps({**FIELDS, **changes})


def extracted(**changes):
    return ExtractedFields.model_validate({**FIELDS, **changes})


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    """Keep every test away from .env, a real key, a real client and the network."""

    def forbidden(*args, **kwargs):
        raise AssertionError("a test tried to reach the real model or the network")

    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    monkeypatch.setattr(client, "load_dotenv", lambda *a, **k: None)
    monkeypatch.setattr(client, "OpenAI", forbidden)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(evaluate, "deepseek_model", forbidden)


@pytest.fixture(autouse=True)
def temporary_datasets_count_as_inside(monkeypatch, tmp_path):
    """Else they would force --summary. That rule is tested in test_evaluate_full."""
    monkeypatch.setattr(evaluate, "ROOT", Path(tmp_path.anchor))


class FakeDeepSeek:
    """Stands in for deepseek_model. Returns or raises the queued outcomes."""

    def __init__(self, *outcomes):
        self.outcomes = list(outcomes)
        self.calls = 0

    def __call__(self):
        return self.complete

    def complete(self, messages):
        self.calls += 1
        assert self.outcomes, "the model was called more often than expected"
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        return outcome


@pytest.fixture
def use_model(monkeypatch):
    def use(*outcomes):
        fake = FakeDeepSeek(*outcomes)
        monkeypatch.setattr(evaluate, "deepseek_model", fake)
        return fake

    return use


@pytest.fixture
def dataset(make_item, write_jsonl):
    items = [
        make_item(f"R{n:03d}", text=f"Help, flood. {REPORT_MARKER}{n}")
        for n in (1, 2, 3)
    ]
    return write_jsonl("data.jsonl", *items)


# R001 right at once, R002 right on the retry, R003 goes to manual review
LIVE_REPLIES = (reply(), REPLY_MARKER, reply(need="supplies"), REPLY_MARKER, "")


def run(*args):
    evaluate.main([str(arg) for arg in args])


def run_fails(*args):
    """Run main, expect an error exit and return its message."""
    with pytest.raises(SystemExit) as caught:
        run(*args)
    message = str(caught.value)
    assert message.startswith("error: ")
    return message


def without_timing(text):
    return [
        line for line in text.splitlines() if not line.startswith("seconds per report")
    ]


def row(text, label):
    lines = [line for line in text.splitlines() if line.startswith(label)]
    assert len(lines) == 1, f"one row labelled {label!r} expected"
    return lines[0][len(label) :].strip()


# Urgency scoring


def outcome(report_id, expected, predicted, **more):
    return Outcome(
        report_id,
        Urgency(expected),
        None if predicted is None else Urgency(predicted),
        **more,
    )


LEVELS = ["low", "medium", "high", "critical"]


@pytest.mark.parametrize("predicted", LEVELS)
@pytest.mark.parametrize("expected", LEVELS)
def test_each_expected_and_predicted_pair(expected, predicted):
    score = score_urgency([outcome("R001", expected, predicted)])
    urgent = expected in ("high", "critical")
    difference = LEVELS.index(predicted) - LEVELS.index(expected)
    assert score.total == 1
    assert score.urgent_total == int(urgent)
    assert score.correct == int(difference == 0)
    assert score.urgent_too_low == (["R001"] if difference < 0 and urgent else [])
    assert score.other_too_low == (["R001"] if difference < 0 and not urgent else [])
    assert score.too_high == (["R001"] if difference > 0 else [])
    assert score.manual_review == []


def test_critical_predicted_high_is_urgent_too_low():
    score = score_urgency([outcome("R007", "critical", "high")])
    assert score.urgent_too_low == ["R007"]


def test_manual_review_is_not_counted_as_too_low():
    score = score_urgency(
        [
            outcome("R001", "critical", None, manual_reason="bad reply"),
            outcome("R002", "low", None),
        ]
    )
    assert score.total == 2
    assert score.correct == 0
    assert score.urgent_total == 1
    assert score.urgent_too_low == score.other_too_low == score.too_high == []
    assert score.manual_review == [("R001", "bad reply"), ("R002", "")]
    assert score.urgent_manual_review == ["R001"]


@pytest.mark.parametrize(
    ("expected", "urgent"),
    [("critical", True), ("high", True), ("medium", False), ("low", False)],
)
def test_urgent_manual_review_holds_only_urgent_reports(expected, urgent):
    score = score_urgency([outcome("R001", expected, None)])
    assert score.urgent_manual_review == (["R001"] if urgent else [])


def test_headline_counts_urgent_reports_in_manual_review():
    score = score_urgency(
        [
            outcome("R001", "critical", "high"),
            outcome("R002", "critical", None),
            outcome("R003", "high", None),
            outcome("R004", "low", None),
            outcome("R005", "high", "high"),
        ]
    )
    assert row(format_report("model", score, None, None), "URGENT ranked too low") == (
        "1 of 4 urgent (2 more in manual review, not ranked)  R001"
    )


def test_place_text_shows_lenient_and_exact_counts():
    def pair(report_id, want, got):
        return outcome(
            report_id,
            "critical",
            "critical",
            expected_fields=extracted(place_text=want),
            fields=None if got is False else extracted(place_text=got),
        )

    outcomes = [
        pair("R001", "Sample Street", "SAMPLE STREET"),
        pair("R002", "Sample Street", "on Sample Street"),
        pair("R003", None, None),
        pair("R004", "Sample Street", "Sample Streets"),
        pair("R005", None, False),  # no fields, so not even a missing place matches
    ]
    scores = score_fields(outcomes)
    place = scores["place_text"]
    assert (place.correct, place.exact, place.total) == (3, 2, 5)
    assert place.mismatches == ["R004", "R005"]
    assert [scores[name].exact for name in FIELD_NAMES if name != "place_text"] == [
        None
    ] * 4

    table = format_report("model", score_urgency(outcomes), scores, None)
    assert row(table, "field place_text") == "3/5 (60.0%), exact 2/5 (40.0%)  R004, R005"
    assert "exact" not in row(table, "field need")


def test_empty_input():
    score = score_urgency([])
    assert (score.total, score.correct, score.urgent_total) == (0, 0, 0)
    assert score.urgent_too_low == score.manual_review == []
    fields = score_fields([])
    assert list(fields) == list(FIELD_NAMES)
    for field in fields.values():
        assert (field.total, field.correct, field.mismatches) == (0, 0, [])
    table = format_report("model", score, fields, None)
    assert row(table, "urgency exact") == "0/0"
    assert row(table, "URGENT ranked too low") == (
        "0 of 0 urgent (0 more in manual review, not ranked)"
    )
    assert fields["place_text"].exact == 0
    assert row(table, "seconds per report") == "n/a"


def test_format_report_lists_ids_and_manual_reasons():
    score = score_urgency(
        [
            outcome("R001", "critical", "high"),
            outcome("R002", "high", "high"),
            outcome("R003", "low", None, manual_reason="bad reply"),
        ]
    )
    table = format_report("baseline", score, None, 0.5)
    assert table.startswith("== baseline ==")
    assert row(table, "URGENT ranked too low") == (
        "1 of 2 urgent (0 more in manual review, not ranked)  R001"
    )
    assert row(table, "urgency exact") == "1/3 (33.3%)"
    assert row(table, "manual review  ") == "1  R003"
    assert row(table, "seconds per report") == "0.5000"
    assert "  R003: bad reply" in table.splitlines()
    assert "field " not in table


# Field scoring


@pytest.mark.parametrize(
    ("want", "got", "matches"),
    [
        ("Sample Street", "Sample Street", True),
        ("Sample Street", "SAMPLE STREET", True),
        ("Sample Street", "on Sample Street near the gym", True),
        ("on Sample Street near the gym", "Sample Street", True),
        ("Sample Street", "Other Road", False),
        ("Sample Street", "Sample Road", False),
        # Containment counts only as whole words
        ("Sample Street", "Sample", True),
        ("Sample Street", "a", False),
        ("Sample Street", "Sam", False),
        ("Sample Street", "ample Street", False),
        ("Sample Street", "Sample Streets", False),
        ("Sitio 1", "Sitio 12", False),
        ("Sample (Upper)", "near Sample (Upper), by the gym", True),
        ("St. Sample", "Stx Sample", False),
        (None, None, True),
        ("Sample Street", None, False),
        (None, "Sample Street", False),
    ],
)
def test_place_text_is_lenient(want, got, matches):
    expected, actual = extracted(place_text=want), extracted(place_text=got)
    assert field_matches("place_text", expected, actual) is matches


@pytest.mark.parametrize(
    ("want", "got", "matches"),
    [
        (["child", "elderly"], ["elderly", "child"], True),
        ([], [], True),
        (["child"], [], False),
        ([], ["child"], False),
        (["child", "elderly"], ["child"], False),
        (["child"], ["child", "elderly"], False),
    ],
)
def test_vulnerable_is_compared_as_a_set(want, got, matches):
    expected, actual = extracted(vulnerable=want), extracted(vulnerable=got)
    assert field_matches("vulnerable", expected, actual) is matches


@pytest.mark.parametrize(
    ("name", "other"),
    [("people", 3), ("people", None), ("hazard", "none"), ("need", "medical")],
)
def test_other_fields_must_be_equal(name, other):
    assert field_matches(name, extracted(), extracted())
    assert not field_matches(name, extracted(), extracted(**{name: other}))


def test_score_fields_counts_missing_fields_as_mismatches():
    outcomes = [
        outcome(
            "R001",
            "critical",
            "critical",
            expected_fields=extracted(),
            fields=extracted(people=9),
        ),
        outcome("R002", "critical", None, expected_fields=extracted()),
    ]
    scores = score_fields(outcomes)
    assert scores["people"].mismatches == ["R001", "R002"]
    assert scores["people"].correct == 0
    for name in FIELD_NAMES:
        if name != "people":
            assert scores[name].mismatches == ["R002"]
            assert (scores[name].correct, scores[name].total) == (1, 2)


# Saved replies


def text_of(report_id):
    """The text of a report in the dataset fixture."""
    return f"Help, flood. {REPORT_MARKER}{int(report_id[1:])}"


def record(report_id="R001", replies=("a",), *, text=None, model=MODEL, **more):
    messages = build_messages(text_of(report_id) if text is None else text)
    return {
        "report_id": report_id,
        "model": model,
        "messages_sha256": hash_messages(messages),
        "replies": list(replies),
        **more,
    }


def test_load_replies(write_jsonl):
    failed = record("R002", [], error="APITimeoutError")
    path = write_jsonl("replies.jsonl", record(), "", "   ", failed)
    assert load_replies(str(path)) == {
        "R001": SavedRecord(**record()),
        "R002": SavedRecord(**failed),
    }
    assert load_replies(str(path))["R001"].error is None


def test_load_replies_accepts_byte_order_mark(write_jsonl):
    path = write_jsonl("replies.jsonl", b"\xef\xbb\xbf" + json.dumps(record()).encode())
    assert load_replies(str(path)) == {"R001": SavedRecord(**record())}


def test_load_replies_of_empty_file(write_jsonl):
    assert load_replies(str(write_jsonl("replies.jsonl"))) == {}


MALFORMED = {
    "not_json": f"{REPLY_MARKER}",
    "truncated": '{"report_id": "R001", "replies": [',
    "list": json.dumps([REPLY_MARKER]),
    "number": "5",
    "null": "null",
    "string": json.dumps(REPLY_MARKER),
    **{
        f"no_{key}": json.dumps({k: v for k, v in record().items() if k != key})
        for key in ("report_id", "model", "messages_sha256", "replies")
    },
    "old_format": json.dumps({"report_id": "R001", "replies": [REPLY_MARKER]}),
    "extra_key": json.dumps(record(extra=REPLY_MARKER)),
    "id_not_string": json.dumps({**record(), "report_id": 1}),
    "model_not_string": json.dumps({**record(), "model": None}),
    "hash_not_string": json.dumps({**record(), "messages_sha256": 5}),
    "replies_string": json.dumps({**record(), "replies": REPLY_MARKER}),
    "replies_null": json.dumps({**record(), "replies": None}),
    "reply_not_string": json.dumps({**record(), "replies": [{"a": 1}]}),
    "error_not_string": json.dumps(record(error=5)),
    "error_empty": json.dumps(record(error="")),
    "error_message": json.dumps(record(error=f"Error: {REPLY_MARKER}")),
}


@pytest.mark.parametrize("line", MALFORMED.values(), ids=MALFORMED)
def test_malformed_record(write_jsonl, line):
    path = write_jsonl("replies.jsonl", record("R009"), line)
    with pytest.raises(ReplayError, match="line 2: not a saved reply record") as caught:
        load_replies(str(path))
    assert REPLY_MARKER not in str(caught.value)


def test_repeated_id(write_jsonl):
    path = write_jsonl("replies.jsonl", record(), record(replies=["b"]))
    with pytest.raises(ReplayError, match="line 2: repeated id R001"):
        load_replies(str(path))


@pytest.mark.parametrize(
    "line", [b"\xff\xfe", b'{"report_id": "\xe9"}'], ids=["bytes", "latin1"]
)
def test_non_utf8_names_the_file_and_line(write_jsonl, line):
    path = write_jsonl("replies.jsonl", record(), line)
    with pytest.raises(ReplayError, match="line 2: not valid UTF-8") as caught:
        load_replies(str(path))
    assert "replies.jsonl" in str(caught.value)


MESSAGES = build_messages(text_of("R005"))


def saved_record(replies=("one", "two"), **more):
    return SavedRecord(**record("R005", replies, **more))


def test_hash_of_messages():
    digest = hash_messages(MESSAGES)
    assert digest == hash_messages(build_messages(text_of("R005")))
    assert digest != hash_messages(build_messages(text_of("R005") + " "))
    assert len(digest) == 64
    assert REPORT_MARKER not in digest


def test_replay_model_returns_in_order_then_reports_exhaustion():
    saved = saved_record()
    model = ReplayModel(saved)
    assert [model(MESSAGES), model(MESSAGES)] == ["one", "two"]
    model.check_used()
    with pytest.raises(ReplayError, match="ran out for R005"):
        model(MESSAGES)
    assert saved.replies == ["one", "two"]  # the record itself is not used up


def test_replay_model_raises_the_saved_error_once_after_the_replies():
    model = ReplayModel(saved_record(["one"], error="RateLimitError"))
    assert model(MESSAGES) == "one"
    with pytest.raises(openai.APIError) as caught:
        model(MESSAGES)
    assert type(caught.value).__name__ == "RateLimitError"
    model.check_used()
    with pytest.raises(ReplayError, match="ran out for R005"):
        model(MESSAGES)


@pytest.mark.parametrize(
    ("replies", "error", "calls"),
    [(["one"], None, 0), (["one", "two"], None, 1), ([], "APIError", 0)],
    ids=["nothing_used", "one_left", "error_left"],
)
def test_check_used_reports_leftovers(replies, error, calls):
    model = ReplayModel(saved_record(replies, error=error))
    for _ in range(calls):
        model(MESSAGES)
    with pytest.raises(ReplayError, match="unused saved replies for R005"):
        model.check_used()


def test_replay_model_refuses_different_messages():
    model = ReplayModel(saved_record())
    with pytest.raises(ReplayError, match="messages for R005 differ") as caught:
        model(build_messages(f"changed {REPORT_MARKER}"))
    assert REPORT_MARKER not in str(caught.value)


def test_recording_model_fills_the_record():
    saved = {"replies": []}
    outcomes = iter(["one", "two"])
    model = recording_model(lambda messages: next(outcomes), saved)
    assert [model(MESSAGES), model(MESSAGES)] == ["one", "two"]
    assert saved == {
        "replies": ["one", "two"],
        "messages_sha256": hash_messages(MESSAGES),
    }


def test_recording_model_keeps_only_the_error_class_name():
    error = openai.APIConnectionError(
        message=REPLY_MARKER, request=httpx2.Request("POST", "https://example.invalid")
    )

    def fail(messages):
        raise error

    saved = {"replies": []}
    with pytest.raises(openai.APIConnectionError) as caught:
        recording_model(fail, saved)(MESSAGES)
    assert caught.value is error
    assert saved == {
        "replies": [],
        "messages_sha256": hash_messages(MESSAGES),
        "error": "APIConnectionError",
    }


# main


def test_save_then_replay_gives_identical_results(
    tmp_path, dataset, use_model, monkeypatch, capsys
):
    saved = tmp_path / "replies.jsonl"
    results = []
    real_score = evaluate.score_urgency

    def capture(outcomes):
        results.append(list(outcomes))
        return real_score(outcomes)

    monkeypatch.setattr(evaluate, "score_urgency", capture)
    fake = use_model(*LIVE_REPLIES)
    run(dataset, "--approach", "model", "--save-replies", saved)
    live = capsys.readouterr().out
    assert fake.calls == 5
    assert load_replies(str(saved)) == {
        report_id: SavedRecord(**record(report_id, replies))
        for report_id, replies in (
            ("R001", [reply()]),
            ("R002", [REPLY_MARKER, reply(need="supplies")]),
            ("R003", [REPLY_MARKER, ""]),
        )
    }
    assert REPORT_MARKER not in saved.read_text(encoding="utf-8")

    def forbidden():
        raise AssertionError("replay must not build the live model")

    monkeypatch.setattr(evaluate, "deepseek_model", forbidden)
    before = saved.read_bytes()
    run(dataset, "--approach", "model", "--replay", saved)
    replayed = capsys.readouterr().out

    assert results[0] == results[1]
    assert [item.attempts for item in results[0]] == [1, 2, 2]
    assert without_timing(replayed) == without_timing(live)
    assert row(replayed, "seconds per report") == "n/a"
    assert row(live, "seconds per report") != "n/a"
    assert row(live, "urgency exact") == "1/3 (33.3%)"
    assert row(live, "URGENT ranked too low") == (
        "1 of 3 urgent (1 more in manual review, not ranked)  R002"
    )
    assert row(live, "manual review  ") == "1  R003"
    assert saved.read_bytes() == before
    assert REPORT_MARKER not in live + replayed
    assert REPLY_MARKER not in live + replayed
    assert "Sample Street" not in live + replayed


def test_save_refuses_to_overwrite(tmp_path, dataset, use_model):
    saved = tmp_path / "replies.jsonl"
    saved.write_bytes(b"earlier run\n")
    fake = use_model(*LIVE_REPLIES)
    message = run_fails(dataset, "--save-replies", saved)
    assert "replies.jsonl" in message
    assert saved.read_bytes() == b"earlier run\n"
    assert fake.calls == 0


def test_save_cannot_overwrite_the_dataset(dataset, use_model):
    before = dataset.read_bytes()
    fake = use_model(*LIVE_REPLIES)
    run_fails(dataset, "--save-replies", dataset)
    assert dataset.read_bytes() == before
    assert fake.calls == 0


def request():
    return httpx2.Request("POST", "https://example.invalid")


def status_error(cls, code):
    response = httpx2.Response(code, request=request())
    return cls(REPLY_MARKER, response=response, body={"error": REPLY_MARKER})


API_ERRORS = {
    "APIConnectionError": lambda: openai.APIConnectionError(
        message=REPLY_MARKER, request=request()
    ),
    "APITimeoutError": lambda: openai.APITimeoutError(request=request()),
    "BadRequestError": lambda: status_error(openai.BadRequestError, 400),
    "AuthenticationError": lambda: status_error(openai.AuthenticationError, 401),
    "RateLimitError": lambda: status_error(openai.RateLimitError, 429),
    "InternalServerError": lambda: status_error(openai.InternalServerError, 500),
    "APIResponseValidationError": lambda: openai.APIResponseValidationError(
        httpx2.Response(200, request=request()), None, message=REPLY_MARKER
    ),
}


@pytest.mark.parametrize("before", [[], ["not json"]], ids=["first", "retry"])
@pytest.mark.parametrize("name", API_ERRORS)
def test_request_failure_replays_to_the_same_outcome(
    tmp_path, dataset, use_model, name, before
):
    saved = tmp_path / "replies.jsonl"
    reports = load_labeled_reports(dataset)
    use_model(reply(), *before, API_ERRORS[name](), reply())
    live = evaluate.run_live(reports, str(saved))
    replayed = evaluate.run_replay(reports, str(saved))

    assert replayed == live
    assert replayed[1].predicted is None
    assert replayed[1].manual_reason == f"model request failed ({name})"
    assert replayed[1].attempts == len(before) + 1
    assert load_replies(str(saved))["R002"] == SavedRecord(
        **record("R002", before, error=name)
    )
    assert load_replies(str(saved))["R001"].error is None
    text = saved.read_text(encoding="utf-8")
    assert REPLY_MARKER not in text
    assert REPORT_MARKER not in text


def test_failed_request_replays_through_main(tmp_path, dataset, use_model, capsys):
    saved = tmp_path / "replies.jsonl"
    use_model(reply(), API_ERRORS["APIConnectionError"](), reply())
    run(dataset, "--approach", "model", "--save-replies", saved)
    live = capsys.readouterr().out
    run(dataset, "--approach", "model", "--replay", saved)
    replayed = capsys.readouterr().out

    assert without_timing(replayed) == without_timing(live)
    assert row(live, "manual review  ") == "1  R002"
    assert "  R002: model request failed (APIConnectionError)" in replayed
    assert REPLY_MARKER not in live + replayed
    assert "note:" not in live


def test_interrupted_run_keeps_finished_replies(tmp_path, dataset, use_model):
    saved = tmp_path / "replies.jsonl"
    use_model(reply(), KeyboardInterrupt())
    with pytest.raises(KeyboardInterrupt):
        run(dataset, "--approach", "model", "--save-replies", saved)
    assert load_replies(str(saved)) == {
        "R001": SavedRecord(**record("R001", [reply()]))
    }


@pytest.mark.parametrize("approach", ["model", "both"])
def test_live_run_without_a_key_fails_and_leaves_no_file(
    tmp_path, dataset, monkeypatch, approach
):
    monkeypatch.setattr(evaluate, "deepseek_model", deepseek_model)  # the real one
    saved = tmp_path / "replies.jsonl"
    message = run_fails(dataset, "--approach", approach, "--save-replies", saved)
    assert "DEEPSEEK_API_KEY" in message
    assert not saved.exists()


def test_baseline_needs_no_key(dataset, capsys):
    run(dataset, "--approach", "baseline")
    output = capsys.readouterr().out
    assert output.startswith("3 reports")
    assert "== baseline ==" in output
    assert "== model ==" not in output
    assert REPORT_MARKER not in output


def test_both_approaches_with_replay_need_no_key(dataset, write_jsonl, capsys):
    saved = write_jsonl(
        "replies.jsonl", *[record(f"R00{n}", [reply()]) for n in (1, 2, 3)]
    )
    run(dataset, "--replay", saved)
    output = capsys.readouterr().out
    assert "== baseline ==" in output
    assert "== model ==" in output
    assert REPORT_MARKER not in output


def test_replay_with_a_missing_id(dataset, write_jsonl, capsys):
    saved = write_jsonl("replies.jsonl", record("R002", [reply()]))
    message = run_fails(dataset, "--approach", "model", "--replay", saved)
    assert "no saved replies for R001, R003" in message
    assert "== model ==" not in capsys.readouterr().out


REPLAY_FAILURES = {
    "model_mismatch": (
        record("R002", [reply()], model="other-model"),
        "saved replies for R002 are from a different model",
    ),
    "changed_report": (
        record("R002", [reply()], text="An earlier version of the report"),
        "the messages for R002 differ",
    ),
    "wrong_hash": (
        {**record("R002", [reply()]), "messages_sha256": "0" * 64},
        "the messages for R002 differ",
    ),
    "ran_out": (record("R002", ["not json"]), "saved replies ran out for R002"),
    "no_replies": (record("R002", []), "saved replies ran out for R002"),
    "unused_reply": (
        record("R002", [reply(), REPLY_MARKER]),
        "unused saved replies for R002",
    ),
    "unused_error": (
        record("R002", [reply()], error="APITimeoutError"),
        "unused saved replies for R002",
    ),
    "malformed": (REPLY_MARKER, "line 2: not a saved reply record"),
    "repeated": (record("R001", [reply()]), "line 2: repeated id R001"),
    "not_utf8": (b"\xff\xfe" + REPLY_MARKER.encode(), "line 2: not valid UTF-8"),
}


@pytest.mark.parametrize(
    ("second", "expected"), REPLAY_FAILURES.values(), ids=REPLAY_FAILURES
)
def test_replay_that_cannot_reproduce_the_run(
    dataset, write_jsonl, capsys, second, expected
):
    saved = write_jsonl(
        "replies.jsonl",
        record("R001", [reply()]),
        second,
        record("R003", [reply()]),
    )
    message = run_fails(dataset, "--approach", "model", "--replay", saved)
    assert expected in message
    output = capsys.readouterr().out
    assert "== model ==" not in output
    for marker in (REPORT_MARKER, REPLY_MARKER):
        assert marker not in message + output


def test_dataset_given_as_replay_file(dataset):
    message = run_fails(dataset, "--approach", "model", "--replay", dataset)
    assert "not a saved reply record" in message
    assert REPORT_MARKER not in message


def test_missing_files(tmp_path, dataset):
    absent = tmp_path / "absent.jsonl"
    assert "absent.jsonl" in run_fails(absent, "--approach", "baseline")
    assert "absent.jsonl" in run_fails(dataset, "--replay", absent)


@pytest.mark.parametrize("kind", ["invalid_value", "extra_key", "repeated_id"])
def test_bad_dataset_does_not_print_report_text(make_item, write_jsonl, capsys, kind):
    good = make_item("R001", text=f"Flood. {REPORT_MARKER}")
    bad = make_item("R002", text=f"Flood. {REPORT_MARKER}")
    if kind == "invalid_value":
        bad["expected"]["urgency"] = REPORT_MARKER
    elif kind == "extra_key":
        bad["report"][REPORT_MARKER] = REPORT_MARKER
    else:
        bad["report"]["id"] = "R001"
    path = write_jsonl("bad.jsonl", good, bad)
    message = run_fails(path, "--approach", "baseline")
    assert "line 2" in message
    assert REPORT_MARKER not in message
    assert REPORT_MARKER not in capsys.readouterr().out


def test_empty_dataset(write_jsonl, tmp_path, use_model, capsys):
    path = write_jsonl("empty.jsonl")
    use_model()
    run(path, "--save-replies", tmp_path / "replies.jsonl")
    output = capsys.readouterr().out
    assert output.startswith("0 reports")
    assert output.count("seconds per report     n/a") == 2


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["x.jsonl", "--approach", "other"],
        ["x.jsonl", "--save-replies", "a", "--replay", "b"],
        ["x.jsonl", "--approach", "baseline", "--replay", "b"],
        ["x.jsonl", "--approach", "baseline", "--save-replies", "a"],
    ],
    ids=["no_dataset", "bad_approach", "save_and_replay", "replay", "save"],
)
def test_bad_arguments(args):
    with pytest.raises(SystemExit) as caught:
        evaluate.main(args)
    assert caught.value.code == 2


def test_development_reports_replayed_from_expected_fields(write_jsonl, capsys):
    """Perfect replies score perfectly, and no report text reaches the output."""
    reports = load_labeled_reports(*DEV_FILES)
    saved = write_jsonl(
        "replies.jsonl",
        *[
            record(
                item.report.id,
                [item.expected.fields.model_dump_json()],
                text=item.report.text,
            )
            for item in reports
        ],
    )
    before = [path.read_bytes() for path in DEV_FILES]
    run(*DEV_FILES, "--replay", saved)
    output = capsys.readouterr().out

    assert output.startswith("30 reports")
    model = output[output.index("== model ==") :]
    assert row(model, "urgency exact") == "30/30 (100.0%)"
    assert row(model, "URGENT ranked too low").startswith("0 of ")
    assert row(model, "manual review  ") == "0"
    for name in FIELD_NAMES:
        exact = ", exact 30/30 (100.0%)" if name == "place_text" else ""
        assert row(model, f"field {name}") == "30/30 (100.0%)" + exact

    for item in reports:
        assert item.report.text not in output
        place = item.expected.fields.place_text
        assert place is None or place not in output
    assert [path.read_bytes() for path in DEV_FILES] == before


def test_script_runs_from_the_command_line(dataset):
    env = {k: v for k, v in os.environ.items() if k != "DEEPSEEK_API_KEY"}
    done = subprocess.run(
        [
            sys.executable,
            str(ROOT / "evaluation" / "evaluate.py"),
            str(dataset),
            "--approach",
            "baseline",
        ],
        cwd=dataset.parent,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert "== baseline ==" in done.stdout
    assert REPORT_MARKER not in done.stdout + done.stderr
