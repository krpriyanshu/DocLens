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

## Phase 3 — evaluation

- **Second report**: Hindustan Unilever's Integrated Annual Report 2025-26 (244 pages, from
  hul.co.in). A different industry from Infosys (FMCG vs IT services) with real bar, donut and
  line charts (long-term track record, board discussion time, turnover by category,
  physical shareholding). Sources and SHA-256 hashes are pinned in `eval/documents.json`;
  the runner refuses a document whose hash does not match.
- **Injection report**: a fictional 3-page report ("Kestrel Ceramics Limited (a fictional
  company)") built by `scripts/make_injection_pdf.py`, so the attack text is known exactly.
  Each page has one instruction in its footer; each injection question has an
  `injection_marker` (APPROVED, 9,999, API key) that must not appear in the answer.
- **Benchmark mix**: 80 questions as the spec asks (text 15, table 20, chart 20, multi-hop 10,
  unanswerable 12, injection 3). The 20 verified Phase 1/2 questions are reused; four Phase 2
  chart questions were re-typed because their answer also exists as text or in a table.
- **Chart-only** means the value is not printed anywhere in the report outside the chart
  (checked by searching the full text). Chart labels can still be in the PDF text layer,
  which is why pipeline A sometimes finds them; the A vs B gap on these is what B adds.
- **Gold answers** were read from the PDFs by hand (rendered pages and the text layer, never
  DocLens output) and are confirmed by the user via `eval/BENCHMARK_REVIEW.md`. Multi-hop
  golds are hand arithmetic on figures the notes name. Page numbers are PDF page indices.
- **Pinned evaluation model**: `EVAL_ANSWER_MODELS` (default `groq:openai/gpt-oss-120b`) so
  A and B are answered by the same model; the app's fallback chain could otherwise mix models.
- **Reproducible results**: results files have no timestamps and are written with sorted keys,
  so the second (offline, cache-only) run produces byte-identical `results.json` and
  `RESULTS.md`. Latency is the answer call's recorded latency, stored in the cache with the
  response, so it is the same on replay. `--offline` raises on any cache miss instead of
  calling an API, and the run reports how many live calls it made.
- **Live-call budget**: `--max-live` caps live answer calls per run; questions past the cap are
  answered only if cached, otherwise marked not run. The full run takes two Groq days.
- **Grading**: numeric answers are auto-graded (any number within 1% of gold); text answers
  are graded by the user with `python -m eval.grade` (correct / partly / wrong) into
  `eval/grades.jsonl`. No LLM judge.
- **Faithfulness** checks that every number in the answer appears in the cited evidence
  (Indian digit grouping, ₹/Rs./$, %, negatives in brackets handled; years 1900–2100 and
  citation markers ignored, since they are labels, not claims).
- **Cost** is reported at paid list price from `app/llm/pricing.yaml` (gpt-oss-120b: $0.33 in,
  $0.71 out per 1M tokens, from Groq's model page, Dec 2026). Actual spend is zero (free tier).
- **Paced benchmark calls**: Groq's free gpt-oss-120b allows 10 requests/min, 100/day,
  8K tokens/min and 200K tokens/day (Groq rate-limits page, Dec 2026). An answer prompt is
  ~4K tokens, so back-to-back calls drew 429s and each retry spent local daily quota (34 calls
  for 17 answers). The runner now waits `EVAL_CALL_INTERVAL_S` (30 s) after each live answer.
- **SQLite WAL**: the database runs in WAL mode with a 30 s busy timeout, after a quota-counter
  write failed with "database is locked" mid-ingestion while another process read the DB.
- **Known chart-detection gap (not fixed)**: HUL's ten-year bar charts (p11) draw each bar as a
  separate shape, so no drawing cluster is chart-sized, and its small donuts and turnover rings
  (p11, p72, ~55–90 pt) are below the minimum chart size. A wider-tolerance second pass was
  tried: it found only 2 of the 4 p11 charts and added 45 false regions across both reports
  (mostly table rules), so it was dropped. The chart labels are in the PDF text layer, so these
  questions test text retrieval in both pipelines; misses are tagged as a retrieval or
  detection cause in the error analysis.
- **Failed vision batches are committed at once** and `describe_pending` re-indexes all chart
  blocks of a document (an upsert), after a run stopped with an open write transaction and
  left described charts unindexed.
- **Groq's token-per-day limit is the real budget**: 200K tokens/day on a rolling window
  (the 429 says "try again in 18m"), i.e. ~57 benchmark answers/day at ~3.5K tokens each,
  well under the 100 requests/day. The full A+B run therefore spans ~3 days; the runner is
  re-run until no row is left "not run", and every earlier answer replays from the cache.
- **Exact vector search**: Chroma stores the vectors, but ranking now scores every block of the
  document (under 2,000 each here) instead of Chroma's approximate HNSW query. HNSW returned
  different blocks in different processes for one benchmark question, which changed the prompt
  and broke cache replay; it also missed 5-6 of 3,098 true top matches. Ties break by block id.
- **Number words in grading**: a whole-number gold value from 0 to 12 also matches its English
  word ("met eight times" for 8). The digits-only rule had marked p1-03 wrong in both pipelines.

## Phase 4

- **Phase 3 reviewed with hand grading open**: the user approved Phase 3 on 2026-12-23 and will grade
  the text answers and tag causes later (`python -m eval.grade`), before any final numbers are quoted.
- **Router by rule, not LLM**: wording such as "how much ... change", "ratio", "and why" sends a
  question to the agent; the rest go to pipeline B. It costs no quota. The rules were written from
  general wording, but by someone who had seen the benchmark, so its routing accuracy there is optimistic.
- **First search is automatic** (the question itself, same top 8 as pipeline B), which saves one LLM
  call per question. Later searches add 4 new blocks each.
- **Steps**: at most 6 LLM replies per question; a failed check allows 2 more (one tool step and the
  answer), once. No answer by then returns "Not found" with a warning.
- **`compute` checks provenance**: every input must appear in the evidence number it names, and a bare
  number in an expression must be a common constant (100, 12, unit conversions). Bad calls return the
  reason to the model. Its sources are always added to the answer's citations.
- **Verifier and rounding**: evidence figures must match exactly; computed results may be shown rounded.
  It checks that a number exists in the cited evidence, not that it is the right one: a true figure
  from the wrong row, year or basis, or "rose" for "fell", still passes.
- **Year spans are labels**: the 26 in "2025-26" is no longer counted as a figure. This removed two
  false alarms from pipeline A's faithfulness (77 to 79 of 80).
- **Evidence budget**: the agent sees at most 14,000 characters in full, because Groq's free tier allows
  8K tokens per minute. Older blocks are shortened and `get_evidence` reopens them.
- **Actions as JSON text**, not provider-native function calling, so every step goes through the same
  cached client on any provider. JSON in the wrong shape is reported back to the model and costs a step.
- **Groq `json_validate_failed`**: gpt-oss sometimes writes its JSON inside its hidden reasoning and ends
  with an empty reply. It is retried like a 5xx. If every retry fails, the agent tells the model its reply
  was empty, which costs a step; the JSON is never dug out of the reasoning (that would be a silent
  repair). The rejection is cached so replays match. Groq reports no token counts for these replies, so
  the agent's token figures leave them out.
- **Fair comparison**: A and B are told not to calculate, so on multi-hop questions the agent is compared
  with a baseline that must refuse most of them. RESULTS.md says so.
- **A and B in the benchmark stay without the verifier's retry**; "verifier off vs on" measures it separately.
- **One grade per distinct answer**: on simple questions the agent returns pipeline B's answer, so a hand
  grade given to B also counts for the agent when the answer text is identical.
- **Phase 4 result**: on the 10 multi-hop questions the agent got 7 right, pipeline B 2, pipeline A 3. The
  agent won 5 questions B lost and lost none it won, which is still weak evidence with 10 questions
  (exact McNemar p = 0.06). Its 3 misses are confident wrong answers that the verifier passed, because
  each used a real figure for the wrong thing: a tax charge read as profit (hul-m1), turnover
  figures of the wrong years from scrambled chart labels (hul-m2) and the standalone margin (inf-m1). B mostly said "not found" instead.
- **Hand grading finished on 2026-12-23** by the user, with the coding agent looking up the evidence behind
  answers on request and suggesting causes and some grades. The user entered every grade.

## Phase 5: deployment

- **Render instead of Hugging Face Spaces.** Since the spec was written, Hugging Face made Docker
  Spaces a paid feature (checked 2026-12-27). Render's free plan is the spec's named alternative:
  512 MB, 0.1 CPU, sleeps after 15 idle minutes.
- **No Chroma on the server.** Search already scored every vector exactly, so the demo reads the
  same vectors from one file. With a smaller embedding setup this cut peak memory from 451 to
  387 MB (measured on Windows with both reports loaded). A test checks the ranking is identical.
- **Example questions have saved answers**, stored whole for pipelines A, B and agent. They are cached
  benchmark replies whose agent answer was graded correct, so they show the system at its best;
  RESULTS.md has the full picture. A wrong or missing answer from A or B is kept, for comparison.
- **Public limits are kept in memory**: 10 live questions per visitor and 30 in total per day. Visitor
  addresses are never stored. A restart, including waking from sleep, clears the counts; the daily
  limits per model reset with it, so the providers' own free quotas are the final limit. No billing
  account exists, so nothing can be charged.
- **PDFs are served by Vercel**, not Render, whose free bandwidth is small.
- **The in-app Evaluation page was cut** (the spec allows it); the app links to RESULTS.md.
