import { useRef, useState } from "react";
import { api } from "../api/client";

interface Props {
  onUploaded: (id: string) => void;
}

const MAX_MB = 40;

export default function Uploader({ onUploaded }: Props) {
  const input = useRef<HTMLInputElement>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dragging, setDragging] = useState(false);

  async function upload(file: File | undefined) {
    if (!file) return;
    setError(null);
    if (!file.name.toLowerCase().endsWith(".pdf")) return setError("Please choose a PDF file.");
    if (file.size > MAX_MB * 1_000_000) return setError(`The file is larger than ${MAX_MB} MB.`);
    setBusy(true);
    try {
      const { id } = await api.uploadDocument(file);
      onUploaded(id);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
      if (input.current) input.current.value = "";
    }
  }

  return (
    <div>
      <button
        type="button"
        onClick={() => input.current?.click()}
        onDragOver={(e) => {
          e.preventDefault();
          setDragging(true);
        }}
        onDragLeave={() => setDragging(false)}
        onDrop={(e) => {
          e.preventDefault();
          setDragging(false);
          void upload(e.dataTransfer.files[0]);
        }}
        disabled={busy}
        className={`w-full rounded-lg border-2 border-dashed px-3 py-4 text-center text-sm transition ${
          dragging ? "border-indigo-400 bg-indigo-50" : "border-slate-300 hover:border-indigo-300 hover:bg-white"
        } ${busy ? "opacity-60" : ""}`}
      >
        {busy ? "Uploading…" : "Drop a PDF here or click to upload"}
        <span className="mt-1 block text-xs text-slate-400">Digital PDFs · up to {MAX_MB} MB, 300 pages</span>
      </button>
      <input ref={input} type="file" accept="application/pdf,.pdf" hidden onChange={(e) => void upload(e.target.files?.[0])} />
      {error && <p className="mt-2 rounded bg-red-50 px-2 py-1 text-xs text-red-700">{error}</p>}
    </div>
  );
}
