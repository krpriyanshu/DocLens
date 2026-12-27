import { useEffect, useRef, useState } from "react";
import type { ChatTurn, Citation } from "../types";
import AnswerCard from "./AnswerCard";

interface Props {
  turns: ChatTurn[];
  ready: boolean;
  examples: string[];
  activeEvidenceId?: string;
  onAsk: (question: string) => void;
  onCite: (citation: Citation) => void;
}

export default function Chat({ turns, ready, examples, activeEvidenceId, onAsk, onCite }: Props) {
  const [draft, setDraft] = useState("");
  const bottom = useRef<HTMLDivElement>(null);
  const pending = turns.some((t) => t.state === "pending");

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
        {turns.length === 0 && (
          <div className="mt-10 text-center text-sm text-slate-500">
            {ready ? (
              <>
                Ask a question about this report.
                <br />
                Every answer cites its evidence; click a citation to see it highlighted on the page.
              </>
            ) : (
              "The document is still being processed…"
            )}
          </div>
        )}
        {turns.map((t) => (
          <div key={t.id} className="space-y-2">
            <div className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-indigo-600 px-3.5 py-2 text-sm text-white">
              {t.question}
              <span className="ml-2 text-[10px] text-indigo-200">{t.pipeline === "agent" ? "agent" : `pipeline ${t.pipeline}`}</span>
            </div>
            <div className="rounded-2xl rounded-bl-sm border border-slate-200 bg-white px-4 py-3 text-sm shadow-sm">
              {t.state === "pending" && <p className="animate-pulse text-slate-400">Searching the document…</p>}
              {t.state === "error" && <p className="text-red-700">{t.error}</p>}
              {t.state === "done" && t.response && (
                <AnswerCard response={t.response} activeEvidenceId={activeEvidenceId} onCite={onCite} />
              )}
            </div>
          </div>
        ))}
        <div ref={bottom} />
      </div>

      {ready && examples.length > 0 && (
        <div className="space-y-1.5 border-t border-slate-200 bg-white px-3 pt-2.5">
          <p className="text-xs text-slate-500">Example questions (try one with A, B and Agent to compare)</p>
          <div className="flex flex-wrap gap-1.5">
            {examples.map((q) => (
              <button
                key={q}
                type="button"
                disabled={pending}
                onClick={() => onAsk(q)}
                className="rounded-lg border border-slate-200 px-2.5 py-1 text-left text-xs text-slate-700 transition hover:border-indigo-300 hover:text-indigo-700 disabled:opacity-40"
              >
                {q}
              </button>
            ))}
          </div>
        </div>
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
