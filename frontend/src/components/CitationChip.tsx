import type { Citation } from "../types";

interface Props {
  n: number;
  citation?: Citation;
  active: boolean;
  onClick: (citation: Citation) => void;
}

/** The [n] marker inside an answer; clickable when the citation exists. */
export default function CitationChip({ n, citation, active, onClick }: Props) {
  if (!citation) {
    return (
      <span className="mx-0.5 rounded bg-red-100 px-1 text-xs text-red-700" title="This citation does not exist">
        [{n}]
      </span>
    );
  }
  return (
    <button
      type="button"
      onClick={() => onClick(citation)}
      title={`Page ${citation.page} · ${citation.type}\n${citation.snippet}`}
      className={`mx-0.5 inline-flex items-center rounded px-1.5 text-xs font-semibold align-baseline transition ${
        active ? "bg-amber-400 text-amber-950" : "bg-indigo-100 text-indigo-700 hover:bg-indigo-200"
      }`}
    >
      {n}
    </button>
  );
}
