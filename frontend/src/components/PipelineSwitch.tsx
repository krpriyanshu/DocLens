import type { Pipeline } from "../types";

const OPTIONS: { value: Pipeline; label: string; hint: string; enabled: boolean }[] = [
  { value: "A", label: "A", hint: "Pipeline A: searches text blocks only", enabled: true },
  { value: "B", label: "B", hint: "Pipeline B: searches text, tables and chart descriptions", enabled: true },
  { value: "C", label: "C", hint: "Pipeline C: page images (stretch goal)", enabled: false },
  { value: "agent", label: "Agent", hint: "Agent: searches in steps, calculates with Python and checks every number", enabled: true },
];

interface Props {
  value: Pipeline;
  onChange: (p: Pipeline) => void;
}

export default function PipelineSwitch({ value, onChange }: Props) {
  return (
    <div className="inline-flex shrink-0 items-center gap-1 whitespace-nowrap rounded-lg border border-slate-200 bg-slate-100 p-0.5 text-xs">
      <span className="px-1.5 text-slate-500">Pipeline</span>
      {OPTIONS.map((o) => (
        <button
          key={o.value}
          title={o.hint}
          disabled={!o.enabled}
          onClick={() => onChange(o.value)}
          className={`rounded-md px-2.5 py-1 font-medium transition disabled:cursor-not-allowed disabled:opacity-40 ${
            value === o.value ? "bg-white text-indigo-700 shadow-sm" : "text-slate-600 hover:text-slate-900"
          }`}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
