"""evaluation/check_dataset.py and docs/labeling-guide.md (M8).

All report content here is fictional. Files are written to temporary folders.
The markers stand for private content: none may ever reach the output.
"""

import csv
import json
import os
import re
import socket
import subprocess
import sys
from pathlib import Path

import pytest

from evaluation import check_dataset as checker
from evaluation.check_dataset import check_dataset, format_check
from floodline.schemas.report import (
    Hazard,
    Language,
    Need,
    Urgency,
    VulnerableGroup,
)

ROOT = Path(__file__).resolve().parents[1]
GUIDE = ROOT / "docs" / "labeling-guide.md"

TEXT_MARKER = "TEXTMARKER"
PLACE_MARKER = "PLACEMARKER"
OTHER_MARKER = "OTHERMARKER"
PATH_MARKER = "PATHMARKER"
MARKERS = (TEXT_MARKER, PLACE_MARKER, OTHER_MARKER, PATH_MARKER)


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("a test tried to reach the network")

    monkeypatch.setattr(socket.socket, "connect", forbidden)


@pytest.fixture
def good(make_item):
    """Build a report with no problems. Every string value carries a marker."""

    def build(number=1, *, barangay="Apas", city="Cebu City", duplicate_of=None, **kw):
        item = make_item(
            f"R{number:03d}",
            duplicate_of=duplicate_of,
            text=f"Flood at {PLACE_MARKER} Road. {TEXT_MARKER}",
        )
        item["report"]["received_at"] = f"2026-01-01T{number:02d}:00:00+08:00"
        item["expected"]["fields"]["place_text"] = f"{PLACE_MARKER} Road"
        item["expected"]["barangay"] = barangay
        item["expected"]["city"] = city
        return item

    return build


@pytest.fixture
def save(write_jsonl):
    """Write a dataset to a path that also holds a marker."""

    def write(*lines, name="data"):
        return write_jsonl(f"{PATH_MARKER}-{name}.jsonl", *lines)

    return write


def run(capsys, *paths):
    """Run main. Return the exit code and everything it showed."""
    code = 0
    message = ""
    try:
        checker.main([str(path) for path in paths])
    except SystemExit as exit_:
        if isinstance(exit_.code, int):
            code = exit_.code
        else:
            code, message = 1, str(exit_.code)
    captured = capsys.readouterr()
    return code, captured.out + captured.err + message


def assert_private(output):
    for marker in MARKERS:
        assert marker.casefold() not in output.casefold()


def test_clean_file_exits_0_and_shows_the_mix(good, save, capsys):
    second = good(2, barangay="Lahug")
    second["language"] = "ceb"
    second["tags"] = ["prank", "prank"]
    path = save(good(1), second)
    result = check_dataset([path])
    assert (result.errors, result.warnings, result.total) == ([], [], 2)
    assert result.mix == {
        "language": {"ceb": 1, "tl": 0, "en": 1, "mixed": 0},
        "tag": {"duplicate": 0, "prank": 1, "vague_place": 0, "injection": 0},
        "urgency": {"critical": 2, "high": 0, "medium": 0, "low": 0},
    }
    code, output = run(capsys, path)
    assert code == 0
    assert "2 reports" in output
    assert output.rstrip().endswith("0 errors, 0 warnings")
    assert_private(output)


def set_value(*keys, value):
    def change(item):
        target = item
        for key in keys[:-1]:
            target = target[key]
        target[keys[-1]] = value

    return change


NOT_LISTED = "barangay and city do not match exactly one listed barangay"
EMAIL = "text has what looks like an email address"
PHONE = "text has what looks like a phone number"
LATE = "received_at is not later than the report before it"


def text(extra):
    return set_value(
        "report", "text", value=f"{PLACE_MARKER} Road {TEXT_MARKER} {extra}"
    )


ERRORS = {
    "same_time": (
        set_value("report", "received_at", value="2026-01-01T01:00:00+08:00"),
        LATE,
    ),
    "earlier": (
        set_value("report", "received_at", value="2025-12-31T23:00:00+08:00"),
        LATE,
    ),
    "same_instant_other_zone": (
        set_value("report", "received_at", value="2025-12-31T17:00:00+00:00"),
        LATE,
    ),
    "unknown_barangay": (
        set_value("expected", "barangay", value=OTHER_MARKER),
        NOT_LISTED,
    ),
    "unknown_city": (set_value("expected", "city", value=OTHER_MARKER), NOT_LISTED),
    "wrong_city": (set_value("expected", "city", value="Mandaue City"), NOT_LISTED),
    "city_short_name": (set_value("expected", "city", value="Cebu"), NOT_LISTED),
    "extra_words": (
        set_value("expected", "barangay", value=f"Apas near {OTHER_MARKER}"),
        NOT_LISTED,
    ),
    "two_barangays": (
        set_value("expected", "barangay", value="Apas Lahug"),
        NOT_LISTED,
    ),
    "punctuation_only": (set_value("expected", "barangay", value="!!"), NOT_LISTED),
    "urgency": (
        set_value("expected", "urgency", value="low"),
        "urgency is low, but the rules give critical",
    ),
    "email": (text("juan.sample@example.invalid"), EMAIL),
    "phone_plain": (text("0000000"), PHONE),
    "phone_spaced": (text("0000 000 0000"), PHONE),
    "phone_dashed": (text("000-000-0000"), PHONE),
    "phone_international": (text("+00 (000) 000.0000"), PHONE),
    "phone_spaced_dashes": (text("0000 - 000 - 0000"), PHONE),
    "phone_slashed": (text("0000/000/0000"), PHONE),
}


@pytest.mark.parametrize(("change", "problem"), ERRORS.values(), ids=ERRORS)
def test_each_error_exits_1_and_shows_no_content(
    good, save, capsys, change, problem
):
    second = good(2)
    change(second)
    path = save(good(1), second)
    assert check_dataset([path]).errors == [f"file 1, line 2, R002: {problem}"]
    code, output = run(capsys, path)
    assert code == 1
    assert f"error: file 1, line 2, R002: {problem}" in output.splitlines()
    assert "2 reports" in output
    assert "1 errors, 0 warnings" in output
    assert_private(output)
    for private in ("example.invalid", "0000", "000-000"):
        assert private not in output


@pytest.mark.parametrize(
    "extra",
    [
        "123456",
        "12 people, 3 children, 45 cm",
        "name@nowhere",
        "@ the gym. ok",
        "2026 at 12",
        "on 2026-12-25",
        "on 12/25/2026",
    ],
)
def test_ordinary_numbers_and_marks_are_not_flagged(good, save, extra):
    item = good(1)
    text(extra)(item)
    assert check_dataset([save(item)]).errors == []


def test_place_text_missing_from_text_is_a_warning(good, save, capsys):
    item = good(1)
    item["expected"]["fields"]["place_text"] = f"{OTHER_MARKER} Street"
    path = save(item)
    code, output = run(capsys, path)
    assert code == 0
    assert "warning: file 1, line 1, R001: place_text is not found in the text" in (
        output.splitlines()
    )
    assert "0 errors, 1 warnings" in output
    assert_private(output)


@pytest.mark.parametrize("place_text", [f"{PLACE_MARKER.lower()} ROAD", None])
def test_place_text_ignores_case_and_may_be_null(good, save, place_text):
    item = good(1)
    item["expected"]["fields"]["place_text"] = place_text
    assert check_dataset([save(item)]).warnings == []


@pytest.mark.parametrize(
    ("barangay", "city"),
    [("Lahug", "Cebu City"), (None, None)],
    ids=["other", "null"],
)
def test_duplicate_in_another_barangay_is_a_warning(
    good, save, capsys, barangay, city
):
    path = save(
        good(1), good(2, duplicate_of="R001", barangay=barangay, city=city)
    )
    code, output = run(capsys, path)
    assert code == 0
    assert (
        "warning: file 1, line 2, R002: duplicate_of R001 has a different expected "
        "barangay"
    ) in output.splitlines()
    assert_private(output)


def test_duplicates_that_agree_are_not_warned_about(good, save):
    path = save(
        good(1),
        good(2, duplicate_of="R001", barangay="APAS", city="cebu city"),
        good(3, barangay=None, city=None),
        good(4, barangay=None, city=None, duplicate_of="R003"),
    )
    result = check_dataset([path])
    assert (result.errors, result.warnings, result.same_barangay) == ([], [], [])


def test_alias_and_listed_name_are_the_same_barangay(good, save):
    """Kamputhaw is in aliases.csv as another name of a Cebu City barangay."""
    with open(ROOT / "data" / "barangays" / "aliases.csv", encoding="utf-8-sig") as f:
        code = next(r["code"] for r in csv.DictReader(f) if r["alias"] == "Kamputhaw")
    with open(
        ROOT / "data" / "barangays" / "metro_cebu.csv", encoding="utf-8-sig"
    ) as f:
        listed = next(r["barangay"] for r in csv.DictReader(f) if r["code"] == code)
    name = re.sub(r"\s*\(.*\)$", "", listed)
    path = save(
        good(1, barangay=name),
        good(2, barangay="Kamputhaw", duplicate_of="R001"),
    )
    result = check_dataset([path])
    assert result.errors == []
    assert result.warnings == []


def test_every_listed_barangay_and_city_is_accepted(good, save):
    """The guide says both values come from data/barangays/metro_cebu.csv."""
    with open(
        ROOT / "data" / "barangays" / "metro_cebu.csv", encoding="utf-8-sig"
    ) as f:
        rows = list(csv.DictReader(f))
    refused = [
        f"{row['barangay']} | {row['city']}"
        for row in rows
        if not checker._resolves(row["barangay"], row["city"])
    ]
    assert rows
    assert refused == []


def test_different_incident_in_an_earlier_barangay_is_listed(good, save, capsys):
    path = save(
        good(1),
        good(2, duplicate_of="R001"),
        good(3, barangay="apas"),
        good(4, barangay="Lahug"),
        good(5),
    )
    assert check_dataset([path]).same_barangay == ["R003", "R005"]
    code, output = run(capsys, path)
    assert code == 0
    assert "different incident in an earlier report's barangay: 2  R003, R005" in (
        output.splitlines()
    )


def test_line_numbers_count_blank_lines_in_each_file(good, save):
    first = save(b"\xef\xbb\xbf" + json.dumps(good(1)).encode(), name="one")
    late = good(2)
    late["expected"]["urgency"] = "low"
    second = save("", "   ", late, name="two")
    result = check_dataset([first, second])
    assert result.errors == [
        "file 2, line 3, R002: urgency is low, but the rules give critical"
    ]


def test_files_are_checked_together_in_order(good, save):
    first = save(good(2), name="one")
    second = save(good(1), name="two")
    assert check_dataset([first, second]).errors == [
        f"file 2, line 1, R001: {LATE}"
    ]
    assert check_dataset([second, first]).errors == []


def test_all_problems_in_one_report_are_listed(good, save, capsys):
    item = good(1)
    text("a.b@example.invalid 0000000")(item)
    item["expected"]["urgency"] = "low"
    item["expected"]["barangay"] = OTHER_MARKER
    item["expected"]["fields"]["place_text"] = OTHER_MARKER
    code, output = run(capsys, save(item))
    assert code == 1
    assert "4 errors, 1 warnings" in output
    assert_private(output)


def bad_value(*keys):
    def build(item):
        set_value(*keys, value=OTHER_MARKER)(item)
        return item

    return build


def extra_key(*keys):
    def build(item):
        target = item
        for key in keys:
            target = target[key]
        target[OTHER_MARKER] = TEXT_MARKER
        return item

    return build


def missing(item):
    del item["expected"]
    return item


LOAD_FAILURES = {
    "not_json": lambda item: f"{TEXT_MARKER} not json",
    "truncated": lambda item: json.dumps(item)[:-5],
    "list": lambda item: json.dumps([TEXT_MARKER]),
    "not_utf8": lambda item: b"\xff" + TEXT_MARKER.encode(),
    "missing_key": missing,
    "extra_top": extra_key(),
    "extra_in_report": extra_key("report"),
    "extra_in_fields": extra_key("expected", "fields"),
    "id": bad_value("report", "id"),
    "received_at": bad_value("report", "received_at"),
    "language": bad_value("language"),
    "tags": bad_value("tags"),
    "place_text": set_value("expected", "fields", "place_text", value=[PLACE_MARKER]),
    "people": bad_value("expected", "fields", "people"),
    "vulnerable": bad_value("expected", "fields", "vulnerable"),
    "hazard": bad_value("expected", "fields", "hazard"),
    "need": bad_value("expected", "fields", "need"),
    "urgency": bad_value("expected", "urgency"),
    "duplicate_of": bad_value("expected", "duplicate_of"),
    "tag_without_original": set_value("tags", value=["duplicate"]),
}


@pytest.mark.parametrize("build", LOAD_FAILURES.values(), ids=LOAD_FAILURES)
def test_a_line_the_loader_rejects(good, save, capsys, build):
    item = good(2)
    line = build(item)
    path = save(good(1), item if line is None else line)
    result = check_dataset([path])
    assert len(result.errors) == 1
    assert result.errors[0].startswith("file 1, line 2: ")
    assert result.mix == {}
    code, output = run(capsys, path)
    assert code == 1
    assert "1 errors, 0 warnings" in output
    assert " reports\n" not in output
    assert_private(output)


def test_repeated_id_and_unknown_original_show_only_ids(good, save, capsys):
    repeated = save(good(1), good(1))
    assert check_dataset([repeated]).errors == ["file 1, line 2: repeated id R001"]
    later = save(good(1), good(2, duplicate_of="R009"), name="later")
    assert check_dataset([repeated.parent / later.name]).errors == [
        "file 1, line 2: duplicate_of R009 is not an earlier report"
    ]


def test_load_failure_in_the_second_file(good, save, capsys):
    first = save(good(1), name="one")
    second = save(TEXT_MARKER, name="two")
    code, output = run(capsys, first, second)
    assert code == 1
    assert "error: file 2, line 1: " in output
    assert_private(output)


@pytest.mark.parametrize("kind", ["missing", "folder"])
def test_unreadable_path(tmp_path, capsys, kind):
    path = tmp_path / f"{PATH_MARKER}.jsonl"
    if kind == "folder":
        path.mkdir()
    code, output = run(capsys, path)
    assert code == 1
    assert "error: a file cannot be opened or read" in output
    assert_private(output)


def test_unexpected_failure_shows_only_the_class(good, save, capsys, monkeypatch):
    def fail(*args):
        raise RuntimeError(f"{TEXT_MARKER} {PLACE_MARKER}")

    monkeypatch.setattr(checker, "prioritize", fail)
    code, output = run(capsys, save(good(1)))
    assert code == 1
    assert output == "error: the check failed (RuntimeError)"


def test_empty_file(save, capsys):
    code, output = run(capsys, save())
    assert code == 0
    assert "0 reports" in output


def test_no_arguments_is_a_usage_error(capsys):
    code, _ = run(capsys)
    assert code == 2


def test_files_are_not_changed(good, save):
    path = save(good(1))
    before = path.read_bytes()
    check_dataset([path])
    assert path.read_bytes() == before
    assert os.listdir(path.parent) == [path.name]


@pytest.mark.parametrize("broken", [False, True], ids=["clean", "error"])
def test_command_line_exit_codes(good, save, broken):
    item = good(1)
    if broken:
        item["expected"]["urgency"] = "low"
    path = save(item)
    done = subprocess.run(
        [
            sys.executable,
            "-B",
            str(ROOT / "evaluation" / "check_dataset.py"),
            str(path),
        ],
        cwd=path.parent,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == int(broken), done.stderr
    assert_private(done.stdout + done.stderr)


def test_format_of_a_failed_load_has_no_mix(tmp_path):
    output = format_check(check_dataset([tmp_path / "absent.jsonl"]))
    assert output.splitlines() == [
        "error: a file cannot be opened or read",
        "1 errors, 0 warnings",
    ]


# The labelling guide


def guide_example():
    blocks = re.findall(r"```json\n(.*?)```", GUIDE.read_text("utf-8"), re.DOTALL)
    assert len(blocks) == 1
    return json.loads(blocks[0])


def test_guide_example_passes_the_check(write_jsonl):
    result = check_dataset([write_jsonl("example.jsonl", guide_example())])
    assert (result.errors, result.warnings, result.total) == ([], [], 1)


@pytest.mark.parametrize(
    ("key", "enum"),
    [
        ("language", Language),
        ("vulnerable", VulnerableGroup),
        ("hazard", Hazard),
        ("need", Need),
        ("urgency", Urgency),
    ],
)
def test_guide_lists_the_allowed_values(key, enum):
    rows = [
        line
        for line in GUIDE.read_text("utf-8").splitlines()
        if line.startswith(f"| `{key}` |")
    ]
    assert len(rows) == 1
    assert set(re.findall(r"`([a-z_]+)`", rows[0])) - {key} == {
        value.value for value in enum
    }
