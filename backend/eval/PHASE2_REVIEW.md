# Phase 2 review: chart questions (please verify)

Report: Infosys Integrated Annual Report 2025-26. Page numbers are **PDF pages** (the printed
page number is different). Gold values were read by an AI assistant from the rendered page images, not
from DocLens output. Please open each page and tick the box if the gold answer is right.

| ✓ | ID | PDF page | Question (short) | Gold answer | Where on the page |
|---|----|----------|------------------|-------------|-------------------|
| [ ] | p2-01 | 36 | Europe's revenue share, FY2026 | **32.1%** (29.8% in FY2025) | "Revenue distribution by geographical segments (in %)", dark bar over Europe |
| [ ] | p2-02 | 36 | Largest business segment, FY2026 | **Financial Services (FS), 27.9%** | "Revenue distribution by business segments (in %)", tallest dark bar |
| [ ] | p2-03 | 36 | Retail share, FY2026 | **12.9%** (13.5% in FY2025) | same chart, Retail pair; legend 2025 light / 2026 dark |
| [ ] | p2-04 | 38 | Consolidated capex on computer equipment, FY2026 | **₹1,524 crore** (52.0% of ₹2,931 crore) | "Capital expenditure on tangible assets", Consolidated, top bar |
| [ ] | p2-05 | 38 | Standalone capex on infrastructure, FY2025 | **₹336 crore** (24.9% of ₹1,351 crore) | same section, Standalone, lower (grey) bar |
| [ ] | p2-06 | 38 | Consolidated lease additions, buildings, FY2026 | **₹585 crore** (23.0% of ₹2,537 crore) | "Leases", Consolidated, top bar; also note table p338 |
| [ ] | p2-07 | 93 | Avg tenure of independent directors, 31 Mar 2026 | **5.1 years** | "Average tenure (in years)" under "...as on March 31, 2026" (the April 23 chart says 4.5) |
| [ ] | p2-08 | 120 | Shares from 1 pre-1986 share after the 2015 bonus | **4,096** | "Bonus issues and stock split" line chart, 2015 point |
| [ ] | p2-09 | 123 | Mutual funds' shareholding, 31 Mar 2026 | **21.73%** | "Category-wise shareholding" donut, Mutual Funds |
| [ ] | p2-10 | 27 | Basic EPS, FY2024 | **₹63.39** | "Basic earnings per share" bars; also the p17 ten-year table |

## Result (pipeline B vs A, same 10 questions, same answer model)

| | Passed | Notes |
|---|---|---|
| **A** (text only) | **3/10** | Gets the facts that are also written as text (p2-07, p2-09, p2-10) |
| **B** (text + tables + charts) | **7/10** | Cites the chart block on 8 questions |

B's three misses:
- **p2-08, p2-09**: the p120 and p123 charts are still *pending*: today's free vision quota ran
  out (Gemini at its daily cap; Groq's Qwen can't take large chart batches). Once the quota resets, run:
  `python -m scripts.describe_pending --doc d75fc5fe0`, restart the backend, then rerun
  `python -m eval.phase1_check --doc d75fc5fe0 --pipeline B --questions eval/phase2_charts.jsonl --out eval/results/phase2_charts_B.json`.
- **p2-06**: a real wrong answer. The model answered ₹318 crore from the *standalone* lease note
  (p224) although the question asks for consolidated. Phase 4's agent and verifier are meant to
  catch this kind of mix-up.

A pass needs all three: the gold number in the answer, a cited gold page, and a cited block that contains the gold number.
Details: `eval/results/phase2_charts_A.json`, `eval/results/phase2_charts_B.json`.
