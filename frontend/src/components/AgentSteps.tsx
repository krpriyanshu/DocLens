import type { Computation, TraceStep } from "../types";

const LABEL: Record<string, string> = {
  route: "Route",
  retrieve: "Search",
  search_document: "Search",
  get_evidence: "Read evidence",
  compute: "Calculate",
  agent: "Think",
  answer: "Answer",
  verify: "Check numbers",
};

function describe(step: TraceStep): string {
  const d = step.detail;
  if (step.step === "route") return d.to === "agent" ? "multi-step question: use the agent" : "simple question: use Text + charts & tables";
  if (step.step === "agent") return String(d.invalid ?? (d.plan || "final answer"));
  if (step.step === "verify" || step.step === "answer") {
    const problems = (d.problems as string[] | undefined) ?? [];
    return problems.length ? problems.join(" ") : "all checks passed";
  }
  if (typeof d.result === "string") return d.result;
  return step.input;
}

/** 1234567.5 -> "12,34,567.5" (Indian grouping, at most 2 decimals). */
const show = (n: number) => n.toLocaleString("en-IN", { maximumFractionDigits: 2 });

export function Calculations({ items }: { items: Computation[] }) {
  if (items.length === 0) return null;
  return (
    <div className="rounded border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs text-indigo-950">
      <p className="mb-1 font-medium">Calculated by Python, not by the AI model</p>
      <ul className="space-y-0.5 font-mono">
        {items.map((c, i) => (
          <li key={i} className="break-words">
            {c.expr} = {show(c.result)}{" "}
            {c.evidence.length > 0 && <span className="font-sans text-indigo-700">from {c.evidence.map((n) => `[${n}]`).join("")}</span>}
          </li>
        ))}
      </ul>
    </div>
  );
}

export function StepList({ trace }: { trace: TraceStep[] }) {
  if (trace[0]?.step !== "route") return null;
  return (
    <details className="text-xs text-slate-600">
      <summary className="cursor-pointer text-slate-500 hover:text-slate-800">How the agent worked ({trace.length} steps)</summary>
      <ol className="mt-1.5 space-y-1 border-l border-slate-200 pl-3">
        {trace.map((s, i) => (
          <li key={i} className="break-words">
            <span className="mr-1.5 font-medium text-slate-700">{LABEL[s.step] ?? s.step}</span>
            {describe(s)}
          </li>
        ))}
      </ol>
    </details>
  );
}
