import { useCallback, useEffect, useRef, useState } from "react";
import { api, fmtTime } from "../api";
import { useAuth } from "../auth";
import UploadPanel from "../components/UploadPanel";
import { Badge, Card, ErrorBox, PageTitle } from "../components/ui";
import { useEventStream, usePrefersReducedMotion } from "../hooks";

type Ev = {
  id: number;
  event_id: string | null;
  event_type: string;
  source: string;
  outcome: "accepted" | "duplicate" | "stale" | "invalid";
  registration_id: string | null;
  roll_number: string | null;
  course_code: string | null;
  occurred_at: string | null;
  received_at: string;
  validated_ms: number | null;
  ready_ms: number | null;
  errors: { field: string; message: string }[] | null;
  resolved: boolean;
};
type Status = { accepted_events: number; confirmed_registrations: number; needs_attention: number; last_received_at: string | null; last_sync_at: string | null };

const OUTCOME: Record<string, { label: string; tone: "good" | "warn" | "muted" }> = {
  accepted: { label: "Ready", tone: "good" },
  duplicate: { label: "Repeat ignored", tone: "muted" },
  stale: { label: "Older version ignored", tone: "muted" },
  invalid: { label: "Needs attention", tone: "warn" },
};

function Stage({ ok, label, ms }: { ok: boolean | null; label: string; ms?: number | null }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded-lg px-2 py-0.5 text-sm font-semibold ${ok === null ? "bg-slate-100 text-slate-500" : ok ? "bg-brand-light text-brand-dark" : "bg-attention-light text-attention"}`}>
      <span aria-hidden>{ok === null ? "…" : ok ? "✓" : "✕"}</span>
      {label}
      {ms !== undefined && ms !== null && <span className="font-normal tabular-nums">{ms.toFixed(1)} ms</span>}
    </span>
  );
}

export default function LiveTransfer() {
  const { me } = useAuth();
  const reduced = usePrefersReducedMotion();
  const [events, setEvents] = useState<Ev[]>([]);
  const [status, setStatus] = useState<Status | null>(null);
  const [attention, setAttention] = useState<(Ev & { raw_payload: string })[]>([]);
  const [flying, setFlying] = useState<Ev[]>([]);
  const [fresh, setFresh] = useState<Set<number>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [syncing, setSyncing] = useState(false);
  const [syncMsg, setSyncMsg] = useState<string | null>(null);
  const [lastLive, setLastLive] = useState<number | null>(null);
  const [now, setNow] = useState(Date.now());
  const [showAttention, setShowAttention] = useState(false);
  const timers = useRef<ReturnType<typeof setTimeout>[]>([]);

  const loadStatus = useCallback(async () => {
    try {
      setStatus(await api<Status>("/api/integrations/status"));
      setAttention(await api("/api/integrations/needs-attention"));
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => {
    (async () => {
      try {
        setEvents(await api<Ev[]>("/api/integrations/events?limit=60"));
        await loadStatus();
      } catch (e: any) {
        setError(e.message);
      }
    })();
    const tick = setInterval(() => setNow(Date.now()), 1000);
    return () => {
      clearInterval(tick);
      timers.current.forEach(clearTimeout);
    };
  }, [loadStatus]);

  const stream = useEventStream((m) => {
    if (m.channel === "ingest") {
      const ev = m.data as Ev;
      if (ev.source === "webhook") setLastLive(Date.now());
      const land = () => {
        setEvents((prev) => [ev, ...prev.filter((p) => p.id !== ev.id)].slice(0, 60));
        setFresh((prev) => new Set(prev).add(ev.id));
        timers.current.push(setTimeout(() => setFresh((prev) => { const n = new Set(prev); n.delete(ev.id); return n; }), 2000));
        loadStatus();
      };
      if (reduced) {
        land();
      } else {
        setFlying((prev) => [...prev.slice(-4), ev]);
        timers.current.push(
          setTimeout(() => {
            setFlying((prev) => prev.filter((p) => p.id !== ev.id));
            land();
          }, 1100),
        );
      }
    }
    if (m.channel === "sync") loadStatus();
  });

  const lastReceived = lastLive ?? (status?.last_received_at ? new Date(status.last_received_at).getTime() : null);
  const secondsSince = lastReceived ? Math.round((now - lastReceived) / 1000) : null;
  const connection =
    stream !== "open" ? "Disconnected" : secondsSince !== null && secondsSince <= 30 ? "Connected" : "Waiting";
  const connTone = connection === "Connected" ? "bg-brand" : connection === "Waiting" ? "bg-amber-500" : "bg-attention";

  async function syncNow() {
    setSyncing(true);
    setSyncMsg(null);
    try {
      const r = await api<{ fetched: number; imported: number; up_to_date: number; invalid: number }>("/api/integrations/sync", { method: "POST" });
      setSyncMsg(`Sync finished: ${r.fetched} fetched, ${r.imported} imported, ${r.up_to_date} already up to date, ${r.invalid} invalid.`);
    } catch (e: any) {
      setSyncMsg(e.message);
    } finally {
      setSyncing(false);
      loadStatus();
    }
  }

  async function resolve(id: number) {
    try {
      await api(`/api/integrations/needs-attention/${id}/resolve`, { method: "POST" });
      loadStatus();
    } catch (e: any) {
      setError(e.message);
    }
  }

  const portalSide = events.filter((e) => e.source !== "upload");

  return (
    <>
      <PageTitle title="Live transfer" subtitle="Registrations arriving from the exam registration portal, as they happen." />
      {error && <ErrorBox message={error} />}
      <div className="mb-5 grid gap-3 sm:grid-cols-2 lg:grid-cols-5">
        <Card>
          <p className="text-sm font-semibold text-slate-600">Connection</p>
          <p className="mt-1 flex items-center gap-2 text-2xl font-bold" aria-live="polite">
            <span className={`inline-block h-4 w-4 rounded-full ${connTone} ${connection === "Connected" ? "pulse-dot" : ""}`} aria-hidden />
            {connection}
          </p>
        </Card>
        <Card>
          <p className="text-sm font-semibold text-slate-600">Confirmed registrations</p>
          <p className="mt-1 text-4xl font-bold tabular-nums text-brand-dark" aria-live="polite">{status?.confirmed_registrations ?? "—"}</p>
        </Card>
        <Card>
          <p className="text-sm font-semibold text-slate-600">Last received</p>
          <p className="mt-1 text-2xl font-bold tabular-nums">{status?.last_received_at ? fmtTime(status.last_received_at) : "Nothing yet"}</p>
          {secondsSince !== null && <p className="text-sm text-slate-500">{secondsSince} s ago</p>}
        </Card>
        <Card>
          <p className="text-sm font-semibold text-slate-600">Needs attention</p>
          <button className={`mt-1 text-4xl font-bold tabular-nums ${status?.needs_attention ? "text-attention underline" : "text-brand"}`}
            onClick={() => setShowAttention((v) => !v)} aria-expanded={showAttention}>
            {status?.needs_attention ?? "—"}
          </button>
        </Card>
        <Card>
          <p className="text-sm font-semibold text-slate-600">Recover missed registrations</p>
          {me?.role === "examcell" ? (
            <button className="btn-primary mt-2 w-full" onClick={syncNow} disabled={syncing}>{syncing ? "Syncing…" : "Sync now"}</button>
          ) : (
            <p className="mt-2 text-slate-500">Exam cell only</p>
          )}
          {status?.last_sync_at && <p className="mt-1 text-xs text-slate-500">Last sync {fmtTime(status.last_sync_at)}</p>}
        </Card>
      </div>
      {syncMsg && <p className="mb-4 rounded-xl bg-slate-100 p-3 text-lg" role="status">{syncMsg}</p>}

      {showAttention && (
        <Card className="mb-5 border-2 border-attention">
          <h2 className="text-xl font-bold text-attention">Needs attention</h2>
          {attention.length === 0 ? (
            <p className="text-slate-600">Nothing needs attention.</p>
          ) : (
            <ul className="mt-2 space-y-3">
              {attention.map((a) => (
                <li key={a.id} className="rounded-xl bg-attention-light p-3">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="font-semibold">
                      {a.event_id || "(no event id)"} · {a.registration_id || "(no registration id)"} · {fmtTime(a.received_at)}
                    </p>
                    {me?.role === "examcell" && <button className="btn-ghost" onClick={() => resolve(a.id)}>Mark handled</button>}
                  </div>
                  <ul className="ml-5 list-disc">
                    {(a.errors || []).map((e, i) => <li key={i}><strong>{e.field}</strong>: {e.message}</li>)}
                  </ul>
                  <details className="mt-1 text-sm">
                    <summary className="cursor-pointer">Raw payload (shown as data)</summary>
                    <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-all rounded bg-white p-2">{a.raw_payload}</pre>
                  </details>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}

      <div className="relative grid gap-4 lg:grid-cols-[1fr_8rem_1.4fr]">
        <section aria-label="Registration portal" className="rounded-2xl border-2 border-slate-300 bg-slate-50 p-4">
          <h2 className="mb-3 flex items-center gap-2 text-xl font-bold text-slate-700">🏛️ Registration portal</h2>
          {portalSide.length === 0 && <p className="text-slate-500">Waiting for the portal to send registrations…</p>}
          <ul className="space-y-2">
            {portalSide.slice(0, 12).map((e) => (
              <li key={e.id} className="rounded-xl bg-white p-3 shadow-sm">
                <p className="font-mono text-sm text-slate-500">{e.event_id || "—"}</p>
                <p className="text-lg font-semibold">{e.registration_id || "?"} · {e.course_code || "?"}</p>
                <p className="text-sm text-slate-500">{e.event_type || "unknown"} · sent via {e.source}</p>
              </li>
            ))}
          </ul>
        </section>

        <div className="relative hidden lg:block" aria-hidden>
          <div className="absolute left-0 right-0 top-1/3 border-t-4 border-dashed border-brand/40" />
          <div className="absolute left-1/2 top-1/3 -translate-x-1/2 -translate-y-1/2 rounded-full bg-white px-2 text-3xl text-brand">→</div>
        </div>

        <section aria-label="SeatSync" className="rounded-2xl border-2 border-brand bg-white p-4">
          <h2 className="mb-3 flex items-center gap-2 text-xl font-bold text-brand-dark">
            <img src="/favicon.svg" alt="" className="h-6 w-6" /> SeatSync
          </h2>
          {events.length === 0 && <p className="text-slate-500">No registrations received yet. Start the simulator: <code>python scripts/simulate_portal.py send</code></p>}
          <ul className="space-y-2" aria-live="polite">
            {events.slice(0, 15).map((e) => {
              const o = OUTCOME[e.outcome];
              return (
                <li key={e.id} className={`rounded-xl border border-slate-200 p-3 ${fresh.has(e.id) ? "arrive" : ""}`}>
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <p className="text-lg font-semibold">
                      <span className="font-mono">{e.roll_number || "?"}</span> · {e.course_code || "?"}
                      <span className="ml-2 text-sm font-normal text-slate-500">{e.registration_id} · {e.source}</span>
                    </p>
                    <Badge tone={o.tone}>{o.label}</Badge>
                  </div>
                  <div className="mt-2 flex flex-wrap gap-2">
                    <Stage ok={true} label={`Received ${fmtTime(e.received_at)}`} />
                    <Stage ok={e.outcome !== "invalid"} label="Validated" ms={e.validated_ms} />
                    <Stage ok={e.outcome === "invalid" ? false : true} label={e.outcome === "accepted" ? "Ready" : e.outcome === "invalid" ? "Rejected" : "Ignored"} ms={e.ready_ms} />
                  </div>
                  {e.outcome === "invalid" && e.errors && (
                    <p className="mt-1 text-sm text-attention">{e.errors.map((x) => `${x.field}: ${x.message}`).join("; ")}</p>
                  )}
                </li>
              );
            })}
          </ul>
        </section>

        {!reduced && (
          <div className="pointer-events-none absolute inset-x-0 top-16 hidden lg:block" aria-hidden>
            {flying.map((e, i) => (
              <div key={e.id} className="travel absolute left-0 w-[28%] rounded-xl border-2 border-brand bg-white p-3 shadow-lg"
                style={{ top: i * 12, ["--travel-distance" as any]: "245%" }}>
                <p className="font-mono text-sm text-slate-500">{e.event_id}</p>
                <p className="text-lg font-semibold">{e.registration_id} · {e.course_code}</p>
              </div>
            ))}
          </div>
        )}
      </div>

      {me?.role === "examcell" && (
        <div className="mt-6">
          <UploadPanel onImported={loadStatus} />
        </div>
      )}
    </>
  );
}
