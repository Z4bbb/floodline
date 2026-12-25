"""Checks on the development reports in data/reports (M1)."""

from pathlib import Path

import pytest

from floodline.schemas.report import (
    Hazard,
    Need,
    Urgency,
    load_labeled_reports,
)

FOLDER = Path(__file__).resolve().parents[1] / "data" / "reports"
FILES = [FOLDER / "dev_01.jsonl", FOLDER / "dev_02.jsonl"]


def number_range(first, last):
    return [f"R{number:03d}" for number in range(first, last + 1)]


@pytest.fixture(scope="module")
def reports():
    return load_labeled_reports(*FILES)


def rule_urgency(need, hazard, vulnerable):
    """The table in docs/urgency-rules.md; the first matching level wins."""
    if need in (Need.RESCUE, Need.MEDICAL) or (
        need == Need.EVACUATION and vulnerable
    ):
        return Urgency.CRITICAL
    if (
        need == Need.EVACUATION
        or hazard in (Hazard.LANDSLIDE, Hazard.ELECTRICAL, Hazard.STRUCTURAL)
        or (need == Need.SUPPLIES and vulnerable)
    ):
        return Urgency.HIGH
    if need == Need.SUPPLIES or hazard == Hazard.FLOOD:
        return Urgency.MEDIUM
    return Urgency.LOW


@pytest.mark.parametrize(
    ("need", "hazard", "vulnerable", "level"),
    [
        ("rescue", "none", False, "critical"),
        ("medical", "none", False, "critical"),
        ("evacuation", "none", True, "critical"),
        ("evacuation", "none", False, "high"),
        ("information", "landslide", False, "high"),
        ("information", "electrical", False, "high"),
        ("information", "structural", False, "high"),
        ("supplies", "none", True, "high"),
        ("supplies", "none", False, "medium"),
        ("information", "flood", True, "medium"),
        ("information", "other", True, "low"),
        ("none", "none", False, "low"),
    ],
)
def test_encoded_rule_table(need, hazard, vulnerable, level):
    groups = ["child"] if vulnerable else []
    assert rule_urgency(Need(need), Hazard(hazard), groups) == Urgency(level)


@pytest.mark.parametrize(
    ("path", "first", "last"), [(FILES[0], 1, 10), (FILES[1], 11, 30)]
)
def test_each_file_holds_its_ids(path, first, last):
    # dev_02 links back to dev_01, so it is read together with the file before it.
    paths = FILES[: FILES.index(path) + 1]
    loaded = load_labeled_reports(*paths)
    assert [item.report.id for item in loaded][first - 1 :] == number_range(
        first, last
    )


def test_thirty_reports_load(reports):
    assert [item.report.id for item in reports] == number_range(1, 30)


def test_received_at_is_increasing(reports):
    late = [
        current.report.id
        for previous, current in zip(reports, reports[1:])
        if current.report.received_at <= previous.report.received_at
    ]
    assert late == []


def test_place_text_is_part_of_the_report_text(reports):
    wrong = [
        item.report.id
        for item in reports
        if item.expected.fields.place_text is not None
        and item.expected.fields.place_text not in item.report.text
    ]
    assert wrong == []


def test_expected_urgency_follows_the_rules(reports):
    wrong = {}
    for item in reports:
        fields = item.expected.fields
        level = rule_urgency(fields.need, fields.hazard, fields.vulnerable)
        if level != item.expected.urgency:
            wrong[item.report.id] = (item.expected.urgency.value, level.value)
    assert wrong == {}, "id: (labeled, by the rules)"
