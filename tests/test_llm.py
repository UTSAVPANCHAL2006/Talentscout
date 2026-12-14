"""The LLM layer: quota handling and the fallback chain (no network)."""

from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel

from scout import llm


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
    monkeypatch.setattr(llm, "get_llm", lambda: main)
    monkeypatch.setattr(llm, "get_fast_llm", lambda: main)
    monkeypatch.setattr(llm, "get_fallback_llms", lambda: (second, third))
    monkeypatch.setattr(llm, "_down_until", {})
    assert llm.structured_call(Answer, []).text == "ok"
    assert (main.calls, second.calls, third.calls) == (1, 1, 1)  # a daily quota is not retried
    llm.structured_call(Answer, [])                                  # next call skips spent models
    assert (main.calls, second.calls, third.calls) == (1, 1, 2)


def test_retry_after_is_read_from_the_provider_message():
    assert llm._retry_after_s(RuntimeError(DAILY)) == 3 * 3600 + 10 * 60 + 5
    assert llm._retry_after_s(RuntimeError("Please retry in 29.8s.")) == 29.8
