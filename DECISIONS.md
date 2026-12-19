# Decisions

Choices made where the spec was ambiguous or silent. Newest at the bottom.

## Spec inconsistencies
- **Benchmark size is 80**, not 150: the per-type counts (15+20+20+10+12+3) sum to 80;
  the "150 questions" comment in the repo tree is a leftover.
- **3 injection questions**, as in the benchmark table (the Security section says 5).

## Phase 1
- **Model names carry their provider**: `ANSWER_MODELS=gemini:<model>,groq:<model>`.
  One list, tried in order, covers both providers.
- **Daily quota day follows Pacific time**, because Gemini resets at midnight PT.
  Groq resets on UTC, so its counter is slightly conservative.
- **The model cites evidence by number** (`[1]`, `[2]`) rather than by raw id; Python maps
  numbers to evidence ids. Small integers are copied more reliably than ids like `d3-p12-b4`.
- **No arithmetic in Phase 1**: the prompt forbids deriving new numbers until the
  `compute` tool exists (Phase 4).
- **`verified` in Phase 1** only checks that every cited number refers to real evidence;
  the number-level verifier arrives in Phase 4.
- **Token counts for chunking** are estimated as words x 1.3 (no tokenizer dependency).
- **Page rendering (PNG at 110 DPI)** is deferred to Phase 2, where crops and thumbnails need it.
- **Public limits** (uploads off, live-question caps) apply only when `PUBLIC_MODE=1`, so
  local development can upload PDFs. They are enforced in Phase 5.
- **Rotated pages**: highlight boxes assume unrotated pages; rotated pages may highlight
  in the wrong place. Rare in annual reports.
- **Duplicate uploads** (same SHA-256) return the existing document instead of re-ingesting.
- **Page limit raised to 400** (`MAX_PAGES`): the first benchmark report, the Infosys Integrated
  Annual Report 2025-26, has 384 pages. Keeping the whole real report beats trimming it.
- **Models (Dec 2026 probe)**: `gemini-2.5-flash` is retired for new keys; `gemini-3.5-flash-lite`,
  Groq `openai/gpt-oss-120b` and `qwen/qwen3.8-27b` answered. `gemini-3.8-flash` and
  `gemini-3.5-flash` were overloaded at probe time; re-probe them with `scripts/probe_models.py`.
- **Prices** in `pricing.yaml` are the providers' paid list prices, used only to report a
  hypothetical cost; actual spend is zero. Fill them from the pricing pages before Phase 3.
