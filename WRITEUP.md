# Talent Market Scout: write-up

## Architecture

One LangGraph `StateGraph` with eleven nodes. Both routing decisions are conditional edges, not code buried inside nodes:

`intake → (clear?) → [clarify] → plan_search → [review_plan] → fetch_postings → analyse_batch ×N (Send) → assess_coverage → (enough?) → broaden_search ↺ | normalise_skills → aggregate → write_brief`

The state is a `TypedDict` of plain, serialisable values. Fields that several writers touch (`batch_results`, `search_log`, `warnings`) use an `operator.add` reducer. This keeps the parallel `Send` fan-out safe, and it lets verdicts accumulate across broadened rounds, so a retry only classifies the new postings.

The key design choice is that **the LLM judges and code counts**. The LLM reads the request, writes a relevance rubric for the role, chooses the `search_jobs` tool calls, classifies each posting (exact, synonym, adjacent or different) and merges skill spellings. Python computes every number: medians, the middle 50%, the share of postings that disclose pay, skills counted once per posting, and recency. The writer only quotes those stats. Guardrails then cap confidence by sample size and reject any number that is not in the data, so every figure traces back to posting ids. The tool returns a short summary to the model and the full postings as an artifact into state, so the model never paraphrases raw data. No regex or keyword lists make decisions.

**Measured, not assumed.** The "enough postings?" decision counts classified postings, not raw hits. On 49 hand-labelled real postings, the classifier scores 98% accuracy and 100% recall, and gives the same verdict on every re-run. 24 real end-to-end requests pass, 12 of them held out, across 15 countries and 13 currencies.

## Human-in-the-loop

There are two pauses. Both use `interrupt()` and a `MemorySaver` checkpointer keyed by thread id.

1. **`clarify`** runs when `intake` finds the request ambiguous, for example "Engineer" or "Texas". The caller resumes with `Command(resume={question: answer})`. The answers are added to state and the edge returns to `intake`, which re-assesses the request. A vague answer therefore gets one sharper follow-up. After two rounds the agent proceeds on recorded assumptions. If it would have to *invent* the role or the place, it stops and says so instead.
2. **`review_plan`** (optional). The user approves or edits the plan. Edits are validated against the `SearchPlan` model, and an invalid edit is rejected with a warning.

No node has side effects before its `interrupt()`, because that code re-runs on resume. The web UI starts the run in the background, polls the live steps, and shows a form at each pause.

## Failure modes (honest)

- **Skills are a lower bound.** Adzuna returns snippets of about 500 characters, so skills listed late in an ad are missed.
- **The outlook is demand-only.** There is no candidate-supply data, so "Hard to fill" really means "niche or heavily demanded".
- **Grey-zone titles** ("Data Science Analyst") can go either way. The eval set covers one role. Every verdict is saved with its evidence in `postings.json` for audit.
- **Pay is rarely disclosed** in some markets (under 10% in Bangalore). With fewer than 5 pay figures the brief gives no band and explains why.
- **Adzuna's salary estimates** are kept apart, but when they are the only pay data the band is only as good as Adzuna's model. FX rates are static.
- **Paused runs live in memory.** A server restart loses them, and the UI tells the user to start again.
- **Free-tier quotas.** Groq does the reasoning calls and Gemini Flash-Lite the bulk classification; each provider is the other's fallback, so one busy provider slows a run instead of stopping it.

## What's next

- Fetch full job descriptions for a sample of postings, to measure how much skill coverage the snippets miss.
- Add a supply signal, such as candidate data or time-to-fill, so the outlook is not inferred from demand alone.
- Use a persistent checkpointer (Postgres), and stream progress with server-sent events.
- Grow the labelled eval set to more roles and countries, and run it in CI.
- Compare briefs over time ("demand up 18% since last month") using the Store.
