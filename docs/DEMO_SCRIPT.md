# Demo walkthrough script (about 3 minutes)

The PDF asks for 2–3 minutes that walk through the graph and the code and explain the key design decisions. Record with Loom (screen + camera bubble), share it as "anyone with the link".

**Before recording**
- Open the live site (https://web-virid-sigma-76.vercel.app) one minute early so the Render backend is awake, and start the run in step 2 *before* you hit record if you want no waiting on camera. A run takes 1–2 minutes on the Gemini free tier.
- In the editor, open: `scout/agent/graph.py`, `scout/agent/state.py`, `scout/agent/nodes/request.py`, `scout/tools/search_jobs.py`, `scout/agent/nodes/classify.py`, `scout/agent/nodes/brief.py`, `scout/llm/client.py`.
- Keep a second browser tab on `https://talentscout-api-ta2c.onrender.com/api/health`.

---

**0:00 – 0:20 · The problem (on the live site's start screen)**
> "A customer success manager at Joveo gets asked: how competitive is this role here, what should we pay, which skills should the ad lead with. Today that takes hours and isn't traceable. Talent Market Scout turns one hiring request into a brief where every number comes from real Adzuna postings. It's a LangGraph agent with a Next.js UI, deployed on Vercel and Render."

**0:20 – 0:55 · The graph (`scout/agent/graph.py`, then `scout/agent/state.py`)**
Scroll the node list and the conditional edges.
> "It's one StateGraph with eleven nodes. The two decisions the brief asks for are conditional edges, not ifs hidden in nodes: `route_after_intake` — is the request clear, ask or skip; and `route_after_coverage` — enough relevant postings, or broaden and fetch again, at most twice. `clarify` loops back to `intake`, so a vague answer gets re-assessed. Classification fans out with the `Send` API. The state is a typed dict; the lists that parallel batches write use an add reducer, so nothing is lost."

**0:55 – 1:35 · Live: human in the loop (live site)**
Type "Engineer, Texas", tick *Review plan first*, submit. The pause card appears; the sidebar shows *Clarify — waiting for you*.
> "Engineer could be software or civil, Texas could be the state or one city, so the graph pauses with `interrupt()`. A MemorySaver checkpointer keeps the run, and my answers go back with `Command(resume=…)` on the same thread — it continues from the same point, it doesn't restart."
Answer "Software engineer" and "Austin". Show the plan-review pause briefly, approve it.
> "That's the second, optional pause: I can approve or edit the search plan before anything is fetched."

**1:35 – 2:05 · Tool calling and relevance (`scout/tools/search_jobs.py`, `scout/agent/nodes/classify.py`)**
> "`search_jobs` is a LangChain `@tool` bound to the model; the model picks titles, pages and how deep to go. The tool gives the model a short summary and puts the full postings into state, so raw data is never paraphrased. A title search pulls in look-alikes — a 'Data Analyst' ad can be procurement work — so every posting is classified against a role definition, reason first. The 'enough postings?' decision counts only real matches. On 49 hand-labelled postings that's 98% accurate."

**2:05 – 2:35 · The brief and why the numbers hold (finished brief on screen, then `scout/agent/nodes/brief.py`)**
Point at the stats, the pay range, one insight's confidence tag, and the run notes.
> "The LLM judges, code counts. Python computes the median, middle 50%, disclosure share in one currency and period, and skills once per posting with spellings merged. The writer only gets those numbers, and after it runs, code caps confidence by sample size — High needs 30 postings — drops made-up posting ids and rejects any number not in the stats. No band below five employer pay figures; it says so instead. The output is Pydantic, as JSON and Markdown."

**2:35 – 3:00 · Robustness, honestly (`scout/llm/client.py`, then the health tab)**
> "Failures are expected. Adzuna 429s and 5xx are retried with backoff. For the LLM: malformed output is fed back for a repair, a spent daily quota trips a circuit breaker to the fallback model, and a busy model is left after one failure. I measured this: on the free tier, eight parallel calls drew 503s and took 265 seconds; three took 83. The health endpoint shows the deployed commit and failed calls per model. What it gets wrong — skills from snippets only, an outlook from demand without supply data — is in the write-up. Thanks."
