import type { Pipeline } from "./types";

export interface PipelineInfo {
  value: Pipeline;
  name: string;
  /** Letter used in the benchmark results, where there is one. */
  letter?: string;
  explains: string;
}

/** The pipelines a visitor can choose, in the order they build on each other. */
export const PIPELINES: PipelineInfo[] = [
  {
    value: "A",
    name: "Text only",
    letter: "A",
    explains: "Searches paragraphs only. It can't see tables or charts.",
  },
  {
    value: "B",
    name: "Text + charts & tables",
    letter: "B",
    explains: "Also searches tables and AI-written descriptions of charts.",
  },
  {
    value: "agent",
    name: "Agent",
    explains: "Searches in several steps when needed, and Python does the arithmetic.",
  },
];

export function pipelineInfo(value: Pipeline): PipelineInfo {
  const info = PIPELINES.find((p) => p.value === value);
  if (!info) throw new Error(`Unknown pipeline ${value}`);
  return info;
}
