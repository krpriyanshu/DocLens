import type { Example, ExampleKind } from "../types";

interface Props {
  examples: Example[];
  disabled: boolean;
  onAsk: (question: string) => void;
  onCompare: (question: string) => void;
}

const KIND_LABEL: Record<ExampleKind, string> = {
  text: "Text",
  table: "Table",
  chart: "Chart",
  multi_hop: "Calculation",
  unanswerable: "Not in the report",
  injection: "Hidden-instruction test",
};

/** Example questions with saved answers: ask one, or compare how all pipelines answer it. */
export default function ExampleList({ examples, disabled, onAsk, onCompare }: Props) {
  return (
    <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white text-left">
      {examples.map(({ question, kind }) => (
        <li key={question} className="flex items-center gap-3 px-3 py-2.5">
          <button
            type="button"
            disabled={disabled}
            onClick={() => onAsk(question)}
            className="min-w-0 flex-1 text-left text-sm text-slate-800 transition hover:text-indigo-700 disabled:opacity-40"
          >
            <span className="block text-xs text-slate-500">{KIND_LABEL[kind]}</span>
            {question}
          </button>
          <button
            type="button"
            disabled={disabled}
            onClick={() => onCompare(question)}
            aria-label={`Compare all three answers: ${question}`}
            className="shrink-0 rounded-md border border-slate-300 px-2 py-1 text-xs font-medium text-slate-700 transition hover:border-indigo-400 hover:text-indigo-700 disabled:opacity-40"
          >
            Compare all
          </button>
        </li>
      ))}
    </ul>
  );
}
