import type { DocumentStatus, DocumentSummary } from "../types";

interface Props {
  documents: DocumentSummary[];
  progress: Record<string, DocumentStatus>;
  selectedId: string | null;
  onSelect: (id: string) => void;
}

const STATUS_LABEL: Record<string, string> = {
  queued: "Queued",
  parsing: "Reading pages",
  describing: "Describing charts",
  indexing: "Indexing",
  failed: "Failed",
};

export default function DocList({ documents, progress, selectedId, onSelect }: Props) {
  if (documents.length === 0) {
    return <p className="px-1 text-sm text-slate-500">No documents yet. Upload an annual report to start.</p>;
  }
  return (
    <ul className="space-y-1.5">
      {documents.map((d) => {
        const p = progress[d.id];
        const status = p?.status ?? d.status;
        const ready = status === "ready";
        return (
          <li key={d.id}>
            <button
              onClick={() => onSelect(d.id)}
              className={`w-full rounded-lg border px-3 py-2 text-left transition ${
                d.id === selectedId ? "border-indigo-400 bg-indigo-50" : "border-transparent hover:bg-white"
              }`}
            >
              <span className="line-clamp-2 text-sm font-medium">{d.title}</span>
              <span className="mt-0.5 flex items-center gap-2 text-xs text-slate-500">
                {d.num_pages} pages
                {d.is_demo && <span className="rounded bg-slate-200 px-1">demo</span>}
                {!ready && (
                  <span className={status === "failed" ? "text-red-600" : "text-indigo-600"}>
                    {STATUS_LABEL[status] ?? status}
                  </span>
                )}
              </span>
              {!ready && status !== "failed" && (
                <span className="mt-1.5 block h-1 overflow-hidden rounded bg-slate-200">
                  <span
                    className="block h-full bg-indigo-500 transition-all"
                    style={{ width: `${Math.round((p?.progress ?? 0) * 100)}%` }}
                  />
                </span>
              )}
              {status === "failed" && p?.error && <span className="mt-1 block text-xs text-red-600">{p.error}</span>}
              {ready && p?.evidence && (
                <span className="mt-1 flex flex-wrap gap-x-2 text-[11px] text-slate-500">
                  <span>{p.evidence.table} tables</span>
                  <span>{p.evidence.chart} charts</span>
                  {p.evidence.charts_pending > 0 && (
                    <span className="text-amber-600" title="Run scripts/describe_pending.py when quota is available">
                      {p.evidence.charts_pending} charts pending
                    </span>
                  )}
                </span>
              )}
            </button>
          </li>
        );
      })}
    </ul>
  );
}
