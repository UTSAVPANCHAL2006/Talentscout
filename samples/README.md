# Sample runs

Each folder holds one real run made with `python -m scout.cli ... --out samples/<name>`:

| File | What it is |
|---|---|
| `brief.json` | The market brief, as structured output |
| `brief.md` | The same brief as readable Markdown |
| `run_log.md` | Questions the agent asked and the answers given, plus every `search_jobs` tool call |
| `postings.json` | Every posting fetched, with id, URL, the classifier verdict (`match`: exact / synonym / adjacent / different) and its `evidence` (the duties it judged on), plus the extracted skills, so each number can be traced |

- `01_data_analyst_bangalore/`: a clear request that goes straight through, with no pause.
- `02_engineer_texas/`: an ambiguous request that triggers the clarifying pause. The agent asks which kind of engineer and which part of Texas. The answers "Software engineer" and "Austin" are recorded in `run_log.md` and in the brief's run notes.

Bangalore shows the thin-pay path. Few Indian postings state pay, so the brief publishes **no** salary band and says why (fewer than 5 figures), instead of quoting a range built from 1 or 2 ads.
