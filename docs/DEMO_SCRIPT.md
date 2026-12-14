# Demo walkthrough script (2–3 minutes)

Record with Loom, or with QuickTime and then upload to YouTube as unlisted. Before you start, have the backend and the UI running, and open these files in your editor: `scout/graph.py`, `scout/nodes/classify.py`, `scout/nodes/brief.py` and `scout/tools.py`.

**0:00 – 0:20 · What it is**
"This is Talent Market Scout. A customer success manager types a hiring request and gets a market brief: demand, pay, skills and a hiring outlook, all backed by real Adzuna postings. It is a LangGraph StateGraph with a Next.js front end."

**0:20 – 0:55 · The graph (`scout/graph.py`)**
Show the nodes and edges.
"There are two routing decisions, both on conditional edges. `route_after_intake` decides: clarify, or skip straight to planning. `route_after_coverage` decides: enough postings, or broaden and fetch again, at most twice. Fetching fans out with the `Send` API, so classification batches run in parallel. `clarify` loops back to `intake`, which is how a vague answer gets one sharper follow-up question."

**0:55 – 1:30 · Live: the ambiguous request**
In the UI, type "Engineer, Texas". The pause appears, and the sidebar shows *Clarify* waiting.
"This is `interrupt()`. MemorySaver checkpoints the run, and my answers go back in with `Command(resume=...)` on the same thread."
Answer "Software" and "Austin", then show the brief.

**1:30 – 2:05 · Why it is the right job (`scout/nodes/classify.py`)**
"A keyword search pulls in the wrong jobs: for Data Analyst you also get Business Analysts and Data Engineers. So the planner writes a relevance rubric, and an LLM classifier judges every posting against it, writing a reason first. The 'enough postings?' decision counts only postings that really are the role. I measured the classifier on 49 hand-labelled real postings: 96% accuracy, 95% precision."
Optionally show `python -m scout.evals` and a few `match_reason` lines in `samples/01_.../postings.json`.

**2:05 – 2:35 · Why the numbers are trustworthy (`scout/nodes/brief.py`, `analysis.py`)**
"The LLM never computes numbers. Python computes the median, the middle 50% and the skill counts. After the writer runs, code caps each insight's confidence by its sample size: High needs 30 postings or more. It drops any posting id the model made up, and it rejects any number in the text that is not in the stats. Adzuna's estimated salaries are kept apart from disclosed ones."

**2:35 – 2:55 · Robustness and close**
"Tool calling: the model chooses the `search_jobs` arguments, and the tool returns a short summary to the model while the postings go into state. If the LLM rate-limits, a circuit breaker switches to the fallback model. If a batch fails, it is split and retried, and postings with no verdict are excluded, never guessed. `python -m scout.scenarios` runs 12 real requests across five countries, including nonsense and unsupported locations. Known limits, such as snippet-only skills and demand-only outlooks, are in the write-up."
