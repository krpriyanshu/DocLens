import { useEffect, useRef, useState } from "react";
import { Document, Page, pdfjs } from "react-pdf";
import type { ViewerTarget } from "../types";
import HighlightLayer from "./HighlightLayer";

pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();

interface Props {
  fileUrl: string;
  target: ViewerTarget;
  onPageChange: (page: number) => void;
}

export default function PdfViewer({ fileUrl, target, onPageChange }: Props) {
  const scrollRef = useRef<HTMLDivElement>(null);
  const highlightRef = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(600);
  const [numPages, setNumPages] = useState(0);
  const [renderCount, setRenderCount] = useState(0);
  const [loadError, setLoadError] = useState<string | null>(null);

  useEffect(() => {
    const el = scrollRef.current;
    if (!el) return;
    const observer = new ResizeObserver(() => setWidth(Math.max(240, el.clientWidth - 32)));
    observer.observe(el);
    return () => observer.disconnect();
  }, []);

  // After the page canvas is drawn, bring the first highlighted box into view.
  useEffect(() => {
    if (highlightRef.current) {
      highlightRef.current.scrollIntoView({ block: "center", behavior: "smooth" });
    } else {
      scrollRef.current?.scrollTo({ top: 0 });
    }
  }, [renderCount, target.nonce]);

  const page = Math.min(Math.max(1, target.page), numPages || target.page);
  const citation = target.citation && target.citation.page === page ? target.citation : undefined;
  const go = (p: number) => onPageChange(Math.min(Math.max(1, p), numPages || 1));

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 border-b border-slate-200 bg-white px-3 py-2 text-sm">
        <button className="rounded px-2 py-1 hover:bg-slate-100 disabled:opacity-40" onClick={() => go(page - 1)} disabled={page <= 1}>
          ‹ Prev
        </button>
        <span className="tabular-nums text-slate-600">
          Page{" "}
          <input
            key={page}
            className="w-12 rounded border border-slate-300 px-1 text-center"
            defaultValue={page}
            onKeyDown={(e) => {
              if (e.key === "Enter") go(Number((e.target as HTMLInputElement).value) || page);
            }}
          />{" "}
          of {numPages || "…"}
        </span>
        <button
          className="rounded px-2 py-1 hover:bg-slate-100 disabled:opacity-40"
          onClick={() => go(page + 1)}
          disabled={!numPages || page >= numPages}
        >
          Next ›
        </button>
        {citation && (
          <span className="ml-auto truncate rounded bg-amber-100 px-2 py-0.5 text-xs text-amber-800">
            Showing citation [{citation.n}] · {citation.type}
          </span>
        )}
      </div>

      <div ref={scrollRef} className="flex-1 overflow-auto bg-slate-200 p-4">
        {loadError ? (
          <p className="text-sm text-red-700">Could not load the PDF: {loadError}</p>
        ) : (
          <Document
            file={fileUrl}
            suspense={false} // otherwise the whole page waits for the PDF
            onLoadSuccess={({ numPages: n }) => {
              setNumPages(n);
              setLoadError(null);
            }}
            onLoadError={(err) => setLoadError(err.message)}
            loading={<p className="text-sm text-slate-500">Loading PDF…</p>}
          >
            <div className="relative mx-auto w-fit shadow-md">
              <Page
                pageNumber={page}
                width={width}
                renderTextLayer={false}
                renderAnnotationLayer={false}
                onRenderSuccess={() => setRenderCount((c) => c + 1)}
                loading={<div style={{ width, height: width * 1.414 }} className="bg-white" />}
              />
              {citation && <HighlightLayer ref={highlightRef} citation={citation} renderedWidth={width} />}
            </div>
          </Document>
        )}
      </div>
    </div>
  );
}
