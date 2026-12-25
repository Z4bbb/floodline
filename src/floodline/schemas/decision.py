"""The coordinator's decision on one report."""

import re
from datetime import datetime
from enum import StrEnum
from typing import Annotated, Self

from pydantic import AwareDatetime, StringConstraints, field_validator, model_validator

from floodline.schemas.report import ReportId, Urgency, _Model

_BarangayCode = Annotated[str, StringConstraints(pattern=r"\S", max_length=32)]
_Reason = Annotated[str, StringConstraints(pattern=r"\S", max_length=500)]


class Action(StrEnum):
    APPROVE = "approve"
    EDIT = "edit"
    REJECT = "reject"


class Decision(_Model):
    """What the coordinator decided. The original results are kept unchanged.

    urgency, barangay_code and duplicate_of are the corrected values of an edit,
    and None means unchanged. clear_duplicate removes a duplicate link.
    """

    action: Action
    decided_at: AwareDatetime
    urgency: Urgency | None = None
    barangay_code: _BarangayCode | None = None
    duplicate_of: ReportId | None = None
    clear_duplicate: bool = False
    reason: _Reason | None = None

    @field_validator("decided_at", mode="before")
    @classmethod
    def _iso_or_datetime(cls, value: object) -> object:
        # Pydantic would otherwise read numbers and numeric strings as Unix time
        if isinstance(value, datetime):
            return value
        if isinstance(value, str) and re.match(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T", value):
            return value
        raise ValueError("decided_at must be an ISO 8601 datetime with timezone")

    @model_validator(mode="after")
    def _fields_fit_action(self) -> Self:
        edited = (
            self.urgency is not None
            or self.barangay_code is not None
            or self.duplicate_of is not None
            or self.clear_duplicate
        )
        if self.action == Action.EDIT and not edited:
            raise ValueError("an edit must change something")
        if self.action != Action.EDIT and edited:
            raise ValueError("only an edit can change values")
        if self.clear_duplicate and self.duplicate_of is not None:
            raise ValueError("clear_duplicate and duplicate_of cannot go together")
        if self.action == Action.REJECT and self.reason is None:
            raise ValueError("a rejection needs a reason")
        return self
