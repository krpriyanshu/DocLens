import { useEffect, useState } from "react";
import { api, type Health } from "./client";

const RETRY_MS = 3000;
const SLOW_AFTER_MS = 180_000;

export interface ServerState {
  health: Health | null;
  /** The server has not answered for so long that waking up no longer explains it. */
  slow: boolean;
}

/** Ask /api/health until it answers: free hosts put an idle server to sleep. */
export function useServer(): ServerState {
  const [state, setState] = useState<ServerState>({ health: null, slow: false });

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout>;
    const started = Date.now();
    const check = async () => {
      try {
        const health = await api.health();
        if (!stopped) setState({ health, slow: false });
      } catch {
        if (stopped) return;
        setState({ health: null, slow: Date.now() - started > SLOW_AFTER_MS });
        timer = setTimeout(() => void check(), RETRY_MS);
      }
    };
    void check();
    return () => {
      stopped = true;
      clearTimeout(timer);
    };
  }, []);

  return state;
}
