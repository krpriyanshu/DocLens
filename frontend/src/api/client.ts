import type { DocumentStatus, DocumentSummary, Example, Pipeline, QueryResponse } from "../types";

export const API_URL: string = (import.meta.env.VITE_API_URL as string | undefined) ?? "http://localhost:8000";

/** Where the demo reports' PDFs are served from; empty means the backend serves them. */
const DEMO_PDF_BASE = import.meta.env.VITE_DEMO_PDF_BASE as string | undefined;

export class ApiError extends Error {
  constructor(
    message: string,
    public status: number,
  ) {
    super(message);
  }
}

export interface Health {
  ok: boolean;
  version: string;
  limits: {
    max_upload_mb: number;
    max_pages: number;
    uploads: boolean;
    /** Live questions per visitor per day on the public demo; null when unlimited. */
    live_questions: number | null;
  };
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let resp: Response;
  try {
    resp = await fetch(`${API_URL}${path}`, init);
  } catch {
    throw new ApiError("Cannot reach the DocLens server. It may be asleep; please try again in a minute.", 0);
  }
  if (!resp.ok) {
    let detail = `${resp.status} ${resp.statusText}`;
    try {
      const body = (await resp.json()) as { detail?: unknown };
      if (typeof body.detail === "string") detail = body.detail;
      else if (body.detail) detail = JSON.stringify(body.detail);
    } catch {
      /* keep the status text */
    }
    throw new ApiError(detail, resp.status);
  }
  return (await resp.json()) as T;
}

export const api = {
  health: () => request<Health>("/api/health", { signal: AbortSignal.timeout(20_000) }),

  listDocuments: () => request<DocumentSummary[]>("/api/documents"),

  documentStatus: (id: string) => request<DocumentStatus>(`/api/documents/${encodeURIComponent(id)}`),

  examples: (id: string) => request<Example[]>(`/api/documents/${encodeURIComponent(id)}/examples`),

  uploadDocument: (file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<{ id: string; status: string }>("/api/documents", { method: "POST", body: form });
  },

  fileUrl: (doc: DocumentSummary) =>
    doc.is_demo && DEMO_PDF_BASE
      ? `${DEMO_PDF_BASE}/${encodeURIComponent(doc.id)}.pdf`
      : `${API_URL}/api/documents/${encodeURIComponent(doc.id)}/file`,

  query: (documentId: string, question: string, pipeline: Pipeline) =>
    request<QueryResponse>("/api/query", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ document_id: documentId, question, pipeline }),
    }),
};
