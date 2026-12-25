"""Check labelled reports against docs/labeling-guide.md.

    python evaluation/check_dataset.py PATH [PATH ...]

The paths are checked together, in the order given. Errors exit with 1, warnings
do not. A line the loader rejects stops the check, so later problems show up only
once it is fixed.

This is run on files that must stay private. The output holds only argument
positions ("file 1"), line numbers, report ids, counts, listed values and fixed
wording, never anything else read from a file. The files are only read.
"""

import argparse
import re
import sys
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass, field
from os import PathLike, fspath
from pathlib import Path
from typing import get_args

from floodline.matching.barangays import normalize
from floodline.priority import prioritize
from floodline.schemas.report import (
    LabeledReport,
    Language,
    Tag,
    Urgency,
    load_labeled_reports,
)

# Running this file as a script puts only its own folder on the path
if not __package__:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluation.listed import listed_code  # noqa: E402

_EMAIL = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")
# Year first, or year last with slashes. These are not phone numbers.
_DATE = re.compile(
    r"(?<!\d)(?:20\d\d([-/])(?:0?[1-9]|1[0-2])\1(?:0?[1-9]|[12]\d|3[01])"
    r"|(?:0?[1-9]|[12]\d|3[01])/(?:0?[1-9]|[12]\d|3[01])/20\d\d)(?!\d)"
)
# Seven or more digits, allowing the spaces and marks phone numbers are typed with
_PHONE = re.compile(r"\d(?:[\s().]{0,2}(?:[-/][\s().]{0,2})?\d){6,}")


@dataclass
class DatasetCheck:
    """The problems found and the mix of reports.

    mix is empty if the files could not be loaded. same_barangay lists the
    reports of a new incident in a barangay that an earlier incident is in.
    """

    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    total: int = 0
    mix: dict[str, dict[str, int]] = field(default_factory=dict)
    same_barangay: list[str] = field(default_factory=list)


def _load_problem(error: ValueError, paths: Sequence[str]) -> str:
    """Restate a loader error with the file's position in place of its path.

    The rest of the loader's message never repeats input, apart from report ids.
    """
    message = str(error)
    for number, path in enumerate(paths, start=1):
        prefix = f"{path}, line "
        if message.startswith(prefix):
            return f"file {number}, line {message.removeprefix(prefix)}"
    return "a file was rejected by the loader"


def _line_numbers(path: str) -> list[int]:
    """The line number of each report in a file the loader has accepted."""
    with open(path, "rb") as file:
        return [
            number
            for number, raw in enumerate(file, start=1)
            if raw.decode("utf-8-sig" if number == 1 else "utf-8").strip()
        ]


def _resolves(barangay: str, city: str) -> bool:
    """Whether the expected answer names exactly one listed barangay."""
    return listed_code(barangay, city) is not None


def _place(item: LabeledReport) -> str | None:
    """The expected barangay's code, so that two names for it compare equal."""
    expected = item.expected
    if expected.barangay is None:
        return None
    # An unlisted place is already an error, and is compared as written
    return listed_code(expected.barangay, expected.city) or (
        f"{normalize(expected.barangay)}, {normalize(expected.city)}"
    )


def check_dataset(paths: Sequence[str | PathLike[str]]) -> DatasetCheck:
    """Check the files together, in the order given."""
    paths = [fspath(path) for path in paths]
    result = DatasetCheck()
    try:
        reports = load_labeled_reports(*paths)
    except OSError:
        result.errors.append("a file cannot be opened or read")
        return result
    except ValueError as error:
        result.errors.append(_load_problem(error, paths))
        return result

    places = [
        f"file {number}, line {line}"
        for number, path in enumerate(paths, start=1)
        for line in _line_numbers(path)
    ]
    previous = None
    by_id: dict[str, LabeledReport] = {}
    incidents: set[str] = set()
    for item, place in zip(reports, places, strict=True):
        report, expected = item.report, item.expected
        at = f"{place}, {report.id}"

        if previous is not None and report.received_at <= previous:
            result.errors.append(
                f"{at}: received_at is not later than the report before it"
            )
        previous = report.received_at

        if expected.barangay is not None and not _resolves(
            expected.barangay, expected.city
        ):
            result.errors.append(
                f"{at}: barangay and city do not match exactly one listed barangay"
            )

        level = prioritize(expected.fields).level
        if expected.urgency != level:
            result.errors.append(
                f"{at}: urgency is {expected.urgency.value}, "
                f"but the rules give {level.value}"
            )

        if _EMAIL.search(report.text):
            result.errors.append(f"{at}: text has what looks like an email address")
        # A letter stands in for each date, so digits around it do not join up
        if _PHONE.search(_DATE.sub("x", report.text)):
            result.errors.append(f"{at}: text has what looks like a phone number")

        place_text = expected.fields.place_text
        if place_text and place_text.casefold() not in report.text.casefold():
            result.warnings.append(f"{at}: place_text is not found in the text")

        original = expected.duplicate_of
        if original is not None:
            if _place(item) != _place(by_id[original]):
                result.warnings.append(
                    f"{at}: duplicate_of {original} has a different expected barangay"
                )
        elif (where := _place(item)) is not None:
            if where in incidents:
                result.same_barangay.append(report.id)
            incidents.add(where)
        by_id[report.id] = item

    tags = Counter(tag for item in reports for tag in set(item.tags))
    languages = Counter(item.language for item in reports)
    levels = Counter(item.expected.urgency for item in reports)
    result.total = len(reports)
    result.mix = {
        "language": {value.value: languages[value] for value in Language},
        "tag": {value: tags[value] for value in get_args(Tag)},
        "urgency": {value.value: levels[value] for value in Urgency},
    }
    return result


def format_check(result: DatasetCheck) -> str:
    """Build the plain-text output."""
    lines = [f"error: {problem}" for problem in result.errors]
    lines += [f"warning: {problem}" for problem in result.warnings]
    if result.mix:
        lines.append(f"{result.total} reports")
        for name, counts in result.mix.items():
            listed = ", ".join(f"{value} {count}" for value, count in counts.items())
            lines.append(f"{name}: {listed}")
        ids = result.same_barangay
        lines.append(
            f"different incident in an earlier report's barangay: {len(ids)}"
            + (f"  {', '.join(ids)}" if ids else "")
        )
    lines.append(f"{len(result.errors)} errors, {len(result.warnings)} warnings")
    return "\n".join(lines)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Check labelled report files.")
    parser.add_argument("paths", nargs="+", help="labelled JSON Lines files")
    args = parser.parse_args(argv)
    try:
        result = check_dataset(args.paths)
    except Exception as error:
        # A traceback or message could quote the file, so only the class is shown
        sys.exit(f"error: the check failed ({type(error).__name__})")
    print(format_check(result))
    if result.errors:
        sys.exit(1)


if __name__ == "__main__":
    main()
