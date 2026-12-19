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

## Phase 2 (multimodal)

- **Tables need no vision call.** PyMuPDF `find_tables` gives the cell text of real (text-layer)
  tables; each table becomes `table` evidence in Markdown, titled with the text just above it,
  split by rows within the chunk size with the header row repeated. The Infosys report has
  ~470 tables on ~270 pages: describing them with a vision model would use weeks of free quota.
- **Chart candidates** are embedded images and clusters of vector drawings, filtered before
  any LLM call: at least 100x80 pt and 1-70% of the page; not mostly a detected table; text
  covers < 35% of the region (text boxes, quotes); for drawings, images cover < 50% (photo
  frames); < 2000 distinct colours at 40 DPI (photos); images that repeat on 3+ pages (logos)
  are dropped. On Infosys this leaves ~20 regions out of ~94 raw candidates. The floor was 2%
  of the page until it missed a small chart on a two-page spread (p27); at 1% a few portraits
  get through, which the vision model marks `photo` and they are skipped.
- **Minimum chart size** is 100 x 50 pt and 8,000 pt²: an 80 pt minimum height missed a
  wide, flat bar chart (Infosys p36 business segments, 503 x 69 pt).
- **Chart context**: drawing clusters often hold only the marks (a donut ring, bars). Each
  crop grows to take in short text lines (8 words or fewer) level with the chart and within
  60 pt; each label joins its nearest chart, so side-by-side charts keep their own labels.
  The vision prompt also gets the nearest short lines with words above the chart
  ("Leases / Standalone / Consolidated"). Without this the model titled the lease charts
  "capital expenditure", which led to a wrong answer citing a real chart.
- **One vision call per page**: all regions on a page go in one call (up to 3, the most
  Groq's Qwen accepts; more regions are split into further calls), with the page
  heading and the text inside each region as context. Text in images is treated as data.
- **Budget**: at most `VISION_MAX_CALLS_PER_RUN` (20) live vision calls per ingestion; cached
  calls are free and always replayed. Regions left over stay `pending`; ingestion still
  finishes and `scripts/describe_pending.py` resumes them later. The UI shows the pending count.
- **Non-informative figures** (`photo`, `logo`, `qr_code`, or `informative: false`) are stored as
  `skipped` and never become evidence.
- **Chart evidence** is text: title, summary and the values the model copied, with the crop's
  box as the highlight. The numbers are the model's reading of the image and can be wrong;
  Phase 4's verifier checks numbers against evidence text, not against the image.
- **Crops** are rendered at 150 DPI with a margin (20/50/20/60 pt) so titles and legends below
  bars are included; they live in `data/crops/{doc}/`.
- **Rate limits vs daily quotas**: a 429 that names a short wait (Groq's tokens-per-minute) is
  waited out (up to 65 s) and does not mark the model exhausted; a 429 that mentions a daily
  quota, or gives no wait time and no "per minute", marks it exhausted for the day. A message
  that says "per minute" with no wait time is waited out for 60 s. "Request too large" (the
  request alone is over Groq's per-minute allowance, e.g. Qwen's 1,000 output tokens/min)
  fails over to the next model straight away. So Groq's free Qwen is a fallback for small chart
  batches only; Gemini does the heavy vision work. Found when Groq's 8k
  tokens-per-minute limit wrongly retired Qwen after one burst.
- **Keys are `SecretStr`**, so they print as `**********` in reprs, logs and tracebacks; tests
  blank the real keys so a test can never make a live call.
- **Re-ingestion** (`POST /api/documents/{id}/reingest`, off in public mode) clears the document's
  blocks, visuals and crops and runs again; cached vision calls make it free.
- **Page thumbnails** are still not rendered: the viewer draws pages with pdf.js, so nothing needs them yet.
