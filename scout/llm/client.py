"""Model construction plus the two ways nodes talk to it.

* `structured_call` - schema-bound output with a repair loop: if the model returns
  something that fails Pydantic validation, the validation error is fed back and it tries
  again; after that the optional fallback model gets the same chance.
* `tool_model` - the main model with tools bound, for the fetch agent loop.
"""

from __future__ import annotations

import logging
import time
from collections import Counter
from functools import lru_cache
from typing import Sequence, TypeVar

from langchain.chat_models import init_chat_model
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import BaseMessage, HumanMessage
from langchain_core.rate_limiters import InMemoryRateLimiter
from pydantic import BaseModel

from scout.config import get_settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    pass


def build_model(provider: str, model: str) -> BaseChatModel:
    # Each model gets its own client-side rate limiter (quotas are per model), so a run never
    # hits the provider's requests-per-minute limit in the first place: calls are spaced out
    # instead of failing. max_retries=0 and a 20 s timeout: a stuck call fails fast and our loop
    # below decides whether to retry or switch to the fallback model (a batch normally takes 5-9 s).
    # max_bucket_size: one run's calls (about 10) may burst at once - the parallel batches really
    # run together - while the average stays under the provider's per-minute limit.
    rpm = get_settings().llm_rpm
    limiter = InMemoryRateLimiter(requests_per_second=rpm / 60, check_every_n_seconds=0.05, max_bucket_size=rpm)
    limiter.available_tokens = float(rpm)  # start full: LangChain's limiter otherwise starts empty
    return init_chat_model(model, model_provider=provider, temperature=0, timeout=20, max_retries=0,
                           rate_limiter=limiter)


# ---------------------------------------------------------------- rate limits & circuit breaker
# Two kinds of 429: a per-minute limit (wait the few seconds the provider asks, then retry the
# same model) and a daily quota (skip that model until it resets and use the fallback).
MAX_SHORT_WAIT = 65.0
BUSY_PAUSE = 20.0  # an overloaded model (503 / 504 / timeout) is skipped this long by every caller
paused_until: dict[int, float] = {}
# Failed calls since start, by model and kind; /api/health shows it, so a slow live run can be explained.
failures: Counter[str] = Counter()


def count_failure(model, kind: str) -> None:
    failures[f"{getattr(model, 'model', '?')} {kind}"] += 1


def is_rate_limited(exc: Exception) -> bool:
    text = f"{type(exc).__name__} {exc}".lower()
    return any(k in text for k in ("ratelimit", "resource_exhausted", "resourceexhausted", "429", "quota"))


def is_overloaded(exc: Exception) -> bool:
    """The provider is busy or the call ran out of time: a different model usually answers at once."""
    text = f"{type(exc).__name__} {exc}".lower()
    return any(k in text for k in ("503", "unavailable", "overloaded", "high demand",
                                   "504", "deadline", "timeout", "timed out"))


def retry_after_seconds(exc: Exception) -> float:
    """Seconds the provider asks us to wait ("Please retry in 29.8s" / "in 3h13m30s")."""
    text = str(exc)
    if "retry in " not in text:
        return 120.0
    token = text.split("retry in ", 1)[1].split()[0].rstrip(".,'\"")
    seconds, number = 0.0, ""
    for ch in token:
        if ch.isdigit() or ch == ".":
            number += ch
        elif ch in "hms" and number:
            seconds += float(number) * {"h": 3600, "m": 60, "s": 1}[ch]
            number = ""
    return seconds or 120.0


def is_available(model) -> bool:
    return model is not None and paused_until.get(id(model), 0.0) <= time.monotonic()


def pause_model(model, seconds: float, exc: Exception, why: str = "quota exhausted") -> None:
    paused_until[id(model)] = time.monotonic() + seconds
    log.warning("Model %s, using the fallback for %ds: %s", why, int(seconds), str(exc)[:120])


@lru_cache(maxsize=1)
def get_llm() -> BaseChatModel:
    s = get_settings()
    return build_model(s.llm_provider, s.llm_model)


@lru_cache(maxsize=1)
def get_fast_llm() -> BaseChatModel:
    s = get_settings()
    if s.fast_model and s.fast_model != s.llm_model:
        return build_model(s.llm_provider, s.fast_model)
    return get_llm()  # same model, same client: they share one rate limiter (quotas are per model)


@lru_cache(maxsize=1)
def get_fallback_llms() -> tuple[BaseChatModel, ...]:
    """FALLBACK_MODEL may list several models, comma separated, tried in order. Each has its own
    quota, so when one is exhausted for the day the next one still answers."""
    s = get_settings()
    names = [m.strip() for m in s.fallback_model.split(",") if m.strip() and m.strip() != s.llm_model]
    return tuple(build_model(s.fallback_provider or s.llm_provider, m) for m in dict.fromkeys(names))


def model_label() -> str:
    s = get_settings()
    fb = f" (fallbacks {s.fallback_model})" if s.fallback_model else ""
    return f"{s.llm_provider}:{s.llm_model}{fb}"


def models_in_order(fast: bool) -> list[BaseChatModel]:
    """The models to try, best first, each listed once."""
    first = get_fast_llm() if fast else get_llm()
    models = []
    for model in (first, get_llm(), *get_fallback_llms()):
        # FAST_MODEL can be the same client as LLM_MODEL. Models aren't hashable, so compare with `is`.
        if not any(model is seen for seen in models):
            models.append(model)
    return models


def error_kind(exc: Exception) -> str:
    if is_rate_limited(exc):
        return "rate_limit"
    if is_overloaded(exc):
        return "overloaded"
    return "error"


def structured_call(schema: type[T], messages: Sequence[BaseMessage], attempts: int = 3,
                    fast: bool = False) -> T:
    """Ask the model for a `schema` object and return it once it validates, or raise LLMError.

    fast=True starts with FAST_MODEL (cheap bulk work). If a model keeps failing we move on to
    the next one in models_in_order().
    """
    models = models_in_order(fast)
    last_error = "no attempt made"

    for round_number in (1, 2):
        if round_number == 1:
            to_try = [m for m in models if is_available(m)]
            if not to_try:
                to_try = models  # every model is paused: try them anyway
        else:
            # We only get here if every model was just busy (503 / timeout), not out of quota.
            # Those spikes usually pass in a few seconds, so go round once more instead of failing.
            now = time.monotonic()
            to_try = [m for m in models if paused_until.get(id(m), 0.0) - now <= BUSY_PAUSE]
            if not to_try:
                break
            time.sleep(2.0)

        only_busy = True
        for position, model in enumerate(to_try):
            is_last_model = position == len(to_try) - 1
            runnable = model.with_structured_output(schema, include_raw=True)
            conversation = list(messages)

            for attempt in range(attempts):
                try:
                    output = runnable.invoke(conversation)
                except Exception as exc:  # provider error, timeout, quota...
                    kind = error_kind(exc)
                    count_failure(model, kind)
                    last_error = f"{type(exc).__name__}: {exc}"[:300]

                    if kind == "rate_limit":
                        wait = retry_after_seconds(exc)
                        if wait <= MAX_SHORT_WAIT and attempt + 1 < attempts:
                            # per-minute limit: wait as long as the provider asks, then retry
                            log.warning("Rate limited; waiting %.0fs as the provider asks", wait)
                            time.sleep(wait + 1)
                            continue
                        pause_model(model, wait, exc)  # daily quota: skip this model until it resets
                        break

                    log.warning("LLM call failed (%s), attempt %d", last_error, attempt + 1)
                    if kind != "overloaded":
                        only_busy = False
                    elif not is_last_model:
                        # Retrying a busy model mostly fails again. Move on now, and pause it
                        # briefly so the other parallel batches skip it too.
                        pause_model(model, BUSY_PAUSE, exc, why="overloaded")
                        break
                    if attempt >= 1:  # failed twice: the next model is quicker than waiting
                        break
                    time.sleep(1.0)
                    continue

                parsed, parse_error = output.get("parsed"), output.get("parsing_error")
                if parsed is not None and parse_error is None:
                    return parsed

                # The model answered, but not in the right shape. Show it the error and ask again.
                only_busy = False
                count_failure(model, "malformed")
                last_error = f"output did not match {schema.__name__}: {parse_error}"[:800]
                log.warning("Malformed structured output, attempt %d: %s", attempt + 1, last_error)
                conversation = list(messages) + [HumanMessage(
                    f"Your previous answer was rejected: {last_error}\n"
                    f"Answer again with valid {schema.__name__} output only.")]

        if not only_busy:
            break

    raise LLMError(last_error)


def tool_model(tools: list):
    """Main model with tools bound; falls back to the fallback model on provider errors."""
    models = [m for m in (get_llm(), *get_fallback_llms()) if is_available(m)]  # skip paused ones
    if not models:
        models = [get_llm()]
    bound = [m.bind_tools(tools) for m in models]
    if len(bound) == 1:
        return bound[0]
    return bound[0].with_fallbacks(bound[1:])
