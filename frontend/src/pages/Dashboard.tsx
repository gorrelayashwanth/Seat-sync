import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, sessionLabel } from "../api";
import { useAuth } from "../auth";
import { Badge, Card, Empty, ErrorBox, Loading, PageTitle, PlanStatus, Stat } from "../components/ui";
import SessionPicker from "../components/SessionPicker";
import { useEventStream } from "../hooks";

type Dash = {
  exam_date: string | null;
  exam_session: string | null;
  capacity: { usable_seats: number; registered: number; difference: number; accessible_needed: number; ground_floor_seats: number; open_rooms: number; rooms: number };
  plan: null | { id: number; version: number; status: string; violations: number; stale: boolean; rooms_used: number };
  published_version: number | null;
  needs_attention: number;
  pending_rules: number;
  next_action: { text: string; to: string };
  agent: { offline: boolean; model: string | null };
};

export default function Dashboard() {
  const { me } = useAuth();
  const [sel, setSel] = useState<{ exam_date: string; exam_session: string } | null>(null);
  const [data, setData] = useState<Dash | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async (s = sel) => {
    try {
      const q = s ? `?exam_date=${s.exam_date}&exam_session=${s.exam_session}` : "";
      setData(await api<Dash>(`/api/dashboard${q}`));
      setError(null);
    } catch (e: any) {
      setError(e.message);
    }
  }, [sel]);

  useEffect(() => {
    load(null); // shows counts even before any exam session exists
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  useEventStream((m) => {
    if (["ingest", "plan", "rooms", "changelog"].includes(m.channel)) load();
  });

  if (error) return <ErrorBox message={error} onRetry={() => load()} />;

  const c = data?.capacity;
  return (
    <>
      <PageTitle
        title="Dashboard"
        subtitle={data?.exam_date ? `${data.exam_date} · ${sessionLabel(data.exam_session)}` : "Exam seating at a glance"}
        right={<SessionPicker onChange={(v) => { setSel(v); load(v); }} />}
      />
      {!data ? (
        <Loading />
      ) : (
        <>
          <Card className="mb-6 border-2 border-brand bg-brand-light">
            <p className="text-sm font-semibold uppercase tracking-wide text-brand-dark">Next action</p>
            <div className="mt-1 flex flex-wrap items-center justify-between gap-3">
              <p className="text-2xl font-bold text-brand-dark">{data.next_action.text}</p>
              {(me?.role === "examcell" || data.next_action.to === "/approval") && (
                <Link to={data.next_action.to} className="btn-primary">Go</Link>
              )}
            </div>
          </Card>
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            <Stat label="Registrations" value={c!.registered} hint={`${c!.accessible_needed} need an accessible seat`} />
            <Stat label="Rooms open" value={`${c!.open_rooms} / ${c!.rooms}`} />
            <Stat label="Usable seats" value={c!.usable_seats} hint={`${c!.ground_floor_seats} on the ground floor`} />
            <Stat
              label={c!.difference < 0 ? "Seats short" : "Seats spare"}
              value={Math.abs(c!.difference)}
              tone={c!.difference < 0 ? "warn" : "good"}
            />
          </div>
          <div className="mt-4 grid gap-4 lg:grid-cols-3">
            <Card>
              <p className="text-base font-medium text-slate-600">Plan status</p>
              {data.plan ? (
                <div className="mt-2 space-y-2 text-lg">
                  <p className="flex items-center gap-2">Version {data.plan.version} <PlanStatus status={data.plan.status} /></p>
                  <p>{data.plan.rooms_used ?? "—"} rooms used</p>
                  {data.plan.stale && <Badge tone="warn">Registrations changed since this plan</Badge>}
                  <p className="text-slate-600">Published version: {data.published_version ? `v${data.published_version}` : "none yet"}</p>
                </div>
              ) : (
                <p className="mt-2 text-lg text-slate-600">No plan yet.</p>
              )}
            </Card>
            <Stat
              label="Rule violations (latest plan, by the verifier)"
              value={data.plan ? data.plan.violations : "—"}
              tone={data.plan ? (data.plan.violations ? "warn" : "good") : "default"}
            />
            <Card>
              <p className="text-base font-medium text-slate-600">Attention</p>
              <ul className="mt-2 space-y-1 text-lg">
                <li>
                  <Link to="/live" className="underline decoration-2 underline-offset-4">
                    {data.needs_attention} invalid registration event(s)
                  </Link>
                </li>
                <li>{data.pending_rules} rule(s) waiting for confirmation</li>
                <li className="flex items-center gap-2">
                  Agent: {data.agent.offline ? <Badge tone="warn">Offline mode</Badge> : <Badge tone="good">{data.agent.model}</Badge>}
                </li>
              </ul>
            </Card>
          </div>
          {c!.registered === 0 && (
            <Empty title="No registrations yet">
              Open <Link className="underline" to="/live">Live transfer</Link> and start the portal simulator, or upload a file.
            </Empty>
          )}
        </>
      )}
    </>
  );
}
