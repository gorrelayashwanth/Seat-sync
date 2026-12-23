import { useCallback, useEffect, useState } from "react";
import { api, fmtDateTime, sessionLabel } from "../api";
import { useAuth } from "../auth";
import PlanMaps from "../components/PlanMaps";
import VerifierCard from "../components/VerifierCard";
import { Card, Empty, ErrorBox, Loading, Notice, PageTitle, PlanStatus, Stat } from "../components/ui";
import { useEventStream } from "../hooks";
import type { PlanDetail, PlanSummary } from "../types";

export default function Approval() {
  const { me } = useAuth();
  const [plans, setPlans] = useState<PlanSummary[] | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [detail, setDetail] = useState<PlanDetail | null>(null);
  const [comment, setComment] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showMaps, setShowMaps] = useState(false);

  const load = useCallback(async () => {
    try {
      const all = await api<PlanSummary[]>("/api/plans");
      setPlans(all);
      const pending = all.filter((p) => p.status === "pending_approval");
      setSelected((cur) => (cur && all.some((p) => p.id === cur) ? cur : pending[0]?.id ?? null));
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => { load(); }, [load]);
  useEffect(() => {
    if (!selected) { setDetail(null); return; }
    api<PlanDetail>(`/api/plans/${selected}`).then(setDetail).catch((e) => setError(e.message));
  }, [selected]);
  useEventStream((m) => { if (m.channel === "plan") load(); });

  async function recheck() {
    if (!selected) return;
    try {
      await api(`/api/plans/${selected}/verify`, { method: "POST" });
      setDetail(await api<PlanDetail>(`/api/plans/${selected}`));
    } catch (e: any) {
      setError(e.message);
    }
  }

  async function decide(kind: "approve" | "reject") {
    if (!selected) return;
    if (kind === "reject" && !comment.trim()) { setError("Please write why you are rejecting the plan."); return; }
    setBusy(true);
    setError(null);
    try {
      const p = await api<PlanSummary>(`/api/plans/${selected}/${kind}`, { body: { comment } });
      setMessage(kind === "approve" ? `Plan v${p.version} approved and published. Students can now see their seats.` : `Plan v${p.version} rejected.`);
      setComment("");
      await load();
      setDetail(await api<PlanDetail>(`/api/plans/${selected}`));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  if (!plans) return error ? <ErrorBox message={error} onRetry={load} /> : <Loading />;
  const pending = plans.filter((p) => p.status === "pending_approval");
  const recent = plans.filter((p) => ["published", "rejected"].includes(p.status)).slice(0, 6);
  const diff = detail?.diff_published || detail?.diff_parent;
  const plan = detail?.plan;
  const canDecide = me?.role === "controller" && plan?.status === "pending_approval";

  return (
    <>
      <PageTitle title="Approval" subtitle="Check the verifier result and the changes, then approve or reject." />
      {error && <ErrorBox message={error} />}
      {message && <Notice tone="good">{message}</Notice>}
      <div className="grid gap-5 lg:grid-cols-[20rem_1fr]">
        <aside>
          <h2 className="mb-2 text-xl font-bold text-brand-dark">Waiting ({pending.length})</h2>
          {pending.length === 0 && <p className="mb-4 text-slate-600">No plans are waiting.</p>}
          <ul className="mb-6 space-y-2">
            {[...pending, ...recent].map((p) => (
              <li key={p.id}>
                <button onClick={() => setSelected(p.id)} className={`w-full rounded-xl border-2 p-3 text-left ${selected === p.id ? "border-brand bg-brand-light" : "border-slate-200 hover:border-brand"}`}>
                  <p className="font-bold">v{p.version} · {p.exam_date} {p.exam_session}</p>
                  <p className="text-sm text-slate-600">{p.reason}</p>
                  <PlanStatus status={p.status} />
                </button>
              </li>
            ))}
          </ul>
        </aside>
        <div>
          {!selected ? <Empty title="Nothing to review">When the exam cell sends a plan, it appears here.</Empty> : !detail ? <Loading /> : (
            <>
              <Card className="mb-4">
                <div className="flex flex-wrap items-center gap-3">
                  <h2 className="text-2xl font-bold text-brand-dark">Plan v{plan!.version}</h2>
                  <PlanStatus status={plan!.status} />
                </div>
                <p className="text-lg">{plan!.exam_date} · {sessionLabel(plan!.exam_session)} · made by {plan!.created_by} · {fmtDateTime(plan!.created_at)}</p>
                <p className="text-lg text-slate-700">Reason: {plan!.reason}</p>
                {plan!.review_comment && <p className="mt-1 text-lg">Review by {plan!.reviewed_by}: “{plan!.review_comment}”</p>}
              </Card>
              <div className="mb-4 grid gap-3 sm:grid-cols-4">
                <Stat label="Students" value={detail.assignments.length} />
                <Stat label="Rooms used" value={plan!.stats.rooms_used ?? "—"} />
                <Stat label="Moved vs previous" value={diff ? diff.moved.length : "—"} hint={diff?.against_version ? `compared with v${diff.against_version}` : "first version"} />
                <Stat label="Violations" value={plan!.violation_count} tone={plan!.violation_count ? "warn" : "good"} />
              </div>
              <div className="mb-4"><VerifierCard verifier={detail.verifier} onRecheck={recheck} /></div>
              <Card className="mb-4">
                <h3 className="text-xl font-bold text-brand-dark">Changes from {diff?.against_version ? `v${diff.against_version}` : "the previous version"}</h3>
                {!diff?.against_version ? <p className="text-slate-600">This is the first plan for this session.</p> : (
                  <>
                    <p className="text-lg">{diff.moved.length} moved · {diff.added.length} added · {diff.removed.length} removed</p>
                    {diff.moved.length > 0 && (
                      <ul className="mt-2 max-h-48 overflow-auto font-mono text-sm sm:columns-2">
                        {diff.moved.map((m) => <li key={m.roll_number}>{m.roll_number}: {m.from.room} R{m.from.row}S{m.from.col} → {m.to.room} R{m.to.row}S{m.to.col}</li>)}
                      </ul>
                    )}
                    {diff.added.length > 0 && <p className="mt-1">Added: {diff.added.join(", ")}</p>}
                    {diff.removed.length > 0 && <p className="mt-1">Removed: {diff.removed.join(", ")}</p>}
                  </>
                )}
              </Card>
              {canDecide && (
                <Card className="mb-4 border-2 border-brand">
                  <label className="label text-lg" htmlFor="comment">Comment (required to reject)</label>
                  <textarea id="comment" className="input min-h-20" value={comment} onChange={(e) => setComment(e.target.value)} />
                  <div className="mt-3 flex gap-3">
                    <button className="btn-primary" disabled={busy || plan!.violation_count > 0} onClick={() => decide("approve")}>Approve and publish</button>
                    <button className="btn-attention" disabled={busy} onClick={() => decide("reject")}>Reject</button>
                  </div>
                </Card>
              )}
              <button className="btn-secondary mb-4" onClick={() => setShowMaps((v) => !v)} aria-expanded={showMaps}>
                {showMaps ? "Hide seat maps" : "Show seat maps"}
              </button>
              {showMaps && <PlanMaps detail={detail} size="sm" highlight={new Set(diff?.moved.map((m) => m.roll_number))} />}
            </>
          )}
        </div>
      </div>
    </>
  );
}
