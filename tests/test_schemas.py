"""Report schema tests."""

import json
from datetime import date, datetime, timedelta, timezone

import pytest
from pydantic import ValidationError

from floodline.schemas.report import (
    ExtractedFields,
    Hazard,
    LabeledReport,
    Language,
    Need,
    Report,
    Urgency,
    VulnerableGroup,
)

NESTED = [(), ("report",), ("expected",), ("expected", "fields")]


def parse(item):
    # JSON mode, as the loader does it.
    return LabeledReport.model_validate_json(json.dumps(item))


def at(item, path):
    for key in path:
        item = item[key]
    return item


def put(item, path, value):
    at(item, path[:-1])[path[-1]] = value
    return item


@pytest.mark.parametrize(
    ("enum", "values"),
    [
        (Language, ["ceb", "tl", "en", "mixed"]),
        (Hazard, ["flood", "landslide", "electrical", "structural", "other", "none"]),
        (Need, ["rescue", "medical", "evacuation", "supplies", "information", "none"]),
        (
            VulnerableGroup,
            ["child", "elderly", "pregnant", "disabled", "sick_or_injured"],
        ),
        (Urgency, ["critical", "high", "medium", "low"]),
    ],
)
def test_enum_values(enum, values):
    assert [member.value for member in enum] == values


def test_valid_item_parses(make_item):
    report = parse(make_item())
    assert report.report.id == "R001"
    assert report.report.received_at.utcoffset() is not None
    assert report.expected.fields.vulnerable == [VulnerableGroup.CHILD]


@pytest.mark.parametrize(
    "path",
    [
        ("language",),
        ("expected", "urgency"),
        ("expected", "fields", "hazard"),
        ("expected", "fields", "need"),
    ],
)
@pytest.mark.parametrize("value", ["unknown", "", "FLOOD", None, 1])
def test_bad_enum_value_rejected(make_item, path, value):
    with pytest.raises(ValidationError):
        parse(put(make_item(), path, value))


def test_unknown_vulnerable_value_rejected(make_item):
    with pytest.raises(ValidationError):
        parse(put(make_item(), ("expected", "fields", "vulnerable"), ["pet"]))


@pytest.mark.parametrize("path", NESTED)
def test_extra_field_rejected(make_item, path):
    item = make_item()
    at(item, path)["surprise"] = 1
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        parse(item)


@pytest.mark.parametrize(
    "path",
    [
        ("report",),
        ("language",),
        ("expected",),
        ("report", "id"),
        ("report", "received_at"),
        ("report", "text"),
        ("expected", "fields"),
        ("expected", "barangay"),
        ("expected", "city"),
        ("expected", "urgency"),
        ("expected", "duplicate_of"),
        ("expected", "fields", "place_text"),
        ("expected", "fields", "people"),
        ("expected", "fields", "vulnerable"),
        ("expected", "fields", "hazard"),
        ("expected", "fields", "need"),
    ],
)
def test_required_key(make_item, path):
    item = make_item()
    del at(item, path[:-1])[path[-1]]
    with pytest.raises(ValidationError, match="Field required"):
        parse(item)


def test_tags_default_to_empty(make_item):
    item = make_item()
    del item["tags"]
    assert parse(item).tags == []


def validate_python(model, data):
    return model.model_validate(data)


def validate_json(model, data):
    return model.model_validate_json(json.dumps(data))


BOTH_MODES = [validate_python, validate_json]


@pytest.mark.parametrize("validate", BOTH_MODES)
def test_missing_vulnerable_rejected(make_item, validate):
    fields = make_item()["expected"]["fields"]
    del fields["vulnerable"]
    with pytest.raises(ValidationError) as caught:
        validate(ExtractedFields, fields)
    assert [(e["type"], e["loc"]) for e in caught.value.errors()] == [
        ("missing", ("vulnerable",))
    ]


@pytest.mark.parametrize("validate", BOTH_MODES)
def test_empty_vulnerable_accepted(make_item, validate):
    fields = make_item()["expected"]["fields"]
    fields["vulnerable"] = []
    assert validate(ExtractedFields, fields).vulnerable == []


@pytest.mark.parametrize("path", [("tags",), ("expected", "fields", "vulnerable")])
def test_null_list_rejected(make_item, path):
    with pytest.raises(ValidationError):
        parse(put(make_item(), path, None))


def test_nullable_fields_accept_null(make_item):
    item = make_item()
    item["expected"]["fields"].update(place_text=None, people=None)
    item["expected"].update(barangay=None, city=None)
    report = parse(item)
    assert report.expected.fields.people is None
    assert report.expected.barangay is None


@pytest.mark.parametrize(
    "path",
    [
        ("report", "text"),
        ("expected", "fields", "place_text"),
        ("expected", "barangay"),
        ("expected", "city"),
    ],
)
@pytest.mark.parametrize("value", ["", "   ", "\t\r\n", "\u00a0\u3000"])
def test_blank_string_rejected(make_item, path, value):
    with pytest.raises(ValidationError):
        parse(put(make_item(), path, value))


def test_text_cannot_be_null(make_item):
    with pytest.raises(ValidationError):
        parse(put(make_item(), ("report", "text"), None))


@pytest.mark.parametrize("value", [1, 40, None])
def test_people_accepted(make_item, value):
    report = parse(put(make_item(), ("expected", "fields", "people"), value))
    assert report.expected.fields.people == value


@pytest.mark.parametrize("value", [0, -1, "3", True, False, 3.0, 2.5, []])
def test_people_rejected(make_item, value):
    with pytest.raises(ValidationError):
        parse(put(make_item(), ("expected", "fields", "people"), value))


def test_repeated_vulnerable_rejected(make_item):
    path = ("expected", "fields", "vulnerable")
    with pytest.raises(ValidationError, match="must not repeat"):
        parse(put(make_item(), path, ["child", "elderly", "child"]))


@pytest.mark.parametrize(
    "value",
    ["", "R1", "R01", "R0001", "r001", "X001", "R00A", " R001", "R001 ",
     "R001\n", "R\u0660\u0660\u0661", 1, None],
)
@pytest.mark.parametrize("path", [("report", "id"), ("expected", "duplicate_of")])
def test_bad_id_rejected(make_item, path, value):
    # A null duplicate_of also fails here, because the item keeps its duplicate tag.
    item = make_item("R002", duplicate_of="R001")
    with pytest.raises(ValidationError):
        parse(put(item, path, value))


@pytest.mark.parametrize(
    "value", ["2026-01-01T08:00:00", "2026-01-01", "yesterday", "", None]
)
def test_bad_received_at_rejected(make_item, value):
    with pytest.raises(ValidationError):
        parse(put(make_item(), ("report", "received_at"), value))


def report_with(received_at):
    return {"id": "R001", "received_at": received_at, "text": "Flood at Sample Street."}


def assert_received_at_rejected(validate, value):
    with pytest.raises(ValidationError) as caught:
        validate(Report, report_with(value))
    assert [e["loc"] for e in caught.value.errors()] == [("received_at",)]


# Values that JSON can express, so both modes must reject them.
BAD_JSON_TIMES = [
    1,
    1.5,
    1760000000,
    "1",
    "-1",
    "1760000000",
    "2026-01-01T08:00:00",
    "2026-01-01",
]


@pytest.mark.parametrize("value", BAD_JSON_TIMES)
@pytest.mark.parametrize("validate", BOTH_MODES)
def test_received_at_non_iso_or_naive_rejected(validate, value):
    assert_received_at_rejected(validate, value)


@pytest.mark.parametrize(
    "value",
    [
        b"1",
        b"1760000000",
        b"2026-01-01T08:00:00+08:00",
        datetime(2026, 1, 1, 8, 0),
        date(2026, 1, 1),
    ],
    ids=["bytes-1", "bytes-unix", "bytes-iso", "naive-datetime", "date"],
)
def test_received_at_python_only_values_rejected(value):
    assert_received_at_rejected(validate_python, value)


@pytest.mark.parametrize(
    ("value", "hours"),
    [("2026-01-01T08:00:00+08:00", 8), ("2026-01-01T00:00:00Z", 0)],
)
@pytest.mark.parametrize("validate", BOTH_MODES)
def test_received_at_iso_string_accepted(validate, value, hours):
    received = validate(Report, report_with(value)).received_at
    assert received.utcoffset() == timedelta(hours=hours)
    assert received == datetime(2026, 1, 1, tzinfo=timezone.utc)


def test_received_at_aware_datetime_accepted():
    value = datetime(2026, 1, 1, 8, 0, tzinfo=timezone(timedelta(hours=8)))
    received = Report.model_validate(report_with(value)).received_at
    assert received == value
    assert received.utcoffset() == timedelta(hours=8)


@pytest.mark.parametrize("value", ["urgent", "Duplicate", "", None])
def test_unknown_tag_rejected(make_item, value):
    with pytest.raises(ValidationError):
        parse(put(make_item(), ("tags",), [value]))


@pytest.mark.parametrize("tag", ["prank", "vague_place", "injection"])
def test_known_tags_accepted(make_item, tag):
    assert parse(put(make_item(), ("tags",), [tag])).tags == [tag]


@pytest.mark.parametrize("key", ["barangay", "city"])
def test_barangay_and_city_go_together(make_item, key):
    with pytest.raises(ValidationError, match="both set or both null"):
        parse(put(make_item(), ("expected", key), None))


def test_duplicate_tag_with_duplicate_of_accepted(make_item):
    report = parse(make_item("R002", duplicate_of="R001"))
    assert report.expected.duplicate_of == "R001"


def test_duplicate_tag_without_duplicate_of_rejected(make_item):
    with pytest.raises(ValidationError, match="must go together"):
        parse(put(make_item(), ("tags",), ["duplicate"]))


def test_duplicate_of_without_tag_rejected(make_item):
    item = make_item("R002", duplicate_of="R001")
    item["tags"] = []
    with pytest.raises(ValidationError, match="must go together"):
        parse(item)


def test_self_duplicate_rejected(make_item):
    with pytest.raises(ValidationError, match="own id"):
        parse(make_item("R001", duplicate_of="R001"))
