"""Thin Adzuna client: HTTP, retries on rate limits / timeouts, and normalisation.

Docs: https://developer.adzuna.com/docs/search
"""

from __future__ import annotations

import threading
import time
from html.parser import HTMLParser
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from typing import Any

import httpx

from scout.config import get_settings

BASE_URL = "https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
RESULTS_PER_PAGE = 50
RETRYABLE_STATUS = {429, 500, 502, 503, 504}
last_call_time = [0.0]
call_lock = threading.Lock()
MIN_GAP_SECONDS = 0.4  # stay well under Adzuna's free-tier rate limit


class JobsAPIError(Exception):
    """Raised when the jobs API cannot answer. `retryable` False means config problem."""

    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


def fetch_page(country: str, page: int, params: dict[str, Any]) -> dict[str, Any]:
    """GET one results page. Retries 429/5xx/timeouts with exponential backoff."""
    s = get_settings()
    if not (s.adzuna_app_id and s.adzuna_app_key):
        raise JobsAPIError("ADZUNA_APP_ID / ADZUNA_APP_KEY are not set (see .env.example)", retryable=False)

    query = {"app_id": s.adzuna_app_id, "app_key": s.adzuna_app_key,
             "results_per_page": RESULTS_PER_PAGE, "content-type": "application/json"}
    query.update({k: v for k, v in params.items() if v not in (None, "", [])})
    url = BASE_URL.format(country=country, page=page)

    delay = 1.0
    for attempt in range(4):
        with call_lock:  # parallel tool calls: reserve the next free slot, then request outside the lock
            start = max(time.monotonic(), last_call_time[0] + MIN_GAP_SECONDS)
            last_call_time[0] = start
        time.sleep(max(0.0, start - time.monotonic()))
        try:
            resp = httpx.get(url, params=query, timeout=s.http_timeout_s)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            err: JobsAPIError = JobsAPIError(f"network error: {type(exc).__name__}")
        else:
            if resp.status_code == 200:
                return resp.json()
            if resp.status_code in (401, 403):
                raise JobsAPIError("Adzuna rejected the credentials (HTTP %d)" % resp.status_code, retryable=False)
            if resp.status_code not in RETRYABLE_STATUS:
                raise JobsAPIError(f"Adzuna HTTP {resp.status_code}: {resp.text[:200]}", retryable=False)
            err = JobsAPIError(f"Adzuna HTTP {resp.status_code}")
            retry_after = resp.headers.get("Retry-After")
            if retry_after and retry_after.isdigit():
                delay = max(delay, float(retry_after))
        if attempt == 3:
            raise err
        time.sleep(delay)
        delay *= 2
    raise JobsAPIError("unreachable")  # pragma: no cover


class TextOnlyParser(HTMLParser):
    """Collects the text of an HTML fragment (Adzuna wraps matches in <strong>)."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []

    def handle_data(self, data: str) -> None:
        self.parts.append(data)


def html_to_text(text: str | None) -> str:
    parser = TextOnlyParser()
    parser.feed(text or "")
    parser.close()
    return " ".join(" ".join(parser.parts).split())


def strip_app_id(url: str | None) -> str | None:
    """Adzuna adds our App ID to every link (utm_source=<app id>); drop it so saved postings
    and sample files never expose account identifiers."""
    if not url:
        return url
    parts = urlsplit(url)
    query = [(k, v) for k, v in parse_qsl(parts.query) if k not in ("utm_source", "se")]
    return urlunsplit(parts._replace(query=urlencode(query)))


def to_number(x: Any) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return v if v > 0 else None


def normalise(raw: dict[str, Any], country: str) -> dict[str, Any]:
    """Map one Adzuna result to our posting dict. Missing fields become None/''."""
    loc = raw.get("location") or {}
    return {
        "id": f"adzuna-{raw.get('id')}",
        "title": html_to_text(raw.get("title")),
        "company": html_to_text((raw.get("company") or {}).get("display_name")) or "Unknown",
        "location": html_to_text(loc.get("display_name")),
        "area": loc.get("area") or [],
        "description": html_to_text(raw.get("description"))[:1500],
        "created": raw.get("created"),
        "salary_min": to_number(raw.get("salary_min")),
        "salary_max": to_number(raw.get("salary_max")),
        # Adzuna fills salary with its own estimate when the ad has none; "1" marks that.
        "salary_is_predicted": str(raw.get("salary_is_predicted", "0")) == "1",
        "contract_time": raw.get("contract_time"),
        "category": (raw.get("category") or {}).get("label"),
        "url": strip_app_id(raw.get("redirect_url")),
        "country": country,
    }


def fingerprint_text(text: str) -> str:
    """Case- and punctuation-insensitive form used for the re-post fingerprint."""
    return " ".join("".join(c if c.isalnum() else " " for c in text.casefold()).split())


def dedupe(postings: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
    """Drop exact id repeats and re-posts (same title + company + city). Returns (kept, dropped)."""
    seen_ids: set[str] = set()
    seen_fp: set[tuple[str, str, str]] = set()
    kept = []
    for p in postings:
        city = (p.get("location") or "").split(",")[0]
        fp = (fingerprint_text(p.get("title", "")), fingerprint_text(p.get("company", "")), fingerprint_text(city))
        if p["id"] in seen_ids or fp in seen_fp:
            continue
        seen_ids.add(p["id"])
        seen_fp.add(fp)
        kept.append(p)
    return kept, len(postings) - len(kept)
