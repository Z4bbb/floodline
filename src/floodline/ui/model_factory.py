"""Where the dashboard gets its model. Tests replace make_model with a fake."""

from floodline.ai.client import ChatModel, deepseek_model


def make_model() -> ChatModel:
    """Build the model. Called only when a report is submitted or retried."""
    return deepseek_model()
