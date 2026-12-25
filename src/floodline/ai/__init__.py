"""AI intake for flood reports."""

from floodline.ai.client import ChatModel, Message, MissingAPIKeyError, deepseek_model
from floodline.ai.duplicates import DuplicateResult, find_duplicate
from floodline.ai.intake import IntakeResult, IntakeStatus, run_intake

__all__ = [
    "ChatModel",
    "DuplicateResult",
    "find_duplicate",
    "IntakeResult",
    "IntakeStatus",
    "Message",
    "MissingAPIKeyError",
    "deepseek_model",
    "run_intake",
]
