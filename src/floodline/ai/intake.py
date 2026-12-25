"""AI intake: turn one report into validated fields or send it to manual review."""

from dataclasses import dataclass
from enum import StrEnum

from openai import APIError
from pydantic import ValidationError

from floodline.ai.client import ChatModel
from floodline.ai.extract import build_messages, parse_reply
from floodline.schemas.report import ExtractedFields, Report

# The first call plus one retry
MAX_ATTEMPTS = 2


class IntakeStatus(StrEnum):
    EXTRACTED = "extracted"
    MANUAL_REVIEW = "manual_review"


@dataclass(frozen=True)
class IntakeResult:
    """The outcome of AI intake for one report.

    fields is set when extracted, reason when sent to manual review. attempts is
    the number of model calls made, not counting the client's own retries.
    """

    report_id: str
    status: IntakeStatus
    fields: ExtractedFields | None
    reason: str | None
    attempts: int


def run_intake(report: Report, model: ChatModel) -> IntakeResult:
    """Extract fields from a report.

    An invalid reply is retried once. An API error is not retried here because
    the client already retries. Both end in manual review.
    """
    messages = build_messages(report.text)
    for attempt in range(1, MAX_ATTEMPTS + 1):
        try:
            fields = parse_reply(model(messages))
        except ValidationError:
            continue
        except APIError as error:
            # Only the class name: the message can repeat request or reply content
            reason = f"model request failed ({type(error).__name__})"
            return _manual_review(report, reason, attempt)
        return IntakeResult(
            report_id=report.id,
            status=IntakeStatus.EXTRACTED,
            fields=fields,
            reason=None,
            attempts=attempt,
        )
    reason = "model reply did not match the required format"
    return _manual_review(report, reason, MAX_ATTEMPTS)


def _manual_review(report: Report, reason: str, attempts: int) -> IntakeResult:
    return IntakeResult(
        report_id=report.id,
        status=IntakeStatus.MANUAL_REVIEW,
        fields=None,
        reason=reason,
        attempts=attempts,
    )
