"""DeepSeek chat client behind a small interface that tests can fake."""

import os
from collections.abc import Callable
from dataclasses import dataclass

from dotenv import load_dotenv
from openai import OpenAI

BASE_URL = "https://api.deepseek.com"
MODEL = "deepseek-flash"
API_KEY_VAR = "DEEPSEEK_API_KEY"
TIMEOUT_SECONDS = 30.0
MAX_RETRIES = 2
MAX_TOKENS = 500

Message = dict[str, str]
# Takes chat messages and returns the reply text, which may be blank
ChatModel = Callable[[list[Message]], str]


class MissingAPIKeyError(RuntimeError):
    """The DeepSeek API key is not configured."""


@dataclass(frozen=True)
class Usage:
    """Token counts of one call. None means the response did not say."""

    input_tokens: int | None = None  # all prompt tokens, cache hits included
    cache_hit_tokens: int | None = None
    output_tokens: int | None = None


def _count(source: object, name: str) -> int | None:
    value = getattr(source, name, None)
    return value if type(value) is int and value >= 0 else None


def _usage(response: object) -> Usage:
    """Read the token counts, taking anything missing or malformed as unknown."""
    usage = getattr(response, "usage", None)
    input_tokens = _count(usage, "prompt_tokens")
    # DeepSeek's own field, then the OpenAI one
    hit = _count(usage, "prompt_cache_hit_tokens")
    if hit is None:
        hit = _count(getattr(usage, "prompt_tokens_details", None), "cached_tokens")
    if hit is not None and input_tokens is not None and hit > input_tokens:
        hit = None
    return Usage(input_tokens, hit, _count(usage, "completion_tokens"))


def deepseek_model() -> ChatModel:
    """Build a ChatModel that calls DeepSeek.

    After each call, the model's last_usage attribute holds that call's Usage, or
    None if there was no readable response. It is not safe to share between threads.

    Raises MissingAPIKeyError if DEEPSEEK_API_KEY is not set.
    """
    load_dotenv()
    api_key = os.environ.get(API_KEY_VAR, "").strip()
    if not api_key:
        raise MissingAPIKeyError(
            f"{API_KEY_VAR} is not set. Add it to the environment or to .env."
        )
    client = OpenAI(
        api_key=api_key,
        base_url=BASE_URL,
        timeout=TIMEOUT_SECONDS,
        max_retries=MAX_RETRIES,
    )

    def complete(messages: list[Message]) -> str:
        complete.last_usage = None
        try:
            response = client.chat.completions.create(
                model=MODEL,
                messages=messages,
                temperature=0,
                max_tokens=MAX_TOKENS,
                response_format={"type": "json_object"},
                extra_body={"thinking": {"type": "disabled"}},
            )
        except ValueError:
            # The SDK raises this for a body that is not valid UTF-8 or JSON
            return ""
        complete.last_usage = _usage(response)
        # The SDK does not validate the body, so any part may be missing or mistyped.
        # A reply without text content counts as blank, so it is invalid.
        try:
            content = response.choices[0].message.content
        except (AttributeError, IndexError, KeyError, TypeError):
            return ""
        return content if isinstance(content, str) else ""

    complete.last_usage = None
    return complete
