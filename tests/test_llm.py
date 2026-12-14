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


MINUTE = "429 Rate limit reached on tokens per minute (TPM). Please try again in 6.8s."


def test_per_minute_limit_moves_to_the_next_model_instead_of_waiting(monkeypatch):
    waits = []
    main, second = Scripted(MINUTE), Scripted()
    chain_models(monkeypatch, main, second)
    monkeypatch.setattr(client.time, "sleep", waits.append)
    assert client.structured_call(Answer, []).text == "ok"
    assert (main.calls, second.calls, waits) == (1, 1, [])


def test_per_minute_limit_on_the_only_model_waits_and_retries(monkeypatch):
    class LimitedOnce(Scripted):
        def with_structured_output(self, schema, include_raw=True):
            def run(_):
                self.calls += 1
                if self.calls == 1:
                    raise RuntimeError(MINUTE)
                return {"parsed": schema(text="ok"), "parsing_error": None}
            return RunnableLambda(run)
    only = LimitedOnce()
    chain_models(monkeypatch, only)
    assert client.structured_call(Answer, []).text == "ok"
    assert only.calls == 2


def test_retry_after_is_read_from_the_provider_message():
    assert client.retry_after_seconds(RuntimeError(DAILY)) == 3 * 3600 + 10 * 60 + 5
    assert client.retry_after_seconds(RuntimeError("Please retry in 29.8s.")) == 29.8
    assert client.retry_after_seconds(RuntimeError("Rate limit reached. Please try again in 7.66s.")) == 7.66  # Groq


def test_model_names_can_name_their_provider():
    from scout.config import split_model_name
    assert split_model_name("groq:openai/gpt-oss-120b", "google_genai") == ("groq", "openai/gpt-oss-120b")
    assert split_model_name(" gemini-3.5-flash-lite ", "google_genai") == ("google_genai", "gemini-3.5-flash-lite")


def test_every_provider_in_use_needs_its_key(monkeypatch):
    from scout import config
    monkeypatch.setenv("LLM_PROVIDER", "groq")
    monkeypatch.setenv("LLM_MODEL", "openai/gpt-oss-120b")
    monkeypatch.setenv("FAST_MODEL", "google_genai:gemini-3.5-flash-lite")
    monkeypatch.setenv("FALLBACK_MODEL", "groq:openai/gpt-oss-20b")
    monkeypatch.setenv("GROQ_API_KEY", "x")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert config.providers_in_use(config.get_settings()) == ["groq", "google_genai"]
    assert any("GOOGLE_API_KEY" in m for m in config.missing_config())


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
    assert only.calls == 6  # one retry per round, three rounds with short pauses, then give up honestly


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

    main, second = BusyFor(2), BusyFor(4)   # rounds 1 and 2 busy: the third round still recovers
    chain_models(monkeypatch, main, second)
    assert client.structured_call(Answer, []).text == "ok"
    assert main.calls == 3


def test_rejected_key_moves_on_without_retrying(monkeypatch):
    main, second = Scripted("403 PERMISSION_DENIED: The caller does not have permission (service unavailable)"), Scripted()
    chain_models(monkeypatch, main, second)
    assert client.structured_call(Answer, []).text == "ok"
    assert (main.calls, second.calls) == (1, 1)
    assert client.failures and any("key_rejected" in k for k in client.failures)


def test_classification_tries_the_main_model_last(monkeypatch):
    main, fast, backup = Scripted(), Scripted(), Scripted()
    monkeypatch.setattr(client, "get_llm", lambda: main)
    monkeypatch.setattr(client, "get_fast_llm", lambda: fast)
    monkeypatch.setattr(client, "get_fallback_llms", lambda: (backup,))
    assert client.models_in_order(fast=True) == [fast, backup, main]
    assert client.models_in_order(fast=False) == [main, backup]
