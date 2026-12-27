import type { Citation, QueryResponse } from "../types";
import { Calculations, StepList } from "./AgentSteps";
import CitationChip from "./CitationChip";

interface Props {
  response: QueryResponse;
  activeEvidenceId?: string;
  onCite: (citation: Citation) => void;
  /** Answer, calculation and warnings only, for the comparison. */
  compact?: boolean;
}

const TYPE_BADGE: Record<Citation["type"], string> = {
  text: "bg-slate-100 text-slate-700",
  table: "bg-emerald-100 text-emerald-800",
  chart: "bg-sky-100 text-sky-800",
};

/** Split "...[1][2]..." into text and clickable citation chips. */
function renderAnswer(response: QueryResponse, activeId: string | undefined, onCite: (c: Citation) => void) {
  const byN = new Map(response.citations.map((c) => [c.n, c]));
  const parts = response.answer.split(/(\[\d+\])/g);
  return parts.map((part, i) => {
    const m = /^\[(\d+)\]$/.exec(part);
    if (!m) return <span key={i}>{part}</span>;
    const n = Number(m[1]);
    const citation = byN.get(n);
    return (
      <CitationChip key={i} n={n} citation={citation} active={citation?.evidence_id === activeId} onClick={onCite} />
    );
  });
}

export default function AnswerCard({ response, activeEvidenceId, onCite, compact = false }: Props) {
  const { usage } = response;
  return (
    <div className="space-y-3">
      <p className={`leading-relaxed ${response.not_found ? "italic text-slate-500" : ""}`}>
        {renderAnswer(response, activeEvidenceId, onCite)}
      </p>

      {!response.not_found && <Calculations items={response.computations} />}

      {response.warnings.length > 0 && (
        <ul className="rounded border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900">
          {response.warnings.map((w) => (
            <li key={w}>⚠ {w}</li>
          ))}
        </ul>
      )}

      {compact && response.citations.length > 0 && (
        <p className="flex flex-wrap gap-1.5">
          {response.citations.map((c) => (
            <button
              key={c.evidence_id}
              type="button"
              onClick={() => onCite(c)}
              className={`rounded border px-1.5 py-0.5 text-xs transition ${
                c.evidence_id === activeEvidenceId
                  ? "border-amber-400 bg-amber-50 text-amber-900"
                  : "border-slate-200 text-indigo-700 hover:border-indigo-300"
              }`}
            >
              [{c.n}] p. {c.page}
            </button>
          ))}
        </p>
      )}

      {!compact && response.citations.length > 0 && (
        <div className="space-y-1.5">
          <p className="text-xs font-medium uppercase tracking-wide text-slate-400">Sources</p>
          {response.citations.map((c) => (
            <button
              key={c.evidence_id}
              onClick={() => onCite(c)}
              className={`block w-full rounded border px-2 py-1.5 text-left text-xs transition ${
                c.evidence_id === activeEvidenceId
                  ? "border-amber-400 bg-amber-50"
                  : "border-slate-200 bg-white hover:border-indigo-300"
              }`}
            >
              <span className="mr-2 font-semibold text-indigo-700">[{c.n}]</span>
              <span className="mr-2 text-slate-500">p. {c.page}</span>
              <span className={`mr-2 rounded px-1 ${TYPE_BADGE[c.type]}`}>{c.type}</span>
              <span className="text-slate-600">{c.snippet.slice(0, 140)}…</span>
            </button>
          ))}
        </div>
      )}

      {!compact && <StepList trace={response.trace} />}

      {!compact && (
        <p className="flex flex-wrap gap-x-3 text-[11px] text-slate-400">
          <span>{(usage.latency_ms / 1000).toFixed(1)} s</span>
          <span>
            {usage.input_tokens} in / {usage.output_tokens} out tokens
          </span>
          <span>{usage.model}</span>
          {usage.cached && <span className="text-emerald-600">cached</span>}
          <span className={response.verified ? "text-emerald-600" : "text-amber-600"}>
            {response.verified ? "numbers and citations checked" : "check warnings"}
          </span>
        </p>
      )}
    </div>
  );
}
