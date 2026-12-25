"""load_labeled_reports tests. All files are written to temporary folders."""

import json
import traceback

import pytest

from floodline.schemas.report import load_labeled_reports

BOM = b"\xef\xbb\xbf"
# A marker standing in for private report text; it must never reach an error.
SECRET = "zq-private-7731"


def ids(reports):
    return [item.report.id for item in reports]


def load_error(*paths):
    """Return the message and full printed traceback of a failed load."""
    with pytest.raises(ValueError) as caught:
        load_labeled_reports(*paths)
    printed = "".join(traceback.format_exception(caught.value))
    return str(caught.value), printed


def test_multiple_files_keep_the_given_order(make_item, write_jsonl):
    first = write_jsonl("a.jsonl", make_item("R005"), make_item("R002"))
    second = write_jsonl("b.jsonl", make_item("R001"))
    assert ids(load_labeled_reports(first, second)) == ["R005", "R002", "R001"]
    assert ids(load_labeled_reports(second, first)) == ["R001", "R005", "R002"]


def test_accepts_string_paths(make_item, write_jsonl):
    path = write_jsonl("a.jsonl", make_item())
    assert ids(load_labeled_reports(str(path))) == ["R001"]


def test_no_paths_and_empty_file(write_jsonl):
    assert load_labeled_reports() == []
    assert load_labeled_reports(write_jsonl("empty.jsonl")) == []


def test_blank_lines_are_skipped(make_item, write_jsonl):
    path = write_jsonl(
        "a.jsonl", "", make_item("R001"), "   ", "\t\r", make_item("R002"), ""
    )
    assert ids(load_labeled_reports(path)) == ["R001", "R002"]


def test_crlf_and_no_final_newline(make_item, tmp_path):
    path = tmp_path / "a.jsonl"
    lines = [json.dumps(make_item("R001")), json.dumps(make_item("R002"))]
    path.write_bytes("\r\n".join(lines).encode("utf-8"))
    assert ids(load_labeled_reports(path)) == ["R001", "R002"]


def test_non_ascii_text_is_read_as_utf8(make_item, write_jsonl):
    text = "Baha sa Sample \u00f1 \u2013 tabang"
    line = json.dumps(make_item(text=text), ensure_ascii=False)
    path = write_jsonl("a.jsonl", line)
    assert load_labeled_reports(path)[0].report.text == text


def test_bom_at_the_start_of_each_file(make_item, write_jsonl):
    first = write_jsonl("a.jsonl", BOM + json.dumps(make_item("R001")).encode())
    second = write_jsonl("b.jsonl", BOM + json.dumps(make_item("R002")).encode())
    assert ids(load_labeled_reports(first, second)) == ["R001", "R002"]


def test_file_with_only_a_bom(write_jsonl):
    assert load_labeled_reports(write_jsonl("a.jsonl", BOM)) == []


def test_missing_file(tmp_path):
    with pytest.raises(FileNotFoundError):
        load_labeled_reports(tmp_path / "nope.jsonl")


@pytest.mark.parametrize(
    "bad",
    [
        '{"report": ',
        "not json at all",
        "[]",
        "null",
        "{}",
    ],
)
def test_bad_json_names_file_and_line(make_item, write_jsonl, bad):
    good = write_jsonl("good.jsonl", make_item("R001"))
    path = write_jsonl("broken.jsonl", make_item("R002"), "", bad)
    message, _ = load_error(good, path)
    assert message.startswith(f"{path}, line 3: ")


@pytest.mark.parametrize("number", [1, 2])
def test_bad_utf8_names_file_and_line(make_item, write_jsonl, number):
    bad = SECRET.encode() + b" \xff\xfe"
    lines = [make_item("R001")] * (number - 1) + [bad]
    path = write_jsonl("latin.jsonl", *lines)
    message, printed = load_error(path)
    assert message == f"{path}, line {number}: not valid UTF-8"
    assert SECRET not in printed


def test_schema_error_names_the_field(make_item, write_jsonl):
    item = make_item()
    item["expected"]["fields"]["people"] = 0
    path = write_jsonl("a.jsonl", item)
    message, _ = load_error(path)
    assert message.startswith(f"{path}, line 1: expected.fields.people: ")


def test_repeated_id_within_a_file(make_item, write_jsonl):
    path = write_jsonl("a.jsonl", make_item("R001"), make_item("R001"))
    message, _ = load_error(path)
    assert message == f"{path}, line 2: repeated id R001"


def test_repeated_id_across_files(make_item, write_jsonl):
    first = write_jsonl("a.jsonl", make_item("R001"))
    second = write_jsonl("b.jsonl", make_item("R002"), make_item("R001"))
    message, _ = load_error(first, second)
    assert message == f"{second}, line 2: repeated id R001"


def test_same_file_given_twice(make_item, write_jsonl):
    path = write_jsonl("a.jsonl", make_item("R001"))
    message, _ = load_error(path, path)
    assert "repeated id R001" in message


def test_duplicate_of_earlier_report_across_files(make_item, write_jsonl):
    first = write_jsonl("a.jsonl", make_item("R001"))
    second = write_jsonl("b.jsonl", make_item("R002", duplicate_of="R001"))
    assert ids(load_labeled_reports(first, second)) == ["R001", "R002"]


def test_duplicate_of_pointing_forward(make_item, write_jsonl):
    path = write_jsonl(
        "a.jsonl", make_item("R001", duplicate_of="R002"), make_item("R002")
    )
    message, _ = load_error(path)
    assert message == f"{path}, line 1: duplicate_of R002 is not an earlier report"


def test_duplicate_of_in_a_later_file(make_item, write_jsonl):
    first = write_jsonl("a.jsonl", make_item("R001"))
    second = write_jsonl("b.jsonl", make_item("R002", duplicate_of="R001"))
    message, _ = load_error(second, first)
    assert message.startswith(f"{second}, line 1: duplicate_of R001")


def test_duplicate_of_missing_report(make_item, write_jsonl):
    path = write_jsonl(
        "a.jsonl", make_item("R001"), make_item("R002", duplicate_of="R999")
    )
    message, _ = load_error(path)
    assert message == f"{path}, line 2: duplicate_of R999 is not an earlier report"


def _wrong_value(*path):
    def change(item):
        target = item
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = SECRET

    return change


def _extra_key(*path):
    def change(item):
        target = item
        for key in path:
            target = target[key]
        target[SECRET] = SECRET

    return change


def _secret_list_item(item):
    item["expected"]["fields"]["vulnerable"] = [SECRET]


def _secret_tag(item):
    item["tags"] = [SECRET]


def _text_wrong_type(item):
    item["report"]["text"] = [SECRET]


def _fields_as_text(item):
    item["expected"]["fields"] = SECRET


LEAKS = {
    "language": _wrong_value("language"),
    "id": _wrong_value("report", "id"),
    "time": _wrong_value("report", "received_at"),
    "people": _wrong_value("expected", "fields", "people"),
    "hazard": _wrong_value("expected", "fields", "hazard"),
    "need": _wrong_value("expected", "fields", "need"),
    "urgency": _wrong_value("expected", "urgency"),
    "duplicate_of": _wrong_value("expected", "duplicate_of"),
    "list_item": _secret_list_item,
    "tag": _secret_tag,
    "text_type": _text_wrong_type,
    "object_type": _fields_as_text,
    "extra_top": _extra_key(),
    "extra_report": _extra_key("report"),
    "extra_expected": _extra_key("expected"),
    "extra_fields": _extra_key("expected", "fields"),
}


@pytest.mark.parametrize("case", LEAKS)
def test_schema_error_never_repeats_input(make_item, write_jsonl, case):
    item = make_item(text=f"Help {SECRET}")
    LEAKS[case](item)
    path = write_jsonl("a.jsonl", item)
    message, printed = load_error(path)
    assert message.startswith(f"{path}, line 1: ")
    assert SECRET not in message
    assert SECRET not in printed


@pytest.mark.parametrize(
    "line",
    [
        f'{{"report": {{"text": "{SECRET}"',
        f"{SECRET} is not JSON",
        f'"{SECRET}"',
        f'["{SECRET}"]',
    ],
)
def test_bad_json_error_never_repeats_input(write_jsonl, line):
    path = write_jsonl("a.jsonl", line)
    message, printed = load_error(path)
    assert SECRET not in message
    assert SECRET not in printed


@pytest.mark.parametrize("second", ["R001", "R002"])
def test_id_errors_never_repeat_text(make_item, write_jsonl, second):
    """Covers a repeated id (R001) and a missing duplicate_of target (R002)."""
    duplicate_of = None if second == "R001" else "R999"
    path = write_jsonl(
        "a.jsonl",
        make_item("R001"),
        make_item(second, duplicate_of=duplicate_of, text=f"Help {SECRET}"),
    )
    message, printed = load_error(path)
    assert SECRET not in message
    assert SECRET not in printed
