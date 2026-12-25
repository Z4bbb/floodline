"""--approach full, usage and cost, --summary and the save path guard (M8).

Fake model replies only. No test reads .env or uses the network. All report
content here is fictional, and files are written to temporary folders.
"""

import json
import os
import re
import socket
from pathlib import Path
from types import SimpleNamespace

import httpx2
import openai
import pytest
from langsmith import utils as langsmith_utils

from evaluation import evaluate
from evaluation.evaluate import (
    Outcome,
    SavedRecord,
    format_breakdown,
    format_usage,
    load_replies,
    metered_model,
)
from floodline.ai import client, deepseek_model
from floodline.ai.client import MODEL, Usage
from floodline.schemas.report import Urgency, load_labeled_reports

ROOT = Path(__file__).resolve().parents[1]
DEV_FILES = [ROOT / "data" / "reports" / f"dev_{n:02d}.jsonl" for n in (1, 2, 3)]

REPORT_MARKER = "REPORTMARKER"
REPLY_MARKER = "REPLYMARKER"
ERROR_MARKER = "ERRORMARKER"
SAME = '{"same_incident": true}'
NOT_SAME = '{"same_incident": false}'
EXTRACTED = json.dumps(
    {
        "place_text": "Lahug",
        "people": 2,
        "vulnerable": ["child"],
        "hazard": "flood",
        "need": "rescue",
    }
)
# R001, R002 duplicates it, R003 goes to manual review, R004 is compared twice
LIVE = (
    EXTRACTED,
    EXTRACTED, SAME,
    REPLY_MARKER, REPLY_MARKER,
    EXTRACTED, NOT_SAME, NOT_SAME,
)  # fmt: skip
CALL = Usage(1000, 400, 100)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("a test tried to reach the real model or the network")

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
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(evaluate, "deepseek_model", forbidden)


@pytest.fixture(autouse=True)
def temporary_datasets_count_as_inside(monkeypatch, tmp_path):
    """Else they would force --summary. Tests of that rule use real_root."""
    monkeypatch.setattr(evaluate, "ROOT", Path(tmp_path.anchor))


@pytest.fixture
def real_root(temporary_datasets_count_as_inside, monkeypatch):
    monkeypatch.setattr(evaluate, "ROOT", ROOT)


class FakeModel:
    """Returns or raises the queued outcomes, reporting usage like the client."""

    def __init__(self, outcomes, usage=CALL):
        self.outcomes = list(outcomes)
        self.usage = usage
        self.calls = []
        self.last_usage = None

    def __call__(self, messages):
        self.last_usage = None
        self.calls.append([dict(message) for message in messages])
        assert self.outcomes, "the model was called more often than expected"
        outcome = self.outcomes.pop(0)
        if isinstance(outcome, BaseException):
            raise outcome
        self.last_usage = self.usage
        return outcome


@pytest.fixture
def use_model(monkeypatch):
    def use(outcomes=LIVE, usage=CALL):
        fake = FakeModel(outcomes, usage)
        monkeypatch.setattr(evaluate, "deepseek_model", lambda: fake)
        return fake

    return use


@pytest.fixture
def dataset(make_item, write_jsonl):
    items = []
    for number, (language, tags) in enumerate(
        [("ceb", []), ("tl", []), ("en", ["prank"]), ("ceb", ["injection"])], start=1
    ):
        item = make_item(
            f"R{number:03d}",
            duplicate_of="R001" if number == 2 else None,
            text=f"Help, flood. {REPORT_MARKER}{number}",
        )
        item["report"]["received_at"] = f"2026-01-01T{7 + number:02d}:00:00+08:00"
        item["language"] = language
        item["tags"] += tags
        item["expected"]["barangay"] = "Lahug"
        item["expected"]["city"] = "Cebu City"
        items.append(item)
    return write_jsonl("data.jsonl", *items)


def run(*args):
    evaluate.main([str(arg) for arg in args])


def run_fails(*args):
    with pytest.raises(SystemExit) as caught:
        run(*args)
    message = str(caught.value)
    assert message.startswith("error: ")
    return message


def section(output, name):
    """One table, without its timing line."""
    start = output.index(f"== {name} ==")
    body = output[start:].split("\n\n")[0].splitlines()
    return [line for line in body if not line.startswith("seconds per report")]


def row(lines, label):
    found = [line for line in lines if line.startswith(label)]
    assert len(found) == 1, f"one row labelled {label!r} expected"
    return found[0][len(label) :].strip()


def assert_no_content(output):
    for marker in (
        REPORT_MARKER,
        REPLY_MARKER,
        ERROR_MARKER,
        "Help, flood",
        "same_incident",
    ):
        assert marker not in output


def full(dataset, *args):
    return (dataset, "--approach", "full", *args)


# --approach full


def test_full_scores_equal_graph_and_match_from_one_set_of_calls(
    dataset, use_model, capsys
):
    use_model((EXTRACTED, EXTRACTED, REPLY_MARKER, REPLY_MARKER, EXTRACTED))
    run(dataset, "--approach", "graph")
    graph = capsys.readouterr().out
    matching = use_model()
    run(dataset, "--approach", "match")
    match = capsys.readouterr().out
    fake = use_model()
    run(*full(dataset))
    output = capsys.readouterr().out

    assert fake.outcomes == []
    assert fake.calls == matching.calls
    assert len(fake.calls) == 8
    assert section(output, "graph") == section(graph, "graph")
    assert section(output, "match") == section(match, "match")
    assert row(section(output, "match"), "duplicates found") == "1/1 (100.0%)"
    assert_no_content(output)


def test_full_prints_the_tables_in_order_with_the_baseline(
    dataset, use_model, capsys
):
    run(dataset, "--approach", "baseline")
    baseline = capsys.readouterr().out
    use_model()
    run(*full(dataset))
    output = capsys.readouterr().out

    assert output.startswith("4 reports\n")
    assert section(output, "baseline") == section(baseline, "baseline")
    assert re.findall(r"^== .* ==$", output, re.MULTILINE) == [
        "== baseline ==",
        "== graph ==",
        "== match ==",
        "== by language and tag ==",
        "== model calls ==",
    ]


def test_full_counts_calls_tokens_and_cost(dataset, use_model, capsys):
    use_model()
    run(*full(dataset))
    calls = section(capsys.readouterr().out, "model calls")

    assert row(calls, "calls") == "8 (5 intake, 3 compare)"
    assert row(calls, "input tokens") == "8000"
    assert row(calls, "  cache hit") == "3200"
    assert row(calls, "  cache miss") == "4800"
    assert row(calls, "output tokens") == "800"
    # (4800 * 0.15 + 3200 * 0.003 + 800 * 0.60) / 1,000,000
    assert row(calls, "cost, off-peak") == "total $0.001210, per report $0.000302"
    assert row(calls, "cost, peak") == "total $0.002419, per report $0.000605"
    assert re.fullmatch(r"\d+\.\d{4} s", row(calls, "model time per report"))


def test_full_saves_usage_and_replays_it_without_a_model(
    dataset, tmp_path, use_model, monkeypatch, capsys
):
    replies, compares = tmp_path / "r.jsonl", tmp_path / "c.jsonl"
    use_model()
    run(*full(dataset, "--save-replies", replies, "--save-compare-replies", compares))
    live = capsys.readouterr().out

    saved = load_replies(str(replies))
    assert [
        (r.input_tokens, r.cache_hit_tokens, r.output_tokens) for r in saved.values()
    ] == [
        (1000, 400, 100),
        (1000, 400, 100),
        (2000, 800, 200),  # the retry is added to the first call
        (1000, 400, 100),
    ]
    assert all(r.seconds >= 0 for r in saved.values())
    lines = [json.loads(x) for x in compares.read_text("utf-8").splitlines()]
    assert [x["input_tokens"] for x in lines] == [1000, 1000, 1000]
    for path in (replies, compares):
        assert REPORT_MARKER not in path.read_text("utf-8")

    monkeypatch.setattr(
        evaluate, "deepseek_model", lambda: pytest.fail("replay called the model")
    )
    run(*full(dataset, "--replay", replies, "--replay-compare", compares))
    replayed = capsys.readouterr().out
    for name in ("graph", "match", "by language and tag", "model calls"):
        assert section(replayed, name) == section(live, name)
    assert "seconds per report     n/a" in replayed


USAGE_KEYS = ("seconds", "input_tokens", "cache_hit_tokens", "output_tokens")


def test_old_reply_files_load_and_show_unknown_usage(
    dataset, tmp_path, use_model, capsys
):
    replies, compares = tmp_path / "r.jsonl", tmp_path / "c.jsonl"
    use_model()
    run(*full(dataset, "--save-replies", replies, "--save-compare-replies", compares))
    live = capsys.readouterr().out
    for path in (replies, compares):
        old = [json.loads(x) for x in path.read_text("utf-8").splitlines()]
        path.write_text(
            "".join(
                json.dumps({k: v for k, v in x.items() if k not in USAGE_KEYS}) + "\n"
                for x in old
            ),
            encoding="utf-8",
        )

    assert load_replies(str(replies))["R001"].input_tokens is None
    run(*full(dataset, "--replay", replies, "--replay-compare", compares))
    output = capsys.readouterr().out
    calls = section(output, "model calls")
    assert section(output, "match") == section(live, "match")
    assert row(calls, "calls") == "8 (5 intake, 3 compare)"
    for label in (
        "model time per report",
        "input tokens",
        "  cache hit",
        "  cache miss",
        "output tokens",
        "cost, off-peak",
        "cost, peak",
    ):
        assert row(calls, label) == "unknown"


@pytest.mark.parametrize(
    "usage",
    [None, Usage(), Usage(1000, None, 100), Usage(1000, 400, None)],
    ids=["no_usage", "empty", "no_cache_split", "no_output"],
)
def test_full_with_missing_usage_has_no_cost(dataset, use_model, capsys, usage):
    use_model(usage=usage)
    run(*full(dataset))
    calls = section(capsys.readouterr().out, "model calls")
    assert row(calls, "cost, off-peak") == "unknown"
    assert row(calls, "cost, peak") == "unknown"


def test_full_replays_the_dev_reports_without_printing_them(
    write_jsonl, monkeypatch, capsys, tmp_path
):
    reports = load_labeled_reports(*DEV_FILES)
    replies = write_jsonl(
        "replies.jsonl",
        *[
            {
                "report_id": item.report.id,
                "model": MODEL,
                "messages_sha256": evaluate.hash_messages(
                    evaluate_messages(item.report.text)
                ),
                "replies": [item.expected.fields.model_dump_json()],
            }
            for item in reports
        ],
    )
    monkeypatch.setattr(evaluate, "deepseek_model", lambda: lambda messages: NOT_SAME)
    before = [path.read_bytes() for path in DEV_FILES]
    run(*DEV_FILES, "--approach", "full", "--replay", replies)
    output = capsys.readouterr().out

    assert output.startswith("100 reports\n")
    assert row(section(output, "graph"), "urgency exact") == "100/100 (100.0%)"
    for item in reports:
        assert item.report.text not in output
        place = item.expected.fields.place_text
        assert place is None or place not in output
    assert [path.read_bytes() for path in DEV_FILES] == before


def evaluate_messages(text):
    from floodline.ai.extract import build_messages

    return build_messages(text)


def test_full_without_a_key_fails_and_leaves_no_file(
    dataset, tmp_path, monkeypatch
):
    monkeypatch.setattr(evaluate, "deepseek_model", deepseek_model)
    replies, compares = tmp_path / "r.jsonl", tmp_path / "c.jsonl"
    message = run_fails(
        *full(dataset, "--save-replies", replies, "--save-compare-replies", compares)
    )
    assert "DEEPSEEK_API_KEY" in message
    assert not replies.exists()
    assert not compares.exists()


def test_full_on_an_empty_dataset(write_jsonl, use_model, capsys):
    use_model(())
    run(write_jsonl("empty.jsonl"), "--approach", "full")
    calls = section(capsys.readouterr().out, "model calls")
    assert row(calls, "calls") == "0 (0 intake, 0 compare)"
    assert row(calls, "model time per report") == "n/a"
    assert row(calls, "cost, off-peak") == "total $0.000000, per report n/a"


# Breakdown


def test_breakdown_counts_each_language_and_tag(dataset):
    reports = load_labeled_reports(dataset)
    critical = Urgency.CRITICAL
    outcomes = [
        Outcome("R001", critical, critical),
        Outcome("R002", critical, Urgency.LOW),
        Outcome("R003", critical, None, manual_reason="bad"),
        Outcome("R004", critical, critical),
    ]
    lines = format_breakdown(reports, [("graph", outcomes)]).splitlines()

    assert row(lines, "language ceb") == (
        "graph     exact 2/2 (100.0%), urgent too low 0 of 2, "
        "urgent in manual review 0"
    )
    assert row(lines, "language tl") == (
        "graph     exact 0/1 (0.0%), urgent too low 1 of 1, urgent in manual review 0"
    )
    assert row(lines, "language mixed") == (
        "graph     exact 0/0, urgent too low 0 of 0, urgent in manual review 0"
    )
    assert row(lines, "tag prank").endswith("urgent in manual review 1")
    assert "exact 1/1" in row(lines, "tag injection")
    assert "exact 0/1" in row(lines, "tag duplicate")
    assert "exact 0/0" in row(lines, "tag vague_place")
    assert "exact 1/1" in row(lines, "no tag")
    assert not re.search(r"R\d{3}", "\n".join(lines))


# Usage and cost arithmetic


def saved(**more):
    values = {"report_id": "R001", "model": MODEL, "messages_sha256": "x"}
    return SavedRecord(**{**values, "replies": ["a"], **more})


def priced(input_tokens, hit, output, reports=1):
    record = saved(
        seconds=1.0,
        input_tokens=input_tokens,
        cache_hit_tokens=hit,
        output_tokens=output,
    )
    return format_usage([record], [], reports).splitlines()


@pytest.mark.parametrize(
    ("tokens", "off_peak", "peak"),
    [
        ((1_000_000, 0, 0), "0.150000", "0.300000"),
        ((1_000_000, 1_000_000, 0), "0.003000", "0.006000"),
        ((0, 0, 1_000_000), "0.600000", "1.200000"),
        ((2_000_000, 1_000_000, 1_000_000), "0.753000", "1.506000"),
        ((0, 0, 0), "0.000000", "0.000000"),
    ],
    ids=["miss", "hit", "output", "all", "nothing"],
)
def test_cost_per_million_tokens(tokens, off_peak, peak):
    lines = priced(*tokens)
    assert row(lines, "cost, off-peak") == (
        f"total ${off_peak}, per report ${off_peak}"
    )
    assert row(lines, "cost, peak") == f"total ${peak}, per report ${peak}"


def test_cost_per_report_divides_by_reports_not_calls():
    lines = priced(2_000_000, 0, 0, reports=4)
    assert row(lines, "cost, off-peak") == "total $0.300000, per report $0.075000"
    assert row(lines, "model time per report") == "0.2500 s"


def test_one_unknown_record_makes_that_total_unknown():
    known = saved(seconds=1.0, input_tokens=10, cache_hit_tokens=5, output_tokens=2)
    partial = saved(seconds=2.0, input_tokens=10, cache_hit_tokens=5)
    lines = format_usage([known], [partial], 1).splitlines()
    assert row(lines, "input tokens") == "20"
    assert row(lines, "output tokens") == "unknown"
    assert row(lines, "model time per report") == "3.0000 s"
    assert row(lines, "cost, off-peak") == "unknown"


def test_a_failed_request_counts_as_a_call():
    records = [saved(replies=[], error="APITimeoutError"), saved(error="APIError")]
    lines = format_usage(records, [], 2).splitlines()
    assert row(lines, "calls") == "3 (3 intake, 0 compare)"


def test_metered_model_adds_up_and_drops_a_total_with_a_gap():
    fake = FakeModel(("a", "b", "c"))
    record = {}
    model = metered_model(fake, record)
    model([])
    model([])
    assert (record["input_tokens"], record["output_tokens"]) == (2000, 200)
    fake.usage = Usage(5, None, 1)
    model([])
    assert record["input_tokens"] == 2005
    assert "cache_hit_tokens" not in record
    assert record["seconds"] >= 0
    assert record["partial_usage"] == {
        "unreported_calls": 1,
        "input_tokens": 2000,
        "cache_hit_tokens": 800,
        "output_tokens": 200,
    }


def test_metered_model_times_a_failed_call_and_keeps_tokens_unknown():
    fake = FakeModel((RuntimeError("x"), "a"))
    record = {}
    model = metered_model(fake, record)
    with pytest.raises(RuntimeError):
        model([])
    model([])
    assert "seconds" in record
    assert "input_tokens" not in record


def test_metered_model_without_usage_attribute():
    record = {}
    assert metered_model(lambda messages: "a", record)([]) == "a"
    assert sorted(record) == ["partial_usage", "seconds"]
    assert record["partial_usage"] == {
        "unreported_calls": 1,
        "input_tokens": 0,
        "cache_hit_tokens": 0,
        "output_tokens": 0,
    }


# Lower bounds when some calls did not report usage


def test_lower_bound_rows_count_only_the_reported_calls(
    dataset, tmp_path, use_model, monkeypatch, capsys
):
    fake = use_model()
    real_call = FakeModel.__call__

    def silent_first_call(self, messages):
        reply = real_call(self, messages)
        if len(self.calls) == 1:
            self.last_usage = None
        return reply

    monkeypatch.setattr(FakeModel, "__call__", silent_first_call)
    replies, compares = tmp_path / "r.jsonl", tmp_path / "c.jsonl"
    run(*full(dataset, "--save-replies", replies, "--save-compare-replies", compares))
    live = section(capsys.readouterr().out, "model calls")
    assert fake.outcomes == []

    assert row(live, "input tokens") == "unknown"
    assert row(live, "cost, off-peak") == "unknown"
    assert row(live, "unreported calls").startswith("1 of 8 without full usage")
    assert row(live, "known input tokens") == "at least 7000"
    assert row(live, "known cache hit") == "at least 2800"
    assert row(live, "known output tokens") == "at least 700"
    # (4200 * 0.15 + 2800 * 0.003 + 700 * 0.60) / 1,000,000
    assert row(live, "known cost, off-peak") == "at least $0.001058"
    assert row(live, "known cost, peak") == "at least $0.002117"
    assert load_replies(str(replies))["R001"].partial_usage["unreported_calls"] == 1

    run(*full(dataset, "--replay", replies, "--replay-compare", compares))
    assert section(capsys.readouterr().out, "model calls") == live


def test_full_usage_has_no_lower_bound_rows_and_says_what_is_not_counted():
    lines = priced(10, 5, 2)
    assert not [x for x in lines if x.startswith(("known", "unreported"))]
    assert "retries made inside the client" in row(lines, "not counted")


def test_records_without_any_usage_have_a_zero_lower_bound():
    lines = format_usage([saved(replies=["a", "b"])], [], 1).splitlines()
    assert row(lines, "unreported calls").startswith("2 of 2 ")
    assert row(lines, "known cost, off-peak") == "at least $0.000000"


GOOD_PARTIAL = {
    "unreported_calls": 1,
    "input_tokens": 5,
    "cache_hit_tokens": 2,
    "output_tokens": 1,
}


@pytest.mark.parametrize(
    "partial",
    [
        [],
        "x",
        {},
        {**GOOD_PARTIAL, "extra": 1},
        {**GOOD_PARTIAL, "input_tokens": -1},
        {**GOOD_PARTIAL, "output_tokens": 1.5},
        {**GOOD_PARTIAL, "unreported_calls": True},
        {**GOOD_PARTIAL, "cache_hit_tokens": 6},
    ],
)
def test_bad_partial_usage_is_refused(write_jsonl, partial):
    line = {
        "report_id": "R001",
        "model": "m",
        "messages_sha256": "x",
        "replies": [],
        "partial_usage": partial,
    }
    with pytest.raises(evaluate.ReplayError, match="line 1: not a saved"):
        load_replies(str(write_jsonl("r.jsonl", line)))


# A run that fails on its first report


@pytest.mark.parametrize("approach", ["model", "graph", "match", "full"])
@pytest.mark.parametrize("error", [RuntimeError, KeyboardInterrupt])
def test_first_report_failure_leaves_no_empty_reply_file(
    dataset, tmp_path, use_model, approach, error
):
    use_model((error(),))
    replies = tmp_path / "r.jsonl"
    with pytest.raises(error):
        run(dataset, "--approach", approach, "--save-replies", replies)
    assert not replies.exists()


@pytest.mark.parametrize("content", [b"", b"earlier run\n"])
def test_an_existing_reply_file_is_never_removed(
    dataset, tmp_path, use_model, content
):
    use_model()
    replies = tmp_path / "r.jsonl"
    replies.write_bytes(content)
    run_fails(dataset, "--approach", "model", "--save-replies", replies)
    assert replies.read_bytes() == content


# Datasets outside the repo are never shown


@pytest.mark.usefixtures("real_root")
@pytest.mark.parametrize(
    "approach", ["baseline", "model", "graph", "match", "full", "both"]
)
def test_outside_dataset_forces_summary(dataset, use_model, capsys, approach):
    replies = {"baseline": (), "match": LIVE, "full": LIVE}.get(
        approach, (EXTRACTED, EXTRACTED, REPLY_MARKER, REPLY_MARKER, EXTRACTED)
    )
    use_model(replies)
    run(dataset, "--approach", approach)  # no --summary
    captured = capsys.readouterr()
    output = captured.out + captured.err
    no_ids(output)
    assert_no_content(output)
    assert "manual review reasons" not in output


@pytest.mark.usefixtures("real_root")
def test_one_outside_dataset_forces_summary_for_all(make_item, write_jsonl, capsys):
    other = write_jsonl("more.jsonl", make_item("R900"))
    run(DEV_FILES[0], other, "--approach", "baseline")
    no_ids(capsys.readouterr().out)


@pytest.mark.parametrize("summary", [True, False], ids=["flag", "outside"])
def test_value_error_after_loading_shows_only_the_class(
    dataset, monkeypatch, capsys, summary
):
    def fail(*args):
        raise ValueError(f"R001 {REPORT_MARKER}")

    monkeypatch.setattr(evaluate, "run_baseline", fail)
    if not summary:
        monkeypatch.setattr(evaluate, "ROOT", ROOT)
    args = ["--summary"] if summary else []
    message = run_fails(dataset, "--approach", "baseline", *args)
    assert message == "error: the run failed (ValueError)"
    assert_no_content(capsys.readouterr().out)


# Tracing


@pytest.mark.parametrize("approach", ["graph", "match", "full"])
def test_graph_runs_are_untraced(dataset, monkeypatch, approach):
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    langsmith_utils.get_env_var.cache_clear()
    traced = []
    queue = list(LIVE)
    if approach == "graph":
        queue = [EXTRACTED] * 4

    def model(messages):
        traced.append(langsmith_utils.tracing_is_enabled())
        return queue.pop(0)

    monkeypatch.setattr(evaluate, "deepseek_model", lambda: model)
    try:
        assert langsmith_utils.tracing_is_enabled()
        run(dataset, "--approach", approach)
    finally:
        monkeypatch.delenv("LANGSMITH_TRACING")
        langsmith_utils.get_env_var.cache_clear()
    assert traced
    assert not any(traced)


BAD_USAGE = {
    "negative_tokens": '"input_tokens": -1',
    "float_tokens": '"output_tokens": 1.5',
    "bool_tokens": '"cache_hit_tokens": true',
    "text_tokens": f'"input_tokens": "{REPLY_MARKER}"',
    "negative_seconds": '"seconds": -0.1',
    "nan_seconds": '"seconds": NaN',
    "infinite_seconds": '"seconds": Infinity',
    "bool_seconds": '"seconds": true',
    "text_seconds": f'"seconds": "{REPLY_MARKER}"',
}


@pytest.mark.parametrize("extra", BAD_USAGE.values(), ids=BAD_USAGE)
def test_bad_saved_usage_is_refused(write_jsonl, extra):
    line = (
        '{"report_id": "R001", "model": "m", "messages_sha256": "x", '
        f'"replies": [], {extra}}}'
    )
    path = write_jsonl("r.jsonl", line)
    with pytest.raises(evaluate.ReplayError, match="line 1: not a saved") as caught:
        load_replies(str(path))
    assert REPLY_MARKER not in str(caught.value)


# Usage read from a response


def response(**usage):
    return SimpleNamespace(usage=SimpleNamespace(**usage))


def details(cached):
    return SimpleNamespace(cached_tokens=cached)


PARSED = {
    "deepseek": (
        response(prompt_tokens=10, prompt_cache_hit_tokens=4, completion_tokens=3),
        Usage(10, 4, 3),
    ),
    "openai_details": (
        response(prompt_tokens=10, prompt_tokens_details=details(6)),
        Usage(10, 6, None),
    ),
    "deepseek_first": (
        response(
            prompt_tokens=10,
            prompt_cache_hit_tokens=0,
            prompt_tokens_details=details(6),
        ),
        Usage(10, 0, None),
    ),
    "bad_deepseek_falls_back": (
        response(
            prompt_tokens=10,
            prompt_cache_hit_tokens=-1,
            prompt_tokens_details=details(6),
        ),
        Usage(10, 6, None),
    ),
    "hit_above_input": (
        response(prompt_tokens=10, prompt_cache_hit_tokens=11, completion_tokens=1),
        Usage(10, None, 1),
    ),
    "hit_equals_input": (
        response(prompt_tokens=10, prompt_cache_hit_tokens=10),
        Usage(10, 10, None),
    ),
    "hit_without_input": (
        response(prompt_cache_hit_tokens=4),
        Usage(None, 4, None),
    ),
    "wrong_types": (
        response(
            prompt_tokens="10", prompt_cache_hit_tokens=True, completion_tokens=2.0
        ),
        Usage(),
    ),
    "negative": (response(prompt_tokens=-1, completion_tokens=-1), Usage()),
    "details_none": (response(prompt_tokens_details=None), Usage()),
    "usage_none": (SimpleNamespace(usage=None), Usage()),
    "no_usage": (SimpleNamespace(), Usage()),
    "string_response": ("<html>", Usage()),
}


@pytest.mark.parametrize(("given", "expected"), PARSED.values(), ids=PARSED)
def test_usage_parsing(given, expected):
    assert client._usage(given) == expected


def sdk_model(monkeypatch, *responses):
    """deepseek_model over a real SDK client with an in-memory transport."""
    queue = list(responses)

    def respond(request):
        status, content = queue.pop(0)
        return httpx2.Response(
            status, content=content, headers={"content-type": "application/json"}
        )

    real = openai.OpenAI

    def build(**kwargs):
        kwargs["max_retries"] = 0
        transport = httpx2.MockTransport(respond)
        return real(**kwargs, http_client=httpx2.Client(transport=transport))

    monkeypatch.setattr(client, "OpenAI", build)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "fake-key")
    return deepseek_model()


def body(usage):
    data = {"choices": [{"message": {"content": "hello"}}]}
    if usage is not None:
        data["usage"] = usage
    return 200, json.dumps(data).encode()


def test_last_usage_follows_each_call(monkeypatch):
    usage = {
        "prompt_tokens": 20,
        "prompt_cache_hit_tokens": 15,
        "prompt_cache_miss_tokens": 5,
        "completion_tokens": 7,
    }
    model = sdk_model(
        monkeypatch,
        body(usage),
        body(None),
        body(usage),
        (500, b"{}"),
        body(usage),
        (200, b"not json"),
        body("nonsense"),
    )
    assert model.last_usage is None
    assert model([]) == "hello"
    assert model.last_usage == Usage(20, 15, 7)
    model([])
    assert model.last_usage == Usage()
    model([])
    with pytest.raises(openai.APIError):
        model([])
    assert model.last_usage is None
    model([])
    assert model([]) == ""
    assert model.last_usage is None
    assert model([]) == "hello"
    assert model.last_usage == Usage()


# --summary


def no_ids(output):
    assert re.findall(r"R\d{3}", output) == []


@pytest.mark.parametrize(
    "approach", ["baseline", "model", "graph", "match", "full", "both"]
)
def test_summary_prints_no_ids_or_content(dataset, use_model, capsys, approach):
    replies = {
        "baseline": (),
        "match": LIVE,
        "full": LIVE,
    }.get(approach, (EXTRACTED, EXTRACTED, REPLY_MARKER, REPLY_MARKER, EXTRACTED))
    use_model(replies)
    run(dataset, "--approach", approach, "--summary")
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert output.startswith("4 reports\n")
    no_ids(output)
    assert_no_content(output)
    assert "manual review reasons" not in output


def test_summary_keeps_the_totals(dataset, use_model, capsys):
    use_model()
    run(*full(dataset))
    plain = capsys.readouterr().out
    use_model()
    run(*full(dataset, "--summary"))
    summary = capsys.readouterr().out

    assert re.search(r"R\d{3}", plain)
    for name in ("baseline", "graph", "match"):
        stripped = []
        for line in section(plain, name):
            if line == "manual review reasons:":
                break
            stripped.append(re.sub(r"\s+(missed: )?R\d{3}(, R\d{3})*$", "", line))
        assert section(summary, name) == stripped


def test_summary_missed_lists_are_left_out(dataset):
    reports = load_labeled_reports(dataset)
    vague = [item.model_copy(update={"tags": ["vague_place"]}) for item in reports]
    table = evaluate.format_match_report(vague, {}, {}, summary=True)
    no_ids(table)


def bad_replay_line(report_id):
    return {
        "report_id": report_id,
        "model": MODEL,
        "messages_sha256": "0" * 64,
        "replies": [REPLY_MARKER],
    }


@pytest.mark.parametrize(
    "lines",
    [
        [],
        [bad_replay_line(f"R{n:03d}") for n in range(1, 5)],
        [bad_replay_line("R001"), bad_replay_line("R001")],
        [REPLY_MARKER],
    ],
    ids=["missing_ids", "changed_messages", "repeated_id", "malformed"],
)
@pytest.mark.parametrize("approach", ["model", "full"])
def test_summary_errors_have_no_ids_or_content(
    dataset, write_jsonl, use_model, capsys, approach, lines
):
    use_model(())
    replay = write_jsonl("replay.jsonl", *lines)
    message = run_fails(
        dataset, "--approach", approach, "--replay", replay, "--summary"
    )
    captured = capsys.readouterr()
    output = message + captured.out + captured.err
    no_ids(output)
    assert_no_content(output)


@pytest.mark.parametrize("kind", ["repeated", "unknown_original"])
def test_summary_masks_ids_in_loader_errors(make_item, write_jsonl, kind):
    first = make_item("R001")
    second = (
        make_item("R001")
        if kind == "repeated"
        else make_item("R002", duplicate_of="R777")
    )
    path = write_jsonl("data.jsonl", first, second)
    message = run_fails(path, "--approach", "baseline", "--summary")
    assert "line 2" in message
    assert "R***" in message
    no_ids(message)


@pytest.mark.parametrize("approach", ["model", "graph", "match", "full"])
def test_summary_unexpected_failure_shows_only_the_class(
    dataset, use_model, capsys, approach
):
    use_model((RuntimeError(f"R001 {REPORT_MARKER} {ERROR_MARKER}"),))
    message = run_fails(dataset, "--approach", approach, "--summary")
    captured = capsys.readouterr()
    assert message == "error: the run failed (RuntimeError)"
    no_ids(captured.out + captured.err)
    assert_no_content(captured.out + captured.err)


def test_without_summary_an_unexpected_failure_is_raised(dataset, use_model):
    use_model((RuntimeError("boom"),))
    with pytest.raises(RuntimeError):
        run(dataset, "--approach", "model")


# Replies about datasets outside the repo stay outside it

REPO_NAME = "m8-test-must-not-exist.jsonl"
SAVE_FLAGS = [
    ("model", "--save-replies"),
    ("graph", "--save-replies"),
    ("both", "--save-replies"),
    ("match", "--save-replies"),
    ("match", "--save-compare-replies"),
    ("full", "--save-replies"),
    ("full", "--save-compare-replies"),
]


class Built(Exception):
    """Raised where the model would be built, to show the guard let the run pass."""


@pytest.fixture
def built(monkeypatch):
    def build():
        raise Built

    monkeypatch.setattr(evaluate, "deepseek_model", build)


def inside_paths(tmp_path):
    target = ROOT / "evaluation" / "results" / REPO_NAME
    return {
        "absolute": (ROOT, str(ROOT / REPO_NAME)),
        "nested": (ROOT, str(target)),
        "relative": (ROOT, REPO_NAME),
        "from_a_subfolder": (ROOT / "tests", f"../{REPO_NAME}"),
        "relative_from_outside": (tmp_path, os.path.relpath(ROOT / REPO_NAME, tmp_path)),
        "other_case": (tmp_path, str(ROOT / REPO_NAME).swapcase()),
        "dots": (tmp_path, str(ROOT / "docs" / ".." / REPO_NAME)),
    }


@pytest.mark.usefixtures("real_root")
@pytest.mark.parametrize(("approach", "flag"), SAVE_FLAGS)
@pytest.mark.parametrize(
    "kind",
    [
        "absolute",
        "nested",
        "relative",
        "from_a_subfolder",
        "relative_from_outside",
        "other_case",
        "dots",
    ],
)
def test_saving_inside_the_repo_is_refused_before_the_model_is_built(
    dataset, tmp_path, monkeypatch, built, capsys, kind, approach, flag
):
    if kind == "other_case" and os.name != "nt":
        pytest.skip("paths are case-sensitive here")
    folder, path = inside_paths(tmp_path)[kind]
    monkeypatch.chdir(folder)
    message = run_fails(dataset, "--approach", approach, flag, path)
    assert "must be saved outside it" in message
    assert capsys.readouterr().out == ""  # refused before anything is loaded
    assert not (ROOT / REPO_NAME).exists()
    assert not (ROOT / "evaluation" / "results" / REPO_NAME).exists()


@pytest.mark.usefixtures("real_root")
@pytest.mark.parametrize("order", ["inside_first", "outside_first"])
def test_one_outside_dataset_is_enough_to_refuse(dataset, built, order):
    datasets = [DEV_FILES[0], dataset]
    if order == "outside_first":
        datasets.reverse()
    message = run_fails(*datasets, "--save-replies", ROOT / REPO_NAME)
    assert "must be saved outside it" in message


@pytest.mark.usefixtures("real_root")
def test_guard_also_applies_with_summary(dataset, built):
    message = run_fails(dataset, "--summary", "--save-replies", ROOT / REPO_NAME)
    assert "must be saved outside it" in message


@pytest.mark.usefixtures("real_root")
@pytest.mark.parametrize(
    ("data", "where"),
    [("outside", "outside"), ("inside", "outside"), ("inside", "inside")],
)
def test_allowed_save_paths_reach_the_model(
    dataset, tmp_path, built, data, where
):
    source = dataset if data == "outside" else DEV_FILES[0]
    target = (tmp_path if where == "outside" else ROOT) / REPO_NAME
    args = (source, "--approach", "model", "--save-replies", target)
    if data == "outside":  # forced summary mode shows only the class
        assert run_fails(*args) == "error: the run failed (Built)"
    else:
        with pytest.raises(Built):
            run(*args)
    assert not target.exists()


@pytest.mark.usefixtures("real_root")
def test_reading_replies_from_inside_the_repo_is_allowed(dataset):
    message = run_fails(
        dataset,
        "--approach",
        "model",
        "--replay",
        ROOT / "evaluation" / "results" / "m3_replies.jsonl",
    )
    assert "must be saved outside it" not in message
