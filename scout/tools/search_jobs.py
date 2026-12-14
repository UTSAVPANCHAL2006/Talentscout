"""The jobs API exposed to the model as a LangChain tool.

`response_format="content_and_artifact"` splits the result in two:
* content  -> a short JSON summary the MODEL reads (cheap, keeps the context small)
* artifact -> the full normalised postings, which the fetch node keeps in graph state
So the model decides *what* to search, but 150 job descriptions never pass through
its context window during fetching.
"""

from __future__ import annotations

import json
from collections import Counter
from typing import Optional

from langchain_core.tools import tool

from scout.agent.schemas import SUPPORTED_COUNTRIES, CountryCode
from scout.tools import adzuna

# Ways people name a whole country. Adzuna's `where` must be EMPTY for a country-wide search:
# where="United Kingdom" returns 0 results, which would look like an empty market.
COUNTRY_NAMES = {name.casefold() for name in SUPPORTED_COUNTRIES.values()} | set(SUPPORTED_COUNTRIES) | {
    "uk", "great britain", "britain", "england", "usa", "u.s.", "u.s.a.", "america", "united states of america"}


def where_or_none(where: Optional[str]) -> Optional[str]:
    """Argument validation: a country name in `where` means 'the whole country'."""
    cleaned = (where or "").strip()
    if not cleaned or cleaned.casefold() in COUNTRY_NAMES or cleaned.casefold() in {"remote", "anywhere"}:
        return None
    return cleaned


@tool(response_format="content_and_artifact")
def search_jobs(
    what: str,
    country: CountryCode,
    where: Optional[str] = None,
    max_days_old: int = 30,
    pages: int = 2,
    distance_km: Optional[int] = None,
    start_page: int = 1,
) -> tuple[str, dict]:
    """Search live job postings on Adzuna.

    Args:
        what: A job title, e.g. "data analyst". Matched against posting TITLES only, so the
            results are that role and not every ad that mentions the words. One title per call.
        country: Two-letter Adzuna country code, e.g. "in", "us", "gb".
        where: City or state to search in, e.g. "Bangalore" or "Texas". Omit for the whole country.
        max_days_old: Only return postings newer than this many days.
        pages: Pages of 50 results to fetch (1-4). Use more pages to reach a larger target.
        distance_km: Search radius around `where` in km (optional).
        start_page: First results page to read. To get MORE of a title already searched,
            call again with start_page = the summary's next_start_page.
    """
    pages = max(1, min(int(pages), 4))
    start_page = max(1, int(start_page))
    where = where_or_none(where)
    # title_only: Adzuna's plain `what` also matches description text, which floods results
    # with off-topic ads (a "Data Engineer" ad that mentions analysts). Titles are what we want.
    params = {"title_only": what, "where": where, "max_days_old": max_days_old,
              "distance": distance_km, "sort_by": "date"}
    postings: list[dict] = []
    total_available = 0
    error = None
    pages_read = 0
    last_page_seen = start_page - 1
    has_more = False
    for page in range(start_page, start_page + pages):
        try:
            data = adzuna.fetch_page(country, page, params)
        except adzuna.JobsAPIError as exc:
            error = str(exc)
            break
        pages_read += 1
        last_page_seen = page
        total_available = max(total_available, int(data.get("count") or 0))
        results = data.get("results") or []
        postings.extend(adzuna.normalise(r, country) for r in results)
        if len(results) < adzuna.RESULTS_PER_PAGE:
            break  # last page
    else:
        has_more = total_available > last_page_seen * adzuna.RESULTS_PER_PAGE

    titles = Counter(p["title"] for p in postings).most_common(5)
    summary = {
        "query": {k: v for k, v in params.items() if v not in (None, "") and k != "sort_by"} | {"country": country},
        "returned": len(postings),
        "total_available_in_market": total_available,
        "pages_read": pages_read,
        "more_available": has_more,
        "next_start_page": last_page_seen + 1 if has_more else None,
        "sample_titles": [t for t, _ in titles],
        "error": error,
    }
    artifact = {"postings": postings, "total_available": total_available, "error": error,
                "query": summary["query"]}
    return json.dumps(summary), artifact
