interface Props {
  slow: boolean;
}

/** Shown until the server answers its health check. */
export default function ServerNotice({ slow }: Props) {
  return (
    <div role="status" className="flex flex-1 flex-col items-center justify-center gap-3 px-6 text-center">
      {!slow && <span className="h-6 w-6 animate-spin rounded-full border-2 border-slate-300 border-t-indigo-600" />}
      <p className="text-sm font-medium">{slow ? "The server is not answering" : "Waking the server…"}</p>
      <p className="max-w-sm text-sm text-slate-500">
        {slow
          ? "Still trying. If this stays, please come back later."
          : "It runs on free hosting and sleeps when nobody is using it. This can take a minute or two."}
      </p>
    </div>
  );
}
