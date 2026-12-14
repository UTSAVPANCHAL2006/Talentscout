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

from .config import get_settings

log = logging.getLogger(__name__)
T = TypeVar("T", bound=BaseModel)


class LLMError(Exception):
    pass


def _build(provider: str, model: str) -> BaseChatModel:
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
_SHORT_WAIT_MAX_S = 65.0
_BUSY_S = 20.0  # an overloaded model (503 / 504 / timeout) is skipped this long by every caller
_down_until: dict[int, float] = {}
# Failed calls since start, by model and kind; /api/health shows it, so a slow live run can be explained.
failures: Counter[str] = Counter()


def _note_failure(model, kind: str) -> None:
    failures[f"{getattr(model, 'model', '?')} {kind}"] += 1


def _is_rate_limit(exc: Exception) -> bool:
    text = f"{type(exc).__name__} {exc}".lower()
    return any(k in text for k in ("ratelimit", "resource_exhausted", "resourceexhausted", "429", "quota"))


def _is_overloaded(exc: Exception) -> bool:
    """The provider is busy or the call ran out of time: a different model usually answers at once."""
    text = f"{type(exc).__name__} {exc}".lower()
    return any(k in text for k in ("503", "unavailable", "overloaded", "high demand",
                                   "504", "deadline", "timeout", "timed out"))


def _retry_after_s(exc: Exception) -> float:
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


def _healthy(model) -> bool:
    return model is not None and _down_until.get(id(model), 0.0) <= time.monotonic()


def _trip(model, seconds: float, exc: Exception, why: str = "quota exhausted") -> None:
    _down_until[id(model)] = time.monotonic() + seconds
    log.warning("Model %s, using the fallback for %ds: %s", why, int(seconds), str(exc)[:120])


@lru_cache(maxsize=1)
def get_llm() -> BaseChatModel:
    s = get_settings()
    return _build(s.llm_provider, s.llm_model)


@lru_cache(maxsize=1)
def get_fast_llm() -> BaseChatModel:
    s = get_settings()
    # same model -> same client, so both share ONE rate limiter (quotas are per model)
    return _build(s.llm_provider, s.fast_model) if s.fast_model and s.fast_model != s.llm_model else get_llm()


@lru_cache(maxsize=1)
def get_fallback_llms() -> tuple[BaseChatModel, ...]:
    """FALLBACK_MODEL may list several models, comma separated, tried in order. Each has its own
    quota, so when one is exhausted for the day the next one still answers."""
    s = get_settings()
    names = [m.strip() for m in s.fallback_model.split(",") if m.strip() and m.strip() != s.llm_model]
    return tuple(_build(s.fallback_provider or s.llm_provider, m) for m in dict.fromkeys(names))


def model_label() -> str:
    s = get_settings()
    fb = f" (fallbacks {s.fallback_model})" if s.fallback_model else ""
    return f"{s.llm_provider}:{s.llm_model}{fb}"


def structured_call(schema: type[T], messages: Sequence[BaseMessage], attempts: int = 3,
                    fast: bool = False) -> T:
    """Invoke the model and return a validated `schema` instance, or raise LLMError.
    fast=True uses FAST_MODEL (cheap bulk extraction); the fallback model is the safety net."""
    last_error = "no attempt made"
    first = get_fast_llm() if fast else get_llm()
    candidates: list = []
    for m in (first, get_llm(), *get_fallback_llms()):
        if all(m is not c for c in candidates):  # same client only once (models are not hashable)
            candidates.append(m)
    for round_ in range(2):
        if round_ == 0:
            pool = [m for m in candidates if _healthy(m)] or candidates  # all tripped: try anyway
        else:
            # Every model was only busy (not out of quota). Overload spikes usually pass within
            # seconds, so go round once more rather than stop the run.
            now = time.monotonic()
            pool = [m for m in candidates if _down_until.get(id(m), 0.0) - now <= _BUSY_S]
            if not pool:
                break
            time.sleep(2.0)
        only_busy = True
        for i, model in enumerate(pool):
            has_next = i + 1 < len(pool)
            runnable = model.with_structured_output(schema, include_raw=True)
            convo = list(messages)
            for attempt in range(attempts):
                try:
                    out = runnable.invoke(convo)
                except Exception as exc:  # provider error, timeout, quota...
                    last_error = f"{type(exc).__name__}: {exc}"[:300]
                    _note_failure(model, "rate_limit" if _is_rate_limit(exc)
                                  else "overloaded" if _is_overloaded(exc) else "error")
                    if _is_rate_limit(exc):
                        wait = _retry_after_s(exc)
                        if wait <= _SHORT_WAIT_MAX_S and attempt + 1 < attempts:  # per-minute limit
                            log.warning("Rate limited; waiting %.0fs as the provider asks", wait)
                            time.sleep(wait + 1)
                            continue
                        _trip(model, wait, exc)  # daily quota: skip this model until it resets
                        break
                    log.warning("LLM call failed (%s), attempt %d", last_error, attempt + 1)
                    if not _is_overloaded(exc):
                        only_busy = False
                    if _is_overloaded(exc) and has_next:
                        # Busy or timed out: retrying the same model mostly fails again, so move on
                        # now and tell the parallel batches to skip it for a short while too.
                        _trip(model, _BUSY_S, exc, why="overloaded")
                        break
                    if attempt >= 1:  # failed twice: the fallback is faster than waiting
                        break
                    time.sleep(1.0)
                    continue
                parsed, err = out.get("parsed"), out.get("parsing_error")
                if parsed is not None and err is None:
                    return parsed
                only_busy = False
                _note_failure(model, "malformed")
                last_error = f"output did not match {schema.__name__}: {err}"[:800]
                log.warning("Malformed structured output, attempt %d: %s", attempt + 1, last_error)
                convo = list(messages) + [HumanMessage(
                    f"Your previous answer was rejected: {last_error}\n"
                    f"Answer again with valid {schema.__name__} output only.")]
        if not only_busy:
            break
    raise LLMError(last_error)


def tool_model(tools: list):
    """Main model with tools bound; falls back to the fallback model on provider errors."""
    models = [m for m in (get_llm(), *get_fallback_llms()) if _healthy(m)] or [get_llm()]
    bound = [m.bind_tools(tools) for m in models]  # skip models whose quota is spent right now
    return bound[0].with_fallbacks(bound[1:]) if len(bound) > 1 else bound[0]
