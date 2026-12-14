"""Deterministic statistics. Every number in the brief is computed here, in code.

Division of labour:
* The LLM makes the judgement calls, per posting: is this the target role (with a reason)?
  Which skills does it ask for? Does the text state the pay, and per what period? It also
  merges skill spellings into one taxonomy.
* This module only counts, converts and takes percentiles. There are no keyword lists or
  pattern matching here, so a number in the brief can always be traced to posting ids.
"""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import datetime, timezone
from typing import Any

# ------------------------------------------------------------------ confidence
CONFIDENCE_THRESHOLDS = {"High": 30, "Medium": 10}  # postings behind a finding
CONFIDENCE_RANK = {"Low": 0, "Medium": 1, "High": 2}
RELEVANT_MATCHES = ("exact", "synonym")


def evidence_confidence(n: int) -> str:
    """>= 30 postings: High; 10-29: Medium; < 10: Low.

    Below ~10 postings one or two unusual ads can move a median a lot; from ~30 the middle-50%
    range is reasonably stable. Rationale in the README."""
    if n >= CONFIDENCE_THRESHOLDS["High"]:
        return "High"
    if n >= CONFIDENCE_THRESHOLDS["Medium"]:
        return "Medium"
    return "Low"


def cap_confidence(llm_value: str, n: int) -> str:
    """The model may lower confidence (mixed evidence) but never raise it above the evidence rule."""
    rule = evidence_confidence(n)
    return llm_value if CONFIDENCE_RANK.get(llm_value, 0) <= CONFIDENCE_RANK[rule] else rule


def is_relevant(signal: dict | None) -> bool:
    return bool(signal) and signal.get("match") in RELEVANT_MATCHES


# ------------------------------------------------------------------ currency
COUNTRY_CURRENCY = {
    "at": "EUR", "au": "AUD", "be": "EUR", "br": "BRL", "ca": "CAD", "ch": "CHF", "de": "EUR",
    "es": "EUR", "fr": "EUR", "gb": "GBP", "in": "INR", "it": "EUR", "mx": "MXN", "nl": "EUR",
    "nz": "NZD", "pl": "PLN", "sg": "SGD", "us": "USD", "za": "ZAR",
}
# Units per 1 USD. Static and approximate: only used when the user asks for a currency other
# than the postings' own, and the brief says so.
FX_PER_USD = {
    "USD": 1.0, "INR": 88.0, "GBP": 0.76, "EUR": 0.87, "AUD": 1.53, "CAD": 1.39, "CHF": 0.81,
    "SGD": 1.31, "NZD": 1.72, "ZAR": 18.0, "BRL": 5.4, "MXN": 18.5, "PLN": 3.7,
}


def convert(amount: float, src: str, dst: str) -> float:
    if src == dst or src not in FX_PER_USD or dst not in FX_PER_USD:
        return amount
    return amount / FX_PER_USD[src] * FX_PER_USD[dst]


# ------------------------------------------------------------------ salary
ANNUAL_FACTOR = {"hour": 2080, "day": 260, "week": 52, "month": 12, "year": 1}
# Sanity band, in USD per year. Values outside it are data errors (a typo, a daily rate
# filed as annual), so they are excluded and counted, not silently used.
PLAUSIBLE_ANNUAL_USD = (1_000, 1_000_000)


def annual_pay(posting: dict, signal: dict, currency: str) -> tuple[float | None, str]:
    """Annualised pay midpoint for one posting, in local currency, and where it came from.

    Source priority:
      1. "stated"  - pay written in the ad text, read by the LLM with its period
                     (the employer's own words, so the period is known, not guessed);
      2. "adzuna"  - Adzuna's salary fields, which Adzuna reports as annual amounts;
                     if Adzuna estimated them (salary_is_predicted) the source is "estimate".
    Returns (None, reason) when there is no usable figure.
    """
    lo, hi, period = signal.get("stated_pay_min"), signal.get("stated_pay_max"), signal.get("stated_pay_period")
    if period in ANNUAL_FACTOR and (lo or hi):
        mid = (lo + hi) / 2 if lo and hi else (lo or hi)
        value, source = mid * ANNUAL_FACTOR[period], "stated"
    else:
        lo, hi = posting.get("salary_min"), posting.get("salary_max")
        if not (lo or hi):
            return None, "none"
        value = (lo + hi) / 2 if lo and hi else (lo or hi)
        source = "estimate" if posting.get("salary_is_predicted") else "adzuna"
    usd = convert(value, currency, "USD")
    if not (PLAUSIBLE_ANNUAL_USD[0] <= usd <= PLAUSIBLE_ANNUAL_USD[1]):
        return None, "implausible"
    return value, source


def pay_distribution(values: list[tuple[float, str]], src: str, dst: str) -> dict[str, Any] | None:
    if not values:
        return None
    nums = sorted(convert(v, src, dst) for v, _ in values)
    if len(nums) >= 2:
        q1, med, q3 = statistics.quantiles(nums, n=4, method="inclusive")
    else:
        q1 = med = q3 = nums[0]
    return {"count": len(nums), "median": round(med, -2), "p25": round(q1, -2), "p75": round(q3, -2),
            "min": round(nums[0], -2), "max": round(nums[-1], -2), "sample_ids": [pid for _, pid in values[:8]]}


# ------------------------------------------------------------------ helpers
def days_old(created: str | None, now: datetime) -> float | None:
    if not created:
        return None
    try:
        dt = datetime.fromisoformat(created.replace("Z", "+00:00"))
    except ValueError:
        return None
    return max(0.0, (now - dt).total_seconds() / 86400)


GENERIC_SKILL = ""  # taxonomy marker: a vague label, not counted as a skill


def skill_key(raw: str) -> str:
    """Case/space-insensitive key used to look a raw skill up in the LLM's taxonomy."""
    return " ".join(raw.casefold().split())


# ------------------------------------------------------------------ the main aggregation
def compute_stats(postings: list[dict], signals: dict[str, dict], plan: dict, target_currency: str,
                  total_available: int, skill_map: dict[str, str] | None = None,
                  now: datetime | None = None) -> dict[str, Any]:
    """postings = the analysed postings; signals = LLM output per posting id;
    skill_map = raw skill key -> canonical name (from the taxonomy step)."""
    now = now or datetime.now(timezone.utc)
    skill_map = skill_map or {}
    local_ccy = COUNTRY_CURRENCY.get(plan.get("country_code", "us"), "USD")
    if target_currency not in FX_PER_USD:
        target_currency = local_ccy

    match_counts = Counter((signals.get(p["id"]) or {}).get("match", "unanalysed") for p in postings)
    relevant = [p for p in postings if is_relevant(signals.get(p["id"]))]
    n = len(relevant)

    # demand & recency
    ages = [a for a in (days_old(p.get("created"), now) for p in relevant) if a is not None]
    last7 = sum(a <= 7 for a in ages)
    last30 = sum(a <= 30 for a in ages)
    # Count by a normalised key, display the spelling employers use most often.
    spellings: dict[str, Counter] = {}
    for p in relevant:
        if p["company"] != "Unknown":
            spellings.setdefault(employer_key(p["company"]), Counter())[p["company"]] += 1
    employers = Counter({c.most_common(1)[0][0]: sum(c.values()) for c in spellings.values()})
    top_emp = [{"name": c, "postings": k, "share": share_of(k, n)} for c, k in employers.most_common(8)]
    top5_share = share_of(sum(k for _, k in employers.most_common(5)), n)

    # compensation
    by_source: dict[str, list[tuple[float, str]]] = {"stated": [], "adzuna": [], "estimate": []}
    implausible = 0
    for p in relevant:
        value, source = annual_pay(p, signals[p["id"]], local_ccy)
        if source == "implausible":
            implausible += 1
        elif value is not None:
            by_source[source].append((value, p["id"]))
    disclosed = by_source["stated"] + by_source["adzuna"]   # employer-provided figures
    salary = {
        "currency": target_currency, "period": "year", "source_currency": local_ccy,
        "converted_with_static_fx": target_currency != local_ccy,
        "disclosed_count": len(disclosed),
        "disclosure_share": share_of(len(disclosed), n),
        "stated_in_text_count": len(by_source["stated"]),
        "disclosed": pay_distribution(disclosed, local_ccy, target_currency),
        "adzuna_estimated_count": len(by_source["estimate"]),
        "adzuna_estimated": pay_distribution(by_source["estimate"], local_ccy, target_currency),
        "implausible_excluded": implausible,
    }

    # skills: canonical names from the taxonomy, counted once per posting
    skill_postings: dict[str, list[str]] = {}
    for p in relevant:
        canon = {skill_map.get(skill_key(s), s.strip()) for s in signals[p["id"]].get("skills", []) if s.strip()}
        canon.discard(GENERIC_SKILL)
        for s in canon:
            skill_postings.setdefault(s, []).append(p["id"])
    with_skills = len({pid for ids in skill_postings.values() for pid in ids})
    ranked = sorted(skill_postings.items(), key=lambda kv: (-len(kv[1]), kv[0]))
    top_skills = [{"skill": s, "postings": len(ids), "share": share_of(len(ids), n),
                   "share_of_skill_postings": share_of(len(ids), with_skills),
                   "sample_ids": ids[:5]} for s, ids in ranked[:15]]

    seniority = Counter(signals[p["id"]].get("seniority", "any") for p in relevant)
    work_mode = Counter(signals[p["id"]].get("work_mode", "any") for p in relevant)

    return {
        "postings_analysed": len(postings),
        "relevant_postings": n,
        "filtered_as_irrelevant": match_counts["adjacent"] + match_counts["different"],
        "match_breakdown": dict(match_counts),
        "total_available_in_market": total_available,
        "recency": {
            "with_date": len(ages), "posted_last_7_days": last7, "posted_last_30_days": last30,
            "share_last_7_days": share_of(last7, len(ages)) if ages else None,
            "median_age_days": round(statistics.median(ages), 1) if ages else None,
        },
        "top_employers": top_emp,
        "distinct_employers": len(employers),
        "top5_employer_share": top5_share,
        "salary": salary,
        "top_skills": top_skills,
        "postings_listing_skills": with_skills,
        "seniority_mix": dict(seniority.most_common()),
        "work_mode_mix": dict(work_mode.most_common()),
        "confidence_rule": "High >= 30 postings, Medium 10-29, Low < 10",
    }


# How people write a currency. Used to VERIFY the model's claim that the user asked for one,
# so a currency the model merely inferred from the location is never saved as a preference.
CURRENCY_WORDS = {
    "USD": ("usd", "$", "us dollar", "us dollars", "dollars"), "EUR": ("eur", "€", "euro", "euros"),
    "GBP": ("gbp", "£", "pound", "pounds", "sterling"), "INR": ("inr", "₹", "rupee", "rupees"),
    "CAD": ("cad", "canadian dollar"), "AUD": ("aud", "australian dollar"), "NZD": ("nzd",),
    "SGD": ("sgd", "singapore dollar"), "CHF": ("chf", "swiss franc", "francs"), "PLN": ("pln", "zloty", "złoty"),
    "BRL": ("brl", "real", "reais", "r$"), "MXN": ("mxn", "peso", "pesos"), "ZAR": ("zar", "rand"),
}


def currency_mentioned(code: str | None, texts: list[str]) -> bool:
    """True if one of `texts` names currency `code` as a whole word or symbol."""
    if not code:
        return False
    words = CURRENCY_WORDS.get(code.upper(), (code.lower(),))
    for text in texts:
        lowered = f" {text.lower()} "
        cleaned = "".join(ch if ch.isalnum() or ch in "$€£₹" else " " for ch in lowered)
        padded = f" {' '.join(cleaned.split())} "
        if any((f" {w} " in padded) if w.isalpha() or " " in w else (w in lowered) for w in words):
            return True
    return False


def share_of(part: int, whole: int) -> float:
    """A share rounded half-up to whole percent (0.405 -> 0.41), so the brief's text, the
    Markdown and the web UI all print the same percentage."""
    return int(part * 100 / whole + 0.5) / 100 if whole else 0.0


# A pay range from fewer than 5 figures is anecdote, not a benchmark: no band below this.
MIN_PAY_SAMPLE = 5

# Legal-form words that make one employer look like two ("Oracle" vs "Oracle Corporation").
LEGAL_SUFFIXES = {"inc", "llc", "ltd", "limited", "corporation", "corp", "co", "plc", "gmbh", "ag",
                   "pvt", "private", "pty", "llp", "lp", "sa", "bv", "company"}


def employer_key(name: str) -> str:
    """'Oracle Corporation' and 'ORACLE, Inc.' -> 'oracle' (word-level, no pattern matching)."""
    words = [w.strip(".,()&'") for w in name.casefold().replace(",", " ").split()]
    words = [w for w in words if w]
    while len(words) > 1 and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    return " ".join(words)


def salary_band_from_stats(stats: dict) -> dict | None:
    """Recommended band = middle 50% of employer-disclosed pay; Adzuna estimates only as a fallback."""
    sal = stats["salary"]
    for key, basis in (("disclosed", "middle 50% of employer-disclosed pay"),
                       ("adzuna_estimated", "middle 50% of Adzuna salary estimates (employers did not disclose)")):
        dist = sal.get(key)
        if dist and dist["count"] >= MIN_PAY_SAMPLE:
            return {"currency": sal["currency"], "period": "year", "low": dist["p25"], "high": dist["p75"],
                    "basis": f"{basis}, n={dist['count']}"}
    return None


def display_strings(stats: dict) -> dict[str, str]:
    """Human-formatted versions of the key numbers, so the writer never prints 900000.0 or 0.093."""
    sal = stats["salary"]
    ccy = sal["currency"]
    out = {
        "relevant_postings": f"{stats['relevant_postings']:,}",
        "market_total": f"{stats['total_available_in_market']:,}",
        "posted_last_7_days": f"{stats['recency']['posted_last_7_days']}",
        "disclosure_share": f"{sal['disclosure_share']:.0%}",
        "top5_employer_share": f"{stats['top5_employer_share']:.0%}",
    }
    for key in ("disclosed", "adzuna_estimated"):
        d = sal.get(key)
        if d:
            out[f"{key}_median"] = f"{ccy} {d['median']:,.0f} (n={d['count']})"
            if d["count"] >= MIN_PAY_SAMPLE:  # a middle-50% range from a handful of values is not a range
                out[f"{key}_middle_50"] = f"{ccy} {d['p25']:,.0f} - {ccy} {d['p75']:,.0f}"
    for s in stats["top_skills"][:8]:
        out[f"skill {s['skill']}"] = (f"{s['postings']} postings ({s['share_of_skill_postings']:.0%} of the "
                                      f"{stats['postings_listing_skills']} postings that list skills)")
    return out


# ------------------------------------------------------------------ numeric grounding
# Small numbers that are part of ordinary phrasing ("top 5 employers", "middle 50%", "last 7 days").
PHRASING_NUMBERS = {1.0, 2.0, 3.0, 5.0, 7.0, 25.0, 30.0, 50.0, 75.0, 100.0}


def collect_numbers(obj) -> list[float]:
    if isinstance(obj, bool):
        return []
    if isinstance(obj, (int, float)):
        return [float(obj)]
    if isinstance(obj, dict):
        return [x for v in obj.values() for x in collect_numbers(v)]
    if isinstance(obj, (list, tuple)):
        return [x for v in obj for x in collect_numbers(v)]
    return []


def allowed_numbers(stats: dict) -> set[float]:
    """Every figure the writer may quote: each stat value, its rounded forms, and shares as %."""
    out = set(PHRASING_NUMBERS)
    for v in collect_numbers(stats):
        out |= {v, float(round(v)), round(v, 1)}
        if 0 < v <= 1:  # a share -> percentage forms
            out |= {float(round(v * 100)), round(v * 100, 1)}
    return out


def numbers_in_text(text: str) -> list[float]:
    """Numbers written in prose, e.g. '1,450,000', '57%', '9.4'. Splits on spaces and strips
    punctuation; no pattern matching."""
    found = []
    for token in text.replace("\u2013", " ").replace("-", " ").replace("/", " ").split():
        core = token.strip("()[]{}.,;:!?%\"'")
        if core[:1].isdigit() or core[:1] == ".":
            try:
                found.append(float(core.replace(",", "")))
            except ValueError:
                pass
    return found


def ungrounded(text: str, allowed: set[float]) -> list[float]:
    return [n for n in numbers_in_text(text) if n not in allowed and round(n, 1) not in allowed]
