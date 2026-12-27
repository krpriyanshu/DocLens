interface Props {
  liveQuestions: number;
}

const REPO = "https://github.com/krpriyanshu/DocLens";

/** What the public demo is, its limits, and who owns the reports. */
export default function DemoNote({ liveQuestions }: Props) {
  return (
    <div className="space-y-2 rounded-lg border border-slate-200 bg-white p-3 text-xs leading-relaxed text-slate-600">
      <p>
        <span className="font-medium text-slate-900">Public demo.</span> Example questions are always available. You can
        also ask up to {liveQuestions} questions of your own per day.
      </p>
      <p>
        The annual reports belong to Infosys Limited and Hindustan Unilever Limited. This is a student project with no
        link to either company. Kestrel Ceramics is fictional.
      </p>
      <p className="flex gap-3">
        <a className="text-indigo-700 underline" href={`${REPO}/blob/main/RESULTS.md`} target="_blank" rel="noreferrer">
          Benchmark results
        </a>
        <a className="text-indigo-700 underline" href={REPO} target="_blank" rel="noreferrer">
          Code
        </a>
      </p>
    </div>
  );
}
