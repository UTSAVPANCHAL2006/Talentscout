# Talent Market Scout: write-up

## Architecture

The agent is one LangGraph `StateGraph` with eleven nodes and two routing decisions. These are drawn as edges, not buried in code:

`intake → (clear?) → plan_search → [review_plan] → fetch_postings → analyse_batch ×N (Send) → assess_coverage → (enough?) → normalise_skills → aggregate → write_brief`

The state is a `TypedDict` that holds plain dicts, so every checkpoint serialises cleanly. Fields owned by one node are overwritten. Logs that several writers touch (`search_log`, `batch_results`, `warnings`, `assumptions`) use an `operator.add` reducer. That reducer is what makes the parallel fan-out safe: each `Send` branch appends its own batch, and verdicts accumulate across broadened rounds, so a retry only classifies the new postings.

The main structural choice is the split between **what the LLM decides and what code computes**. The LLM handles judgement: reading an ambiguous request, writing a relevance rubric for the role (what the job does, which adjacent roles do not count), deciding which tool calls to make, classifying each posting against that rubric with a reason, merging skill spellings, and phrasing the brief. No regex or keyword lists make judgements. Python does every number: the median, the middle 50%, the share of postings that disclose pay, skill counts once per posting, and recency. The writer node receives the stats as JSON and must quote from it. Afterwards, guardrails cap each insight's confidence by its sample size, remove any posting id or skill that is not in the data, and check that every number in the text exists in the stats (one repair round, then the sentence is dropped). That is how "every number traces back to real postings" is enforced rather than hoped for.

Tool calling is real, not decorative. The model decides the `search_jobs` arguments and how many pages to fetch. The tool uses `content_and_artifact`, so the model reads a compact summary (count, sample titles, errors) while the full postings go into state. This keeps the fetch loop cheap and stops the model from ever "seeing" data it might hallucinate from.

**Reliability is measured.** The "enough postings?" decision uses the classifier's verdicts, not raw search hits, so the agent broadens only when there are too few postings of the *right* job. `python -m evals.relevance` scores the classifier on 49 hand-labelled real postings: 96% accuracy, 95% precision and 95% recall, with 98% agreement between two runs. When the model fails, the run degrades visibly. A client-side limiter keeps calls under the provider's per-minute limit. A 429 is read for its retry time: the agent waits out a per-minute limit, and skips a model whose daily quota is spent in favour of the fallback. A failing batch is split and retried, and postings that still have no verdict are excluded and counted, never guessed. If no model answers, or no supported location is agreed after two rounds, the brief says exactly that instead of searching a guessed market. `python -m evals.scenarios` runs 12 real requests to check all of this: five countries, more than 200 postings, vague, nonsense and unsupported inputs, and a niche role.

## Human-in-the-loop

There are two pauses, both using `interrupt()` and a checkpointer.

1. **`clarify`.** It runs when `intake` judges the request ambiguous ("Engineer" could be several job families, "Texas" could be a state or a city). It sends 1–3 questions to the UI or CLI. The caller resumes with `Command(resume={question: answer})`. The node re-runs from its start, receives the answers as `interrupt()`'s return value and appends them to `clarifications`. The edge then goes **back to `intake`**, which re-assesses the request with the answers. This loop is how a vague answer ("not sure") gets one sharper follow-up. After two rounds the agent stops asking, proceeds on the most common interpretation and records it under `assumptions`.
2. **`review_plan`** (optional). The user approves the search plan or edits fields. Edits are validated against the `SearchPlan` Pydantic model, and an invalid edit is rejected with a warning instead of crashing the run.

Because the code before `interrupt()` re-runs on resume, both nodes have no side effects before the pause. In the web app each HTTP request runs the graph until it pauses or ends. The thread id is the only thing the browser keeps.

## Failure modes (honest)

- **Skill coverage is a lower bound.** Adzuna returns description snippets of about 500 characters, so skills listed late in a job description are missed.
- **The hiring outlook is inferred from demand only.** With no candidate-supply data, "Hard to fill" really means "niche or heavily demanded", not "few candidates exist".
- **Relevance can still go either way on grey-zone titles** such as "Data Science Analyst". The eval set is small (49 postings, one role). Every verdict is saved with its reason in `postings.json` so it can be audited.
- **Pay is rarely disclosed** in some markets (under 10% in Bangalore), so the band is often Low confidence or absent. The brief says so.
- **Adzuna's own salary estimates** are clearly separated, but when they are the only pay data, the band is only as good as Adzuna's model.
- **Static FX rates** are used when a brief is converted to another currency.
- **Paused runs are in memory.** A server restart loses them (`MemorySaver`).
- **Free-tier LLM quotas are tight.** Gemini 3 Flash allows only 20 requests a day, so Flash-Lite is the default model. Some wording quality is traded for being able to run many briefs a day.

## What's next

- Fetch full job descriptions for a sample of postings, to measure how much skill coverage the snippets miss.
- Add a supply signal, for example candidate-side data or historical time-to-fill, so the outlook is not inferred from demand alone.
- Use a persistent checkpointer (`SqliteSaver`/Postgres) and stream node progress to the UI with server-sent events.
- Grow the eval set to more roles and countries, run it in CI, and add an end-to-end check of salary bands against hand-read postings.
- Compare briefs over time ("demand up 18% since last month") using the Store.
