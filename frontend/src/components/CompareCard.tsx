import { pipelineInfo } from "../pipelines";
import type { Citation, Reply } from "../types";
import AnswerCard from "./AnswerCard";

interface Props {
  replies: Reply[];
  activeEvidenceId?: string;
  onCite: (citation: Citation) => void;
}

/** One question answered by every pipeline: side by side when there is room, else stacked. */
export default function CompareCard({ replies, activeEvidenceId, onCite }: Props) {
  return (
    <div className="@container">
      <div className="grid divide-y divide-slate-200 rounded-2xl rounded-bl-sm border border-slate-200 bg-white text-sm shadow-sm @lg:grid-cols-3 @lg:divide-x @lg:divide-y-0">
        {replies.map((r) => (
          <section key={r.pipeline} className="min-w-0 space-y-1.5 px-3 py-3">
            <h3 className="text-xs font-semibold text-slate-900">{pipelineInfo(r.pipeline).name}</h3>
            {r.state === "pending" && <p className="animate-pulse text-slate-400">Searching the document…</p>}
            {r.state === "error" && <p className="text-red-700">{r.error}</p>}
            {r.state === "done" && r.response && (
              <AnswerCard compact response={r.response} activeEvidenceId={activeEvidenceId} onCite={onCite} />
            )}
          </section>
        ))}
      </div>
    </div>
  );
}
