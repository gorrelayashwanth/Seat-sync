import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

export type LiveMessage = { id: number; channel: string; data: any };
export type StreamState = "connecting" | "open" | "closed";

/**
 * Live backend events. Uses Server-Sent Events; if the stream cannot stay open
 * (some proxies and tunnels block it), falls back to polling /api/events/poll.
 */
export function useEventStream(onMessage: (m: LiveMessage) => void, enabled = true) {
  const [state, setState] = useState<StreamState>("connecting");
  const handler = useRef(onMessage);
  handler.current = onMessage;

  useEffect(() => {
    if (!enabled) return;
    let es: EventSource | null = null;
    let timer: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    let lastId = -1;
    let sseFailures = 0;
    let polling = false;

    const deliver = (m: LiveMessage) => {
      if (typeof m?.id === "number") {
        if (m.id <= lastId) return;
        lastId = m.id;
      }
      handler.current(m);
    };

    const poll = async () => {
      if (stopped) return;
      try {
        const r = await api<{ messages: LiveMessage[]; latest: number }>(`/api/events/poll?after=${lastId}`);
        if (lastId < 0) lastId = r.latest;
        else r.messages.forEach(deliver);
        setState("open");
      } catch {
        setState("closed");
      }
      timer = setTimeout(poll, 1500);
    };

    const startPolling = () => {
      if (polling || stopped) return;
      polling = true;
      es?.close();
      clearTimeout(timer);
      poll();
    };

    const connect = () => {
      setState("connecting");
      let opened = false;
      es = new EventSource("/api/events/stream", { withCredentials: true });
      const giveUp = setTimeout(() => { if (!opened) startPolling(); }, 5000);
      es.addEventListener("hello", () => { opened = true; sseFailures = 0; setState("open"); });
      es.onmessage = (ev) => {
        try { deliver(JSON.parse(ev.data)); } catch { /* ignore malformed */ }
      };
      es.onerror = () => {
        clearTimeout(giveUp);
        es?.close();
        sseFailures++;
        if (sseFailures >= 2) startPolling();
        else if (!stopped) { setState("closed"); timer = setTimeout(connect, 2000); }
      };
    };
    connect();
    return () => {
      stopped = true;
      clearTimeout(timer);
      es?.close();
    };
  }, [enabled]);

  return state;
}

/** Fetch JSON with loading / error state and a reload function. */
export function useApi<T>(path: string | null, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState<boolean>(!!path);

  const load = useCallback(async () => {
    if (!path) return;
    setLoading(true);
    try {
      setData(await api<T>(path));
      setError(null);
    } catch (e: any) {
      setError(e.message || "Something went wrong.");
    } finally {
      setLoading(false);
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [path, ...deps]);

  useEffect(() => {
    load();
  }, [load]);

  return { data, error, loading, reload: load, setData };
}

export function usePrefersReducedMotion() {
  const [reduced, setReduced] = useState(
    () => typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches,
  );
  useEffect(() => {
    const mq = window.matchMedia("(prefers-reduced-motion: reduce)");
    const fn = () => setReduced(mq.matches);
    mq.addEventListener("change", fn);
    return () => mq.removeEventListener("change", fn);
  }, []);
  return reduced;
}

/** Selected exam date + session, shared between pages through localStorage. */
export function useExamSession() {
  const [value, setValue] = useState<{ exam_date: string; exam_session: string } | null>(() => {
    try {
      return JSON.parse(localStorage.getItem("seatsync.session") || "null");
    } catch {
      return null;
    }
  });
  const set = useCallback((v: { exam_date: string; exam_session: string }) => {
    localStorage.setItem("seatsync.session", JSON.stringify(v));
    setValue(v);
  }, []);
  return [value, set] as const;
}
