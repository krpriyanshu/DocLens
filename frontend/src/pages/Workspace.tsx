import { useCallback, useEffect, useState } from "react";
import { api } from "../api/client";
import Chat from "../components/Chat";
import DocList from "../components/DocList";
import PdfViewer from "../components/PdfViewer";
import PipelineSwitch from "../components/PipelineSwitch";
import Uploader from "../components/Uploader";
import type { ChatTurn, Citation, DocumentStatus, DocumentSummary, Pipeline, ViewerTarget } from "../types";

const POLL_MS = 1500;

export default function Workspace() {
  const [documents, setDocuments] = useState<DocumentSummary[]>([]);
  const [progress, setProgress] = useState<Record<string, DocumentStatus>>({});
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [turnsByDoc, setTurnsByDoc] = useState<Record<string, ChatTurn[]>>({});
  const [pipeline, setPipeline] = useState<Pipeline>("A");
  const [target, setTarget] = useState<ViewerTarget>({ page: 1, nonce: 0 });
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
    void refresh();
  }, [refresh]);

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
        <span className="text-xs text-slate-500">Answers from long PDF reports, with evidence you can check</span>
        {serverError && (
          <span className="ml-auto rounded bg-red-50 px-2 py-1 text-xs text-red-700">{serverError}</span>
        )}
      </header>

      <main className="flex min-h-0 flex-1">
        <aside className="flex w-64 shrink-0 flex-col gap-4 overflow-y-auto border-r border-slate-200 bg-slate-50 p-3">
          <Uploader
            onUploaded={(id) => {
              setSelectedId(id);
              void refresh();
            }}
          />
          <DocList documents={documents} progress={progress} selectedId={selectedId} onSelect={selectDocument} />
        </aside>

        <section className="flex min-w-[340px] flex-1 flex-col border-r border-slate-200 bg-slate-50">
          <div className="flex items-center justify-between gap-2 border-b border-slate-200 bg-white px-4 py-2">
            <p className="truncate text-sm font-medium">{selected?.title ?? "No document selected"}</p>
            <PipelineSwitch value={pipeline} onChange={setPipeline} />
          </div>
          <div className="min-h-0 flex-1">
            {selected ? (
              <Chat
                turns={turns}
                ready={selected.status === "ready"}
                activeEvidenceId={target.citation?.evidence_id}
                onAsk={(q) => void ask(q)}
                onCite={cite}
              />
            ) : (
              <p className="mt-10 text-center text-sm text-slate-500">Upload or select a document.</p>
            )}
          </div>
        </section>

        <section className="min-w-0 flex-[0_1_46%]">
          {selected ? (
            <PdfViewer
              key={selected.id}
              fileUrl={api.fileUrl(selected.id)}
              target={target}
              onPageChange={(page) => setTarget({ page, nonce: Date.now() })}
            />
          ) : (
            <div className="flex h-full items-center justify-center bg-slate-200 text-sm text-slate-500">
              The PDF appears here
            </div>
          )}
        </section>
      </main>
    </div>
  );
}
