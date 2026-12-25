"""Shared schemas for flood reports and their labeled answers."""

import re
from datetime import datetime
from enum import StrEnum
from os import PathLike
from typing import Annotated, Literal, Self

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    field_validator,
    model_validator,
)


class Language(StrEnum):
    CEB = "ceb"
    TL = "tl"
    EN = "en"
    MIXED = "mixed"


class Hazard(StrEnum):
    FLOOD = "flood"
    LANDSLIDE = "landslide"
    ELECTRICAL = "electrical"
    STRUCTURAL = "structural"
    OTHER = "other"
    NONE = "none"


class Need(StrEnum):
    RESCUE = "rescue"
    MEDICAL = "medical"
    EVACUATION = "evacuation"
    SUPPLIES = "supplies"
    INFORMATION = "information"
    NONE = "none"


class VulnerableGroup(StrEnum):
    CHILD = "child"
    ELDERLY = "elderly"
    PREGNANT = "pregnant"
    DISABLED = "disabled"
    SICK_OR_INJURED = "sick_or_injured"


class Urgency(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


NonBlankStr = Annotated[str, StringConstraints(pattern=r"\S")]
ReportId = Annotated[str, StringConstraints(pattern=r"^R[0-9]{3}$")]
Tag = Literal["duplicate", "prank", "vague_place", "injection"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class ExtractedFields(_Model):
    """What AI intake returns for one report."""

    place_text: NonBlankStr | None
    people: Annotated[int, Field(ge=1, strict=True)] | None
    vulnerable: list[VulnerableGroup]
    hazard: Hazard
    need: Need

    @field_validator("vulnerable")
    @classmethod
    def _no_repeats(cls, value: list[VulnerableGroup]) -> list[VulnerableGroup]:
        if len(value) != len(set(value)):
            raise ValueError("vulnerable must not repeat a value")
        return value


class Report(_Model):
    """An incoming message."""

    id: ReportId
    received_at: AwareDatetime
    text: NonBlankStr

    @field_validator("received_at", mode="before")
    @classmethod
    def _iso_or_datetime(cls, value: object) -> object:
        # Pydantic would otherwise read numbers and numeric strings as Unix time
        if isinstance(value, datetime):
            return value
        if isinstance(value, str) and re.match(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T", value):
            return value
        raise ValueError("received_at must be an ISO 8601 datetime with timezone")


class ExpectedAnswer(_Model):
    fields: ExtractedFields
    barangay: NonBlankStr | None
    city: NonBlankStr | None
    urgency: Urgency
    duplicate_of: ReportId | None

    @model_validator(mode="after")
    def _barangay_with_city(self) -> Self:
        if (self.barangay is None) != (self.city is None):
            raise ValueError("barangay and city must be both set or both null")
        return self


class LabeledReport(_Model):
    report: Report
    language: Language
    tags: list[Tag] = Field(default_factory=list)
    expected: ExpectedAnswer

    @model_validator(mode="after")
    def _check_duplicate(self) -> Self:
        if ("duplicate" in self.tags) != (self.expected.duplicate_of is not None):
            raise ValueError("the duplicate tag and duplicate_of must go together")
        if self.expected.duplicate_of == self.report.id:
            raise ValueError("duplicate_of must not be the report's own id")
        return self


def _describe(error: ValidationError) -> str:
    """Summarize a validation error without repeating any of the input."""
    problems = []
    for item in error.errors(include_url=False, include_input=False):
        loc = item["loc"]
        if item["type"] == "extra_forbidden":
            loc = loc[:-1]  # the last part is a key taken from the input
        where = ".".join(str(part) for part in loc) or "line"
        problems.append(f"{where}: {item['msg']}")
    return "; ".join(problems)


def load_labeled_reports(*paths: str | PathLike[str]) -> list[LabeledReport]:
    """Load labeled reports from UTF-8 JSON Lines files, in the order given.

    Raises ValueError for an invalid line, a repeated id, or a duplicate_of
    that does not refer to an earlier report.
    """
    reports: list[LabeledReport] = []
    seen: set[str] = set()
    for path in paths:
        with open(path, "rb") as file:
            for number, raw in enumerate(file, start=1):
                at = f"{path}, line {number}"
                try:
                    # utf-8-sig drops the byte order mark some Windows tools add
                    line = raw.decode("utf-8-sig" if number == 1 else "utf-8")
                except UnicodeDecodeError:
                    raise ValueError(f"{at}: not valid UTF-8") from None
                if not line.strip():
                    continue
                try:
                    item = LabeledReport.model_validate_json(line)
                except ValidationError as error:
                    raise ValueError(f"{at}: {_describe(error)}") from None

                if item.report.id in seen:
                    raise ValueError(f"{at}: repeated id {item.report.id}")
                original = item.expected.duplicate_of
                if original is not None and original not in seen:
                    raise ValueError(
                        f"{at}: duplicate_of {original} is not an earlier report"
                    )
                seen.add(item.report.id)
                reports.append(item)
    return reports
