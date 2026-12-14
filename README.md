# Talent Market Scout

A human-in-the-loop AI agent, built with **LangGraph** and **LangChain**, that turns a hiring request such as *"Data Analyst, Bangalore"* into an evidence-backed talent market brief. The brief covers how many jobs are open, what they pay, which skills employers want, and how hard the role will be to hire.

- **Backend:** Python, LangGraph `StateGraph`, LangChain tools, Pydantic, FastAPI
- **Jobs data:** [Adzuna API](https://developer.adzuna.com/) (live postings)
- **LLM:** Groq (`gpt-oss-120b`) for reasoning, Gemini Flash-Lite for bulk classification, each the other's fallback. Anthropic and OpenAI work by changing env vars.
- **UI:** Next.js (App Router, TypeScript, plain CSS)

---

## What it does

1. **Intake.** An LLM reads the request into a typed `RequestAssessment` (role, location, country, seniority, currency) and decides whether it is clear enough to search.
2. **Clarify (human-in-the-loop).** If the request is ambiguous ("Engineer, Texas"), the graph **pauses** with `interrupt()` and asks 1–3 targeted questions. Your answers resume the **same thread** with `Command(resume=...)`. If an answer is still vague, the agent asks one sharper follow-up and then proceeds on a recorded assumption.
3. **Plan.** The LLM drafts a `SearchPlan`: title variants, location, date window and target counts. It also writes a **relevance rubric**: what the job actually does, which titles count as the role, and which adjacent roles do not (for "Data Analyst": Business Analyst, Data Engineer and others). An optional **second pause** lets you approve or edit the plan.
4. **Fetch (tool calling).** The model decides how to call the `search_jobs` tool (Adzuna, title search). Repeated searches are skipped. Postings are normalised and de-duplicated.
5. **Classify in parallel.** New postings are split into batches and fanned out with LangGraph's **`Send` API**. Against the rubric, the classifier labels each posting *exact / synonym / adjacent / different*, writing a short reason first. It also extracts skills and any pay stated in the text, with its period.
6. **Enough of the right postings?** This is decided on *classified* postings, not raw search hits. If there are too few, the agent broadens the search (wider dates and radius, then the whole country) **at most twice**, classifying only the new postings, and then says so in the brief.
7. **Merge skills, compute in code.** One LLM call merges skill spellings into a taxonomy ("MS Excel" = "Excel"). Python then computes counts, recency, employers, the pay median and middle 50%, and skill shares, so **every number traces back to posting ids**.
8. **Write the brief.** Pydantic structured output gives the summary, insights with confidence tags, recommendations, a hiring outlook and run notes. A **numeric grounding check** rejects any figure that is not in the computed stats. The brief is saved as JSON and as Markdown.

The full reliability design, with a table of every failure mode and how it is handled, is in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

### The graph

```mermaid
graph TD
    START([start]) --> intake
    intake -- clear --> plan_search
    intake -- ambiguous --> clarify["clarify ⏸ interrupt()"]
    intake -- "model down / no role or place to search" --> write_brief
    clarify -- "Command(resume=answers)" --> intake
    plan_search -- review on --> review_plan["review_plan ⏸ interrupt()"]
    plan_search -- review off --> fetch_postings
    review_plan --> fetch_postings
    fetch_postings -- "Send × N (new postings)" --> analyse_batch
    fetch_postings -- "nothing new" --> assess_coverage
    analyse_batch --> assess_coverage
    assess_coverage -- "too few & retries < 2" --> broaden_search
    broaden_search --> fetch_postings
    assess_coverage -- "enough / retries used" --> normalise_skills
    normalise_skills --> aggregate
    aggregate --> write_brief
    write_brief --> END([end])
```

The same graph, drawn by LangGraph from the compiled app (dotted lines are conditional edges):

<img src="docs/graph.png" alt="Compiled LangGraph graph" width="420">

Redraw it after changing the graph:

```bash
python -c "from scout.agent.graph import build_graph; open('docs/graph.png','wb').write(build_graph().get_graph().draw_mermaid_png())"
```

### State (`scout/agent/state.py`)

| Field | Written by | Purpose |
|---|---|---|
| `request_text`, `request_options`, `user_id`, `review_plan` | caller | The input: free text, optional form fields, memory namespace (intake reads remembered preferences from the Store under it), second-pause switch |
| `assessment` | intake | `RequestAssessment`; rewritten on every intake pass |
| `clarifications`, `clarify_rounds` | clarify | Q&A history and the count of pauses (capped at 2) |
| `plan` | plan / review / broaden | The `SearchPlan` in force (what the user approved or edited goes into `assumptions`) |
| `search_round` | broaden | 0 = first fetch, 1–2 = broadened retries |
| `postings`, `total_available`, `tool_calls` | fetch | De-duplicated postings and market size |
| `search_log` *(append)* | fetch | One row per tool call, for traceability |
| `batch_results` *(append)* | analyse_batch | Each parallel branch appends its verdicts. They accumulate over broadened rounds, which is why it needs a reducer |
| `relevant_count` | assess_coverage | Postings the classifier accepted; drives the "enough?" decision |
| `skill_map` | normalise_skills | Raw skill spelling → canonical name |
| `stats` | aggregate | All the numbers, computed in code |
| `brief`, `brief_markdown` | write_brief | The final output |
| `warnings`, `assumptions` *(append)* | any | Shown in the brief's run notes |

### Design decisions worth knowing

- **The LLM judges, code counts.** No regex or keyword lists make judgements. The LLM decides relevance, skills and stated pay per posting. Python does the maths. The writer only phrases findings from the stats JSON. After the writer runs, code **caps each insight's confidence by its sample size**, clamps `postings_behind_it`, drops posting ids and skills that are not in the data, and checks that every number in the text exists in the stats (one repair round, then the sentence is removed).
- **Measured, not assumed.** `python -m evals.relevance` runs the classifier on 49 hand-labelled real postings, 22 of them Data Analyst roles and 27 adjacent roles. Current result: **98% accuracy, 95% precision, 100% recall, 100% run-to-run agreement** on the role-or-not decision.
- **Failure is explicit.** A batch the model cannot answer is split and retried. Postings that still have no verdict are **left out and counted**, never guessed. A client-side rate limiter keeps calls under the provider's per-minute limit. On a 429 the agent waits the few seconds the provider asks for, or, when the daily quota is used up, it switches to the fallback model. If no model answers at all, or no supported location is agreed, the brief says so and nothing is guessed.
- **The tool returns `content_and_artifact`.** The model sees a short JSON summary (count, sample titles, errors) while the full postings go into graph state as the tool's artifact. Hundreds of descriptions never pass through the fetch model's context.
- **Deterministic broadening.** Retries are predictable and explainable: retry 1 doubles the date window and adds a 50 km radius. Retry 2 searches the whole country.
- **Confidence thresholds:** **High** ≥ 30 postings, **Medium** 10–29, **Low** < 10. Below 10 postings, one or two unusual ads can swing a median. From 30 up, the middle-50% range is reasonably stable.
- **Salary handling.** Adzuna fills missing salaries with its own estimate (`salary_is_predicted=1`). Those are kept **separate** from employer-disclosed pay. A band needs at least 5 figures. Employer-disclosed pay is used first; Adzuna estimates are the fallback. With fewer figures than that, the brief publishes no range and says why. Pay written in the ad ("12–18 LPA", "$45/hr") is read by the LLM with its period and annualised. Otherwise Adzuna's salary fields are used, and Adzuna reports those as annual. Implausible values are dropped and counted.
- **Hiring outlook.** Postings measure demand, not candidate supply. The outlook reasons from demand intensity (volume, recency, number of employers) and how specialised the skills are, and the prompt says so.

## Requirements checklist

| PDF requirement | Where |
|---|---|
| `StateGraph` with typed state | `scout/agent/graph.py`, `scout/agent/state.py` |
| `interrupt()` + `Command(resume=...)` | `agent/nodes/request.py: clarify`, `agent/nodes/planning.py: review_plan`; resumed in `scout/agent/runner.py` |
| Checkpointer (`MemorySaver`) | `build_graph()` |
| Conditional edges for both decisions | `route_after_intake` (clarify or skip), `route_after_coverage` (enough or fetch again) |
| Jobs API as a `@tool` bound to the model | `scout/tools/search_jobs.py`, `agent/nodes/search.py: fetch_postings` (`bind_tools`) |
| Pydantic structured output | `scout/agent/schemas.py`, `scout/llm/client.py: structured_call` |
| More than 200 postings → batches | `route_after_fetch` → `Send("analyse_batch", …)` |
| Retry at most twice, then say so | `broaden_search`, warning in `assess_coverage` |
| **Good to have:** web UI that handles the pause | `web/` (Next.js) + `scout/api/server.py` |
| **Good to have:** second pause to approve or edit the plan | `review_plan` |
| **Good to have:** parallel batches with `Send` | `route_after_fetch` |
| **Good to have:** retries / fallback on malformed output | `scout/llm/client.py: structured_call` (repair loop, fallback model, rate-limit circuit breaker), batch splitting in `analyse_batch` |
| **Stretch:** long-term memory with a LangGraph `Store` | `scout/agent/memory.py` (SQLite `Store`, remembers currency) |

## Setup

You need Python 3.11+ and Node 20+.

### 1. Keys

- **Adzuna:** sign up at <https://developer.adzuna.com/> (free) and copy the *App ID* and *App Key*.
- **Groq:** create a key at <https://console.groq.com/keys> (free). `gpt-oss-120b` handles the reasoning calls in about a second each.
- **Gemini:** create a key at <https://aistudio.google.com/apikey> (free tier). `gemini-3.5-flash-lite` classifies the postings (`FAST_MODEL`), because Groq's free tier allows only 8,000 tokens a minute.
- Model names can carry their provider (`groq:openai/gpt-oss-120b`, `google_genai:gemini-3.1-flash-lite`), so `FALLBACK_MODEL` can mix providers. When one model is busy or out of quota, the next one answers.

```bash
cp .env.example .env      # then paste your keys into .env
```

### 2. Backend

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
uvicorn scout.api.server:api --reload --port 8000
```

### 3. Web UI

```bash
cd web
cp .env.local.example .env.local
npm install
npm run dev               # open http://localhost:3000
```

### Command line (no UI)

```bash
python -m scout.cli "Data Analyst, Bangalore" --out samples/01_data_analyst_bangalore
python -m scout.cli "Engineer, Texas" --review-plan --out samples/02_engineer_texas
```

The CLI asks clarifying questions in the terminal. With `--out` it saves `brief.json`, `brief.md`, `postings.json` (every posting with its id, URL, classifier verdict and reason, and extracted skills, for traceability) and `run_log.md` (questions, answers and every tool call).

### Tests

```bash
pytest -q
```

31 offline tests use a scripted fake LLM and a fake Adzuna API (`tests/conftest.py`), so they need no keys. They cover:

- the clear path, the clarifying pause and resume, and a vague answer causing a second round;
- plan editing, and broadening capped at two retries, where a broadened round classifies only the new postings;
- more than 100 postings batched in parallel, and relevance coming from the classifier;
- the jobs API being down, and a failing classifier being reported rather than guessed;
- currency memory across runs, and a country's default currency **not** being remembered;
- pay annualisation, numeric grounding, and merging employer spellings ("Oracle" and "Oracle Corporation");
- honest stops: the LLM fully down, a nonsense request, or a location outside the supported countries end in a brief that says nothing was searched, never in a guessed market;
- tool argument validation (a country name as `where`) and paging;
- the fallback chain on spent quotas, a currency counted as chosen only when the user wrote it, and the rule-based brief when the writer model is down.
- the HTTP API: background runs, polling, both pauses and error reporting.

### Evaluating against real data (uses API quota)

```bash
python -m evals.relevance --repeat 2   # relevance classifier vs 49 hand-labelled real postings
python -m evals.scenarios          # 12 real end-to-end requests -> evals/SCENARIO_REPORT.md
```

The scenarios cover five countries and currencies, a market with more than 200 postings, vague and nonsense requests, an unsupported country, a niche role and a remote role. The latest report is committed in `evals/SCENARIO_REPORT.md`. A second, held-out set (`--file unseen.json`) uses 12 requests the agent was never tuned on, across 9 countries and 9 currencies. It includes blue-collar roles and non-English markets (Paris, São Paulo, Warsaw, Amsterdam, Mexico City), and all 12 pass (`evals/REPORT_unseen.md`).

## Deploying

The backend and the web UI deploy separately. The browser only talks to the web UI, which forwards `/api/*` to the backend, so no CORS setup is needed in the browser.

**1. Backend on Render.** New → Blueprint → pick this repo. `render.yaml` sets the build and start commands, Python 3.12 and the health check. Render asks for `GOOGLE_API_KEY`, `ADZUNA_APP_ID`, `ADZUNA_APP_KEY` and `FRONTEND_ORIGINS` (your Vercel URL). Check `https://<your-render-app>.onrender.com/api/health`: it should show `"ok": true` and `"missing": []`.

**2. Web UI on Vercel.** New Project → import this repo → set **Root Directory** to `web`. Add the environment variable `BACKEND_URL=https://<your-render-app>.onrender.com` (no trailing slash) before the first deploy. The proxy address is fixed at build time, so redeploy if you change it.

**On Render's free plan**, the server sleeps after 15 minutes without traffic. The first request after that takes about a minute while it wakes. A restart also loses paused runs and the saved preferences, because both live on the instance. Open the health URL a minute before a demo.

## Project layout

```
scout/                   the Python backend
  agent/                   the LangGraph agent
    graph.py                 the StateGraph: nodes, edges, routing
    state.py                 the typed graph state
    nodes/                   one file per stage of the pipeline
      request.py               intake, clarify (pause)
      planning.py              plan_search (+ relevance rubric), review_plan (pause)
      search.py                fetch_postings (tool calling), broaden_search
      classify.py              analyse_batch (parallel, Send), assess_coverage
      statistics.py            normalise_skills (taxonomy), aggregate
      brief.py                 write_brief + checks that every number is real
    schemas.py               Pydantic models (LLM outputs + final brief)
    prompts.py               every prompt in one place
    runner.py                start / resume helpers shared by the CLI and the API
    memory.py                long-term memory (LangGraph Store)
  llm/client.py            model setup, rate limiter, retries, fallback models
  tools/
    search_jobs.py           the search_jobs @tool the model calls
    adzuna.py                Adzuna HTTP client: retries, cleaning, de-duplication
  analysis/
    metrics.py               every number: pay, skills, demand, confidence, number checks
    markdown.py              brief -> Markdown
  api/server.py            FastAPI for the web UI (background runs, live polling)
  cli.py                   terminal interface
  config.py                settings from .env
  netfix.py                prefer IPv4 (avoids 30 s stalls on broken IPv6)
evals/                 measuring the agent on real data
  relevance.py           classifier accuracy vs hand-labelled postings
  scenarios.py           12 real end-to-end requests -> SCENARIO_REPORT.md
  data/                  labelled postings and scenario definitions
tests/                 offline tests (fake LLM + fake jobs API, no keys)
web/                   Next.js UI
samples/               two real runs
docs/                  architecture and reliability design, demo script
WRITEUP.md             one-page write-up
render.yaml            backend deploy on Render (see Deploying)
```

## Known limitations

- **Adzuna descriptions are snippets** (about 500 characters), so skills mentioned only further down a full job description are missed. Skill shares are therefore a lower bound.
- **Demand, not supply.** The outlook infers difficulty from postings. There is no candidate-side data such as applicant counts or profiles.
- **Pay disclosure is rare** in Indian postings (often under 10%), so salary bands are frequently Low confidence or absent. The brief says so rather than filling the gap.
- **Currency conversion** uses static, approximate FX rates (`analysis.FX_PER_USD`), and the brief flags it when they are used.
- **Relevance** is judged by an LLM classifier (measured at 98% on the eval set). Grey-zone titles such as "Data Science Analyst" can still go either way. Every verdict and its reason is saved in `postings.json` for audit.
- **Paused runs live in memory** (`MemorySaver`) and are lost if the server restarts. Swap in `SqliteSaver` for persistence.
- Only the 19 countries Adzuna covers are supported.
- **Speed depends on free tiers.** A brief usually takes 30–60 s, and about 2 minutes for a big market or when Gemini answers 503 "high demand" (measured: Data Analyst, Bangalore, 122 s with Gemini overloaded; intake and planning took 4 s on Groq). Calls are limited to 3 at a time because more drew those errors (measured: 265 s at 8 at once, 83 s at 3).
