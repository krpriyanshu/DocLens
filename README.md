# DocLens

Multimodal, agentic RAG over long PDF reports. Every answer cites its evidence, and
clicking a citation highlights the exact block on the PDF page.

> Status: **Phase 4** (agent and verifier) built and benchmarked, awaiting review. Phases 1 (text
> RAG with highlighted citations), 2 (tables and chart descriptions) and 3 (evaluation) are
> done, with hand grading of the text answers still open. Deployment follows in Phase 5.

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

## Project layout

See `CLAUDE.md` for the working rules and `DECISIONS.md` for choices made along the way.
