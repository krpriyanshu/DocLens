# DocLens

Multimodal, agentic RAG over long PDF reports. Every answer cites its evidence, and
clicking a citation highlights the exact block on the PDF page.

> Status: **Phase 1** (text RAG with highlighted citations). Multimodal ingestion,
> evaluation, the agent and deployment follow in Phases 2–5.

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

## Project layout

See `CLAUDE.md` for the working rules and `DECISIONS.md` for choices made along the way.
