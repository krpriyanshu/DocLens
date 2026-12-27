import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import { useServer } from "../api/useServer";
import Chat from "../components/Chat";
import DemoNote from "../components/DemoNote";
import DocList from "../components/DocList";
import PdfViewer from "../components/PdfViewer";
import PipelineSwitch from "../components/PipelineSwitch";
import ServerNotice from "../components/ServerNotice";
import Uploader from "../components/Uploader";
import type { ChatTurn, Citation, DocumentStatus, DocumentSummary, Pipeline, ViewerTarget } from "../types";

const POLL_MS = 1500;

export default function Workspace() {
  const { health, slow } = useServer();
  const awake = health !== null;
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [progress, setProgress] = useState<Record<string, DocumentStatus>>({});
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [turnsByDoc, setTurnsByDoc] = useState<Record<string, ChatTurn[]>>({});
  const [pipeline, setPipeline] = useState<Pipeline>("agent");
  const [target, setTarget] = useState<ViewerTarget>({ page: 1, nonce: 0 });
  const [examples, setExamples] = useState<Record<string, string[]>>({});
  const [serverError, setServerError] = useState<string | null>(null);

  const refresh = useCallback(async () => {
    try {
      const docs = await api.listDocuments();
      setDocuments(docs);
      setServerError(null);
      const statuses = await Promise.all(docs.map((d) => api.documentStatus(d.id).catch(() => null)));
      setProgress(Object.fromEntries(statuses.filter((s) => s !== null).map((s) => [s.id, s])));
      setSelectedId((current) => current ?? docs[0]?.id ?? null);
    } catch (e) {
      setServerError((e as Error).message);
    }
  }, []);

  useEffect(() => {
    if (awake) void refresh();
  }, [awake, refresh]);

  useEffect(() => {
    if (!selectedId) return;
    api
      .examples(selectedId)
      .then((questions) => setExamples((all) => ({ ...all, [selectedId]: questions })))
      .catch(() => undefined); // examples are optional
  }, [selectedId]);

  // Poll documents that are still being ingested.
  const inProgress = documents.filter((d) => d.status !== "ready" && d.status !== "failed").map((d) => d.id);
  useEffect(() => {
    if (inProgress.length === 0) return;
    const timer = setInterval(async () => {
      const statuses = await Promise.all(inProgress.map((id) => api.documentStatus(id).catch(() => null)));
      const next: Record<string, DocumentStatus> = {};
      statuses.forEach((s) => s && (next[s.id] = s));
      setProgress((p) => ({ ...p, ...next }));
      if (statuses.some((s) => s && (s.status === "ready" || s.status === "failed"))) void refresh();
    }, POLL_MS);
    return () => clearInterval(timer);
  }, [inProgress.join(","), refresh]); // eslint-disable-line react-hooks/exhaustive-deps

  const selected = documents.find((d) => d.id === selectedId) ?? null;
  const turns = selectedId ? (turnsByDoc[selectedId] ?? []) : [];

  function selectDocument(id: string) {
    setSelectedId(id);
    setTarget({ page: 1, nonce: Date.now() });
  }

  async function ask(question: string) {
    if (!selectedId) return;
    const docId = selectedId;
    const turn: ChatTurn = { id: crypto.randomUUID(), question, pipeline, state: "pending" };
    const update = (patch: Partial<ChatTurn>) =>
      setTurnsByDoc((all) => ({
        ...all,
        [docId]: (all[docId] ?? []).map((t) => (t.id === turn.id ? { ...t, ...patch } : t)),
      }));
    setTurnsByDoc((all) => ({ ...all, [docId]: [...(all[docId] ?? []), turn] }));
    try {
      const response = await api.query(docId, question, pipeline);
      update({ state: "done", response });
      if (response.citations[0]) cite(response.citations[0]);
    } catch (e) {
      update({ state: "error", error: (e as Error).message });
    }
  }

  function cite(citation: Citation) {
    setTarget({ page: citation.page, citation, nonce: Date.now() });
  }

  return (
    <div className="flex h-full flex-col">
      <header className="flex items-center gap-4 border-b border-slate-200 bg-white px-5 py-2.5">
        <h1 className="text-lg font-semibold tracking-tight">
          Doc<span className="text-indigo-600">Lens</span>
        </h1>
        <span className="hidden text-xs text-slate-500 sm:inline">Answers from long PDF reports, with evidence you can check</span>
        {serverError && (
          <span className="ml-auto rounded bg-red-50 px-2 py-1 text-xs text-red-700">{serverError}</span>
        )}
      </header>

      {/* Side by side on a wide screen; stacked and scrolling on a phone. */}
      <main className="flex min-h-0 flex-1 flex-col overflow-y-auto lg:flex-row lg:overflow-hidden">
        {!health ? (
          <ServerNotice slow={slow} />
        ) : (
          <>
            <aside className="flex shrink-0 flex-col gap-4 border-slate-200 bg-slate-50 p-3 lg:w-64 lg:overflow-y-auto lg:border-r">
              {health.limits.uploads && (
                <Uploader
                  limits={health.limits}
                  onUploaded={(id) => {
                    setSelectedId(id);
                    void refresh();
                  }}
                />
              )}
              <DocList documents={documents} progress={progress} selectedId={selectedId} onSelect={selectDocument} />
              {health.limits.live_questions !== null && <DemoNote liveQuestions={health.limits.live_questions} />}
            </aside>

            <section className="flex h-[85dvh] shrink-0 flex-col border-y border-slate-200 bg-slate-50 lg:h-auto lg:min-w-[340px] lg:flex-1 lg:shrink lg:border-y-0 lg:border-r">
              <div className="flex items-center justify-between gap-2 border-b border-slate-200 bg-white px-4 py-2">
                <p className="truncate text-sm font-medium">{selected?.title ?? "No document selected"}</p>
                <PipelineSwitch value={pipeline} onChange={setPipeline} />
              </div>
              <div className="min-h-0 flex-1">
                {selected ? (
                  <Chat
                    turns={turns}
                    ready={selected.status === "ready"}
                    examples={examples[selected.id] ?? []}
                    activeEvidenceId={target.citation?.evidence_id}
                    onAsk={(q) => void ask(q)}
                    onCite={cite}
                  />
                ) : (
                  <p className="mt-10 text-center text-sm text-slate-500">Select a report.</p>
                )}
              </div>
            </section>

            <section className="h-[85dvh] min-w-0 shrink-0 lg:h-auto lg:flex-[0_1_46%]">
              {selected ? (
                <PdfViewer
                  key={selected.id}
                  fileUrl={api.fileUrl(selected)}
                  target={target}
                  onPageChange={(page) => setTarget({ page, nonce: Date.now() })}
                />
              ) : (
                <div className="flex h-full items-center justify-center bg-slate-200 text-sm text-slate-500">
                  The PDF appears here
                </div>
              )}
            </section>
          </>
        )}
      </main>
    </div>
  );
}
