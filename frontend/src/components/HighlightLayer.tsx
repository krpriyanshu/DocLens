import { forwardRef } from "react";
import type { Citation } from "../types";

interface Props {
  citation: Citation;
  /** Rendered page width in CSS pixels; boxes are scaled from PDF points here. */
  renderedWidth: number;
}

/** Translucent rectangles over the cited boxes. The first box gets the ref for scrolling. */
const HighlightLayer = forwardRef<HTMLDivElement, Props>(function HighlightLayer({ citation, renderedWidth }, ref) {
  const [pageWidthPt] = citation.page_size;
  if (!pageWidthPt || !renderedWidth) return null;
  const scale = renderedWidth / pageWidthPt;
  const pad = 2;
  return (
    <div className="pointer-events-none absolute inset-0">
      {citation.bboxes.map(([x0, y0, x1, y1], i) => (
        <div
          key={`${citation.evidence_id}-${i}`}
          ref={i === 0 ? ref : undefined}
          className="highlight-box absolute rounded-sm border-2 border-amber-500 bg-amber-300/25"
          style={{
            left: x0 * scale - pad,
            top: y0 * scale - pad,
            width: (x1 - x0) * scale + pad * 2,
            height: (y1 - y0) * scale + pad * 2,
          }}
        />
      ))}
    </div>
  );
});

export default HighlightLayer;
