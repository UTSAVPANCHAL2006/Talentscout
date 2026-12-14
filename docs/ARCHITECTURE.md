# Architecture and reliability design

This note explains how Talent Market Scout is built to give a brief a recruiter can trust,
and why each piece is there. Read it before the code.

## 1. What "reliable" means here

A customer success manager will forward the brief to a hiring client. So a brief is
reliable when:

1. **It is about the right job.** "Data Analyst" figures must not be mixed with Business
   Analyst or Data Engineer postings.
2. **Every number is true and traceable.** Each figure comes from real postings, and you can
   follow it back to posting ids.
3. **It says how sure it is.** Thin evidence is labelled Low, and missing pay data is
   called missing.
4. **It never fails silently.** API outages, model errors and empty markets still produce a
   brief that states what went wrong.
5. **It is repeatable.** The same request on the same data gives the same answer.

## 2. Core principle: the LLM judges, code counts

| Job | Who does it | Why |
|---|---|---|
| Understand the request, ask questions | LLM (`intake`) | Needs language understanding |
| Write the relevance rubric for the role | LLM (`plan_search`) | Knows which roles are adjacent |
| Decide which searches to run | LLM with a tool (`fetch_postings`) | The assessment asks for tool calling |
| Is this posting the target role? | LLM classifier, against the rubric | Titles are messy; keyword rules break |
| Which skills and stated pay are in the text? | LLM extraction | Free text, many formats ("12 LPA") |
| Merge skill spellings | LLM taxonomy step | "MS Excel" = "Excel" without alias lists |
| Counts, medians, percentiles, shares | **Code** (`scout/analysis/metrics.py`) | LLMs are bad at arithmetic |
| Confidence level | **Code rule**, the LLM may only lower it | Must not be overstated |
| Salary band | **Code** (middle 50% of disclosed pay) | It is a number |
| Wording of the brief | LLM (`write_brief`) | Then checked by guardrails |

There are no regex or keyword lists for judgements. Code only does maths and validation.

## 3. Pipeline

```
intake ──clear?──► plan_search ──► [review_plan] ──► fetch_postings (tool calls)
  ▲  └─no─► clarify (interrupt)                          │ Send × N (new postings only)
  └──────────┘                                           ▼
                         broaden_search ◄──no── assess_coverage ◄── analyse_batch (parallel)
                         (max 2 retries)            │ yes / retries used
                                                    ▼
                         normalise_skills ──► aggregate ──► write_brief ──► END
```

Key design decisions:

* **Recall first, precision second.** The search uses Adzuna's `title_only` on 2–4 title
  variants (high recall, no description noise). Precision then comes from the classifier.
  Excluding words at search time is not used, because Adzuna applies exclusions to the whole
  ad and silently drops good postings.
* **"Enough postings?" is decided on classified postings, not raw hits.** Broadening only
  happens when there are too few postings that really are the role.
* **Classification is incremental.** Each broadened round classifies only the new postings.
  Earlier verdicts are kept in `batch_results`, which is an append-only reducer.
* **The rubric is written once and shared.** The planner writes `role_definition`,
  `counts_as` and `does_not_count`. Every parallel batch is judged against that same text,
  so batches cannot drift apart.

## 4. Failure modes and how each is handled

| Failure | Mitigation | Where |
|---|---|---|
| Vague request ("Engineer, Texas") | Up to 2 clarify rounds, then recorded assumptions | `intake`, `clarify` |
| Search returns adjacent roles | 4-class classifier (exact / synonym / adjacent / different) with a reason written before the label | `analyse_batch` |
| Model returns invalid JSON | Pydantic validation, error fed back for repair (3 tries), then the fallback model | `scout/llm/client.py: structured_call` |
| A whole batch keeps failing | Split the batch in half and retry each half; postings still unclassified are **excluded and counted**, never guessed | `analyse_batch` |
| Model skips some posting ids | Skipped ids are re-sent once; ids the model invents are ignored | `analyse_batch` |
| Same search repeated by the agent | Skipped by search key, and the model is told so | `fetch_postings` |
| Too few postings | Deterministic broadening: wider dates and radius, then country-wide; at most 2 retries, then the brief says so | `broaden_search`, `assess_coverage` |
| Jobs API 429 / 5xx / timeout | Backoff retries; a 401 is reported, not retried | `jobs_api.fetch_page` |
| Re-posted ads | Dedupe by id and by title + company + city | `jobs_api.dedupe` |
| Pay in mixed periods | Pay stated in the text is read with its period; Adzuna fields are annual; Adzuna's predicted salaries are kept separate as estimates; implausible values are excluded and counted | `analysis.annual_pay` |
| Snippets too short to list skills | Skill share is reported against postings that list any skill, and the denominator is shown | `compute_stats` |
| Writer invents or inflates numbers | Numbers it may use are given ready-formatted; post-checks clamp sample sizes, cap confidence, drop unknown evidence ids and lead skills; a numeric grounding check rejects text with numbers not in the stats | `write_brief` |
| Writer model down | Rule-based brief from the same stats, marked as such | `simple_draft` |
| Rate limits from parallel batches | Concurrency cap on the fan-out, plus a client-side limiter per model (`LLM_RPM`, default 14/min) so the provider's limit is never hit | `runner` (`max_concurrency`), `llm._build` |
| LLM 503 / 504 / stuck call | 20 s timeout per call, no hidden SDK retry. A busy model is left after one failure and skipped by every caller for 20 s, so parallel batches go straight to the fallback; if every model was only busy, one more round after 2 s | `llm._build`, `scout/llm/client.py: structured_call` |
| LLM 429 | Reads the provider's "retry in Ns": a per-minute limit means wait and retry the same model; a daily quota means the model is skipped until it resets (circuit breaker) and the fallback answers | `scout/llm/client.py: structured_call` |
| One model's daily quota spent | `FALLBACK_MODEL` is an ordered chain; spent models are skipped until their reset time | `scout/llm/client.py: get_fallback_llms` |
| Model claims the user chose a currency | Saved as a preference only if the user's own words name it (code, symbol or name) | `analysis.currency_mentioned` |
| LLM fully down at intake | No guessing of role or country: the graph goes straight to a brief that says the model was unavailable and that nothing was searched | `route_after_intake`, `brief._no_search_brief` |
| Location outside Adzuna's countries, never resolved | After the clarifying rounds the run stops with a brief that lists the supported countries, instead of searching some other country | `route_after_intake` |
| Nonsense request, or "not sure" to every question | The intake model flags `role_known` / `location_known`. After the clarifying rounds the run stops honestly instead of inventing a role or a city | `RequestAssessment`, `route_after_intake` |
| Model stops fetching below the target | One reminder states the gap (have vs target vs market size); the tool reports `next_start_page` so the model can page deeper | `fetch_postings`, `search_jobs` |
| Thin pay data | No band from fewer than 5 figures; the no-band advice is written by code, not the model | `analysis.MIN_PAY_SAMPLE`, `write_brief` |
| Same employer under two spellings | Legal-form suffixes removed before counting ("Oracle Corporation" = "Oracle") | `analysis.employer_key` |
| Country name passed as a city (`where="United Kingdom"` returns 0) | Tool argument validation turns a country name into a country-wide search | `tools._where_or_none` |
| Network advertises IPv6 but cannot route it (30 s stall per call) | IPv4 addresses are tried first | `netfix.py` |

## 5. Determinism and cost

* Temperature is 0 everywhere.
* Two providers, so one busy provider doesn't stop a run. Groq `gpt-oss-120b` does the few
  reasoning calls (intake, plan, the tool loop, skill merge, brief): about 1 s each. Gemini
  3.5 Flash-Lite does the bulk classification (`FAST_MODEL`), because Groq's free tier allows
  only 8,000 tokens a minute and one batch of 20 postings uses about 6,500. The classifier was
  measured on Flash-Lite. Fallbacks: Gemini 3.5 Flash-Lite, then 3.1 Flash-Lite; classification
  tries Groq last. On Groq, structured output uses JSON-schema mode (function-call JSON broke on
  long answers).
* Posting volume is capped by `MAX_POSTINGS` (600). Postings are classified in batches of 20
  (`BATCH_SIZE`), 3 at once (`MAX_PARALLEL`). Measured on the Gemini free tier: 8 at once drew
  503s and 504s (Software Engineer, Austin: 265 s, 43 failed calls); 3 at once took 83 s with 8.
  The search tool's calls also run in parallel, spaced 0.4 s apart for Adzuna.
* A brief usually takes 20 to 60 seconds; a big market (200+ postings) takes 1 to 2 minutes.
  Gemini "high demand" 503s and 504s add time; each call times out at 20 s and a busy model is
  left for the fallback at once.

## 6. How we know it works

* **Unit and graph tests** (offline, with fakes) cover the pauses, retries, broadening limits,
  incremental classification, failure paths and guardrails.
* **Classifier eval** (`python -m evals.relevance`) runs the classifier on a labelled set of real
  postings. It reports accuracy, precision and recall for "is the target role", and the
  self-agreement between two runs.
* **Sample runs** (`samples/`) keep the full trace: the search log, every posting with its
  verdict and `evidence`, and the brief. A reviewer can audit any number.

## 7. Known limits

* Adzuna gives about 500-character snippets, so skill coverage is partial. The brief says so.
* Job postings measure demand, not candidate supply. The hiring outlook reasons from demand
  intensity and skill specialisation, and says that.
* Currency conversion uses static rates and is labelled.
