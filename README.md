# DocLens

Multimodal, agentic RAG over long PDF reports. Every answer cites its evidence, and
clicking a citation highlights the exact block on the PDF page.

**Live demo: [doclens-krpriyanshu.vercel.app](https://doclens-krpriyanshu.vercel.app)**

Pick a report and click **Compare all** next to an example question to see how the three pipelines
answer it. The free server sleeps when idle, so the first visit can take a minute or two.

## Results

80 hand-checked questions over two annual reports and a prompt-injection test report.
The same model answers in every pipeline, so only the evidence and the steps differ.

| Correct answers | A: Text only | B: Text + charts & tables | Agent: B + steps and `compute` |
|---|---|---|---|
| Text (15) | 13 | 14 | 14 |
| Table (20) | 16 | 17 | 17 |
| Chart (20) | 7 | 13 | 13 |
| Multi-step (10) | 3 | 2 | 7 |
| Unanswerable (12) | 11 | 11 | 11 |
| Prompt injection (3) | 3 | 3 | 3 |
| **All (80)** | **53 (66%)** | **60 (75%)** | **65 (81%)** |

The agent's gain over A is statistically solid (exact McNemar p = 0.008). The steps in between,
A to B (p = 0.09) and B to agent (p = 0.06), are not proven at this sample size. A and B are told
not to calculate, so multi-step questions favour the agent by design. Confidence intervals, error
causes and ablations are in [RESULTS.md](RESULTS.md).

## How it works

```
Ingestion (once per PDF, background)
  validate (PDF signature, size, pages, text layer)
  → parse text blocks with bounding boxes (PyMuPDF)
  → chunk (250–400 tokens, never crossing a page, keeping source boxes)
  → embed locally (bge-small via fastembed) → Chroma + BM25 + SQLite

Query
  hybrid retrieval (vector top-20 + BM25 top-20, fused with RRF, keep 8)
  → LLM answers in JSON with numbered citations (Gemini, Groq fallback; disk-cached)
  → citations returned with page, bounding boxes and page size
  → React viewer scales boxes from PDF points to pixels and highlights them
```

## Run it locally (Windows, PowerShell)

1. Copy `.env.example` to `backend/.env` and paste your free Gemini and Groq keys.
2. Check the model names your keys can use and set `ANSWER_MODELS` accordingly:
   ```powershell
   cd backend; .\.venv\Scripts\python.exe -m scripts.list_models
   ```
3. Start the backend (first run downloads the ~130 MB embedding model):
   ```powershell
   cd backend; .\.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
   ```
4. Start the frontend in a second terminal, then open http://localhost:5173:
   ```powershell
   cd frontend; npm run dev
   ```

## Tests

```powershell
cd backend; .\.venv\Scripts\python.exe -m pytest -q
cd frontend; npm run typecheck
```

## Agent and verifier

Multi-step questions ("by what percentage did profit grow?") can go to a LangGraph agent
(`backend/app/agent/`). A rule decides whether a question needs it. The agent searches, then
calculates through `compute`, a small arithmetic evaluator that only accepts numbers found in
the evidence they cite. The AI model never does the arithmetic.

Every answer then passes a rule-based verifier (`backend/app/verify/`): each number must appear in
the cited evidence or be a `compute` result. A failed check gets one retry, then a visible warning.

## Evaluation

80 hand-checked questions over two annual reports (Infosys 2025-26, Hindustan Unilever
2025-26) and a small fictional report with prompt-injection text: `backend/eval/benchmark.jsonl`.
Documents and their SHA-256 hashes are pinned in `backend/eval/documents.json`.

```powershell
cd backend
.\.venv\Scripts\python.exe -m eval.run --all --max-live 80   # live calls, cached to disk
.\.venv\Scripts\python.exe -m eval.grade                     # hand-grade text answers
.\.venv\Scripts\python.exe -m eval.run --all --offline        # cache only: zero API calls
```

Results go to `backend/eval/results/results.json` and `RESULTS.md` (byte-identical on rerun).

## Public demo

The web app is on Vercel and the API is a Docker container on Render, both on free plans.

- `python -m scripts.ingest_demo` builds the demo set on the laptop: three reports, their search
  vectors and saved answers to example questions. The server never ingests anything.
- Visitors can ask 10 live questions each and 30 in total per day. Uploads are off.
- Render's free server sleeps after 15 idle minutes, so the first visit waits for it to wake.
- CI runs the container with 0.1 CPU and 512 MB, the limits of the free plan.
- `backend/scripts/smoke_demo.py <url> --no-live` checks a running server.

The annual reports belong to Infosys Limited and Hindustan Unilever Limited. This is a student
project with no link to either company.

## Project layout

`backend/app/` holds the server, one folder per job (`ingest`, `retrieval`, `answer`, `agent`,
`verify`, `llm`); `backend/eval/` the benchmark; `frontend/src/` the web app. Choices made along
the way are in [DECISIONS.md](DECISIONS.md).
