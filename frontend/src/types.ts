// Mirrors backend/app/answer/schema.py and backend/app/api/documents.py.

export type DocStatus = "queued" | "parsing" | "describing" | "indexing" | "ready" | "failed";

export interface DocumentSummary {
  id: string;
  title: string;
  num_pages: number;
  status: DocStatus;
  is_demo: boolean;
}

export interface EvidenceCounts {
  text: number;
  table: number;
  chart: number;
  charts_pending: number;
  charts_skipped: number;
  charts_failed: number;
}

export interface DocumentStatus {
  id: string;
  status: DocStatus;
  progress: number;
  error: string | null;
  evidence: EvidenceCounts;
}

export type Pipeline = "A" | "B" | "C" | "agent";

/** A box in PDF points: [x0, y0, x1, y1], origin top-left. */
export type BBox = [number, number, number, number];

export interface Citation {
  n: number;
  evidence_id: string;
  page: number;
  type: "text" | "table" | "chart";
  bboxes: BBox[];
  page_size: [number, number];
  snippet: string;
}

export interface Computation {
  expr: string;
  result: number;
  /** Citation numbers its inputs came from. */
  evidence: number[];
}

export interface TraceStep {
  step: string;
  input: string;
  ms: number;
  detail: Record<string, unknown>;
}

export interface Usage {
  latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  model: string;
  cached: boolean;
}

export interface QueryResponse {
  answer: string;
  not_found: boolean;
  citations: Citation[];
  computations: Computation[];
  verified: boolean;
  warnings: string[];
  trace: TraceStep[];
  usage: Usage;
  retrieved_ids: string[];
}

export interface ChatTurn {
  id: string;
  question: string;
  pipeline: Pipeline;
  state: "pending" | "done" | "error";
  response?: QueryResponse;
  error?: string;
}

/** What the PDF viewer should show: a page and the boxes to highlight on it. */
export interface ViewerTarget {
  page: number;
  citation?: Citation;
  /** Changes on every click so the same citation can be re-focused. */
  nonce: number;
}
