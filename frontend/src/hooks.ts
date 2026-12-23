import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "./api";

export type LiveMessage = { id: number; channel: string; data: any };
export type StreamState = "connecting" | "open" | "closed";

/** One EventSource per page; calls onMessage for every backend event. */
export function useEventStream(onMessage: (m: LiveMessage) => void, enabled = true) {
  const [state, setState] = useState<StreamState>("connecting");
  const handler = useRef(onMessage);
  handler.current = onMessage;

  useEffect(() => {
    if (!enabled) return;
    let es: EventSource | null = null;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let stopped = false;
    const connect = () => {
      setState("connecting");
      es = new EventSource("/api/events/stream", { withCredentials: true });
      es.addEventListener("hello", () => setState("open"));
      es.onopen = () => setState("open");
      es.onmessage = (ev) => {
        try {
          handler.current(JSON.parse(ev.data));
        } catch {
          /* ignore malformed */
        }
      };
      es.onerror = () => {
        setState("closed");
        es?.close();
        if (!stopped) retry = setTimeout(connect, 3000);
      };
    };
    connect();
    return () => {
      stopped = true;
      clearTimeout(retry);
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
