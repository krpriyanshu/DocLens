import { useEffect, useRef, useState } from "react";
import { pipelineInfo } from "../pipelines";
import type { ChatTurn, Citation, Example } from "../types";
import AnswerCard from "./AnswerCard";
import CompareCard from "./CompareCard";
import ExampleList from "./ExampleList";

interface Props {
  turns: ChatTurn[];
  ready: boolean;
  examples: Example[];
  activeEvidenceId?: string;
  onAsk: (question: string) => void;
  onCompare: (question: string) => void;
  onCite: (citation: Citation) => void;
}

export default function Chat({ turns, ready, examples, activeEvidenceId, onAsk, onCompare, onCite }: Props) {
  const [draft, setDraft] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const pending = turns.some((t) => t.replies.some((r) => r.state === "pending"));

  useEffect(() => {
    if (turns.length > 0) bottom.current?.scrollIntoView({ behavior: "smooth" });
  }, [turns.length, pending]);

  function submit() {
    const q = draft.trim();
    if (q.length < 3 || !ready || pending) return;
    onAsk(q);
    setDraft("");
  }

  return (
    <div className="flex h-full flex-col">
      <div className="flex-1 space-y-5 overflow-y-auto px-5 py-4">
        {turns.length === 0 &&
          (ready ? (
            <div className="mx-auto max-w-xl space-y-4 py-4">
              <div className="space-y-1">
                <h2 className="text-base font-semibold">What do you want to know?</h2>
                <p className="text-sm text-slate-600">
                  Every answer cites its evidence. Click a citation to see it highlighted on the page.
                </p>
              </div>
              {examples.length > 0 && (
                <ExampleList examples={examples} disabled={pending} onAsk={onAsk} onCompare={onCompare} />
              )}
            </div>
          ) : (
            <p className="mt-10 text-center text-sm text-slate-500">The document is still being processed…</p>
          ))}
        {turns.map((t) => (
          <div key={t.id} className="space-y-2">
            <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-indigo-600 px-3.5 py-2 text-sm text-white">
              {t.question}
              <span className="mt-0.5 block text-xs text-indigo-200">
                {t.replies.length > 1 ? "Comparing all three" : pipelineInfo(t.replies[0].pipeline).name}
              </span>
            </div>
            {t.replies.length > 1 ? (
              <CompareCard replies={t.replies} activeEvidenceId={activeEvidenceId} onCite={onCite} />
            ) : (
              t.replies.map((r) => (
                <div
                  key={r.pipeline}
                  className="rounded-2xl rounded-bl-sm border border-slate-200 bg-white px-4 py-3 text-sm shadow-sm"
                >
                  {r.state === "pending" && <p className="animate-pulse text-slate-400">Searching the document…</p>}
                  {r.state === "error" && <p className="text-red-700">{r.error}</p>}
                  {r.state === "done" && r.response && (
                    <AnswerCard response={r.response} activeEvidenceId={activeEvidenceId} onCite={onCite} />
                  )}
                </div>
              ))
            )}
          </div>
        ))}
        <div ref={bottom} />
      </div>

      {turns.length > 0 && examples.length > 0 && (
        <details key={turns.length} className="border-t border-slate-200 bg-white px-3 py-2">
          <summary className="cursor-pointer text-xs font-medium text-slate-600">Example questions</summary>
          <div className="mt-2 max-h-56 overflow-y-auto">
            <ExampleList examples={examples} disabled={pending} onAsk={onAsk} onCompare={onCompare} />
          </div>
        </details>
      )}

      <form
        className="border-t border-slate-200 bg-white p-3"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <div className="flex gap-2">
          <textarea
            rows={2}
            value={draft}
            disabled={!ready}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && !e.shiftKey) {
                e.preventDefault();
                submit();
              }
            }}
            placeholder={ready ? "e.g. Why did operating margin decline?" : "Waiting for the document…"}
            className="flex-1 resize-none rounded-lg border border-slate-300 px-3 py-2 text-sm focus:border-indigo-400 focus:outline-none disabled:bg-slate-50"
          />
          <button
            type="submit"
            disabled={!ready || pending || draft.trim().length < 3}
            className="rounded-lg bg-indigo-600 px-4 text-sm font-medium text-white transition hover:bg-indigo-700 disabled:opacity-40"
          >
            Ask
          </button>
        </div>
      </form>
    </div>
  );
}
