import { PIPELINES, pipelineInfo } from "../pipelines";
import type { Pipeline } from "../types";

interface Props {
  value: Pipeline;
  onChange: (p: Pipeline) => void;
}

/** Choose how the report is searched, with one line saying what the choice does. */
export default function PipelineSwitch({ value, onChange }: Props) {
  return (
    <div className="space-y-1">
      <div
        role="group"
        aria-label="How to search"
        className="inline-flex flex-wrap gap-1 rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-xs"
      >
        {PIPELINES.map((p) => (
          <button
            key={p.value}
            type="button"
            aria-pressed={value === p.value}
            onClick={() => onChange(p.value)}
            className={`rounded-md px-2.5 py-1 font-medium transition ${
              value === p.value ? "bg-white text-indigo-700 shadow-sm" : "text-slate-600 hover:text-slate-900"
            }`}
          >
            {p.name}
          </button>
        ))}
      </div>
      <p className="text-xs text-slate-500">{pipelineInfo(value).explains}</p>
    </div>
  );
}
