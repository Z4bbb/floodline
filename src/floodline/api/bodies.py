"""The request bodies the API accepts. Extra keys are refused."""

from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
)

from floodline.schemas import Action, Urgency


def _encodable(text: str) -> str:
    # JSON can carry half of a surrogate pair, which cannot be stored
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        raise ValueError("text must be valid Unicode") from None
    return text


_ReportText = Annotated[
    str,
    StringConstraints(min_length=1, max_length=2000, pattern=r"\S"),
    AfterValidator(_encodable),
]


class _Body(BaseModel):
    model_config = ConfigDict(extra="forbid", hide_input_in_errors=True)


class _WriteBody(_Body):
    # The token from GET /api/reports, naming the database the caller saw
    dataset: Annotated[str, Field(max_length=64)]


class SubmitBody(_WriteBody):
    text: _ReportText


class RetryBody(_WriteBody):
    pass


class DecisionBody(_WriteBody):
    action: Action
    urgency: Urgency | None = None
    barangay_code: Annotated[str, Field(max_length=32)] | None = None
    duplicate_of: Annotated[str, Field(pattern=r"^R[0-9]{3}$")] | None = None
    clear_duplicate: Annotated[bool, Field(strict=True)] = False
    reason: (
        Annotated[str, Field(max_length=500), AfterValidator(_encodable)] | None
    ) = None


class StartBody(_Body):
    interval_seconds: Annotated[float, Field(ge=2, le=30, strict=True)] = 6
