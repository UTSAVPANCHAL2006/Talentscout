"""The LLM layer: quota handling and the fallback chain (no network)."""

from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel

from scout.llm import client


class Answer(BaseModel):
    text: str


class Scripted:
    """A stand-in chat model: either answers, or fails like a provider."""

    __hash__ = None  # like real chat models (pydantic): must work without hashing

    def __init__(self, error: str | None = None):
        self.error, self.calls = error, 0

    def with_structured_output(self, schema, include_raw=True):
        def run(_):
            self.calls += 1
            if self.error:
                raise RuntimeError(self.error)
            return {"parsed": schema(text="ok"), "parsing_error": None}
        return RunnableLambda(run)


DAILY = "429 RESOURCE_EXHAUSTED: Quota exceeded ... per day ... Please retry in 3h10m5s."


def test_exhausted_models_fall_through_the_chain(monkeypatch):
    main, second, third = Scripted(DAILY), Scripted(DAILY), Scripted()
    monkeypatch.setattr(client, "get_llm", lambda: main)
    monkeypatch.setattr(client, "get_fast_llm", lambda: main)
    monkeypatch.setattr(client, "get_fallback_llms", lambda: (second, third))
    monkeypatch.setattr(client, "paused_until", {})
    assert client.structured_call(Answer, []).text == "ok"
    assert (main.calls, second.calls, third.calls) == (1, 1, 1)  # a daily quota is not retried
    client.structured_call(Answer, [])                                  # next call skips spent models
    assert (main.calls, second.calls, third.calls) == (1, 1, 2)


def test_retry_after_is_read_from_the_provider_message():
    assert client.retry_after_seconds(RuntimeError(DAILY)) == 3 * 3600 + 10 * 60 + 5
    assert client.retry_after_seconds(RuntimeError("Please retry in 29.8s.")) == 29.8


BUSY = "503 UNAVAILABLE: This model is currently experiencing high demand."


def chain_models(monkeypatch, main, *fallbacks):
    monkeypatch.setattr(client, "get_llm", lambda: main)
    monkeypatch.setattr(client, "get_fast_llm", lambda: main)
    monkeypatch.setattr(client, "get_fallback_llms", lambda: fallbacks)
    monkeypatch.setattr(client, "paused_until", {})
    monkeypatch.setattr(client.time, "sleep", lambda _s: None)


def test_overloaded_model_is_left_after_one_failure_and_skipped_briefly(monkeypatch):
    main, second = Scripted(BUSY), Scripted()
    chain_models(monkeypatch, main, second)
    assert client.structured_call(Answer, []).text == "ok"
    assert (main.calls, second.calls) == (1, 1)  # no second wait on a busy model
    client.structured_call(Answer, [])               # parallel/next calls go straight to the fallback
    assert (main.calls, second.calls) == (1, 2)


def test_overloaded_model_is_retried_when_it_is_the_only_one(monkeypatch):
    only = Scripted(BUSY)
    chain_models(monkeypatch, only)
    try:
        client.structured_call(Answer, [])
    except client.LLMError:
        pass
    assert only.calls == 4  # one retry, a second round after a short pause, then give up honestly


def test_all_models_busy_gets_a_second_round(monkeypatch):
    class BusyFor(Scripted):
        """Answers only after `n` busy failures."""
        def __init__(self, n):
            super().__init__()
            self.n = n
        def with_structured_output(self, schema, include_raw=True):
            def run(_):
                self.calls += 1
                if self.calls <= self.n:
                    raise RuntimeError(BUSY)
                return {"parsed": schema(text="ok"), "parsing_error": None}
            return RunnableLambda(run)
    main, second = BusyFor(1), BusyFor(2)   # round 1: every model busy
    chain_models(monkeypatch, main, second)
    assert client.structured_call(Answer, []).text == "ok"   # round 2 recovers instead of stopping the run
    assert (main.calls, second.calls) == (2, 2)
