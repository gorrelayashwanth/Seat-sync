import { useCallback, useEffect, useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { api, fmtTime } from "../api";
import AgentFlow from "../components/AgentFlow";
import Explain from "../components/Explain";
import PlanMaps from "../components/PlanMaps";
import { courseColors } from "../components/SeatMap";
import SessionPicker from "../components/SessionPicker";
import VerifierCard from "../components/VerifierCard";
import { Badge, Card, ErrorBox, Notice, PageTitle, PlanStatus, Stat } from "../components/ui";
import { useEventStream } from "../hooks";
import type { PlanDetail } from "../types";

type Step = { step: string; status: string; message: string; at: string };
type Run = {
  id: number; text: string; status: string; offline: boolean; change: any; question: string | null; steps: Step[];
  result: any; plan_id: number | null;
};

const EXAMPLES = ["Room 204 has no power", "Room 203 row 2 seat 5 is broken", "Reopen room 204", "Keep row 1 empty in room 201"];
const STEP_LABEL: Record<string, string> = {
  understand: "Understand", confirm: "Confirm with staff", apply: "Apply change", analyse: "Find affected students",
  stage1: "Stage 1: keep others fixed", stage2: "Stage 2: minimise moves", replan: "Re-plan", verify: "Verify",
  explain: "Explain", await_approval: "Wait for approval", error: "Error",
};

export default function Replan() {
  const [sel, setSel] = useState<{ exam_date: string; exam_session: string } | null>(null);
  const [text, setText] = useState("");
  const [run, setRun] = useState<Run | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [agent, setAgent] = useState<{ offline: boolean; model: string | null } | null>(null);
  const [after, setAfter] = useState<PlanDetail | null>(null);
  const [before, setBefore] = useState<PlanDetail | null>(null);

  useEffect(() => { api("/api/agent/status").then(setAgent).catch(() => setAgent(null)); }, []);

  const refreshRun = useCallback(async (id: number) => {
    try {
      setRun(await api<Run>(`/api/agent/runs/${id}`));
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEventStream((m) => {
    if (m.channel === "agent" && run && m.data.run_id === run.id) refreshRun(run.id);
  });

  // Safety net while running, in case an event was missed.
  useEffect(() => {
    if (!run || run.status !== "running") return;
    const t = setInterval(() => refreshRun(run.id), 1500);
    return () => clearInterval(t);
  }, [run, refreshRun]);

  useEffect(() => {
    if (!run?.plan_id || run.status !== "done") {
      setAfter(null);
      setBefore(null);
      return;
    }
    (async () => {
      try {
        const a = await api<PlanDetail>(`/api/plans/${run.plan_id}`);
        setAfter(a);
        if (a.plan.parent_plan_id) setBefore(await api<PlanDetail>(`/api/plans/${a.plan.parent_plan_id}`));
      } catch (e: any) {
        setError(e.message);
      }
    })();
  }, [run?.plan_id, run?.status]);

  async function submit(e?: React.FormEvent) {
    e?.preventDefault();
    if (!sel || !text.trim()) return;
    setBusy(true);
    setError(null);
    setRun(null);
    try {
      setRun(await api<Run>("/api/agent/runs", { body: { text, ...sel } }));
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    if (!run) return;
    setBusy(true);
    try {
      setRun(await api<Run>(`/api/agent/runs/${run.id}/confirm`, { method: "POST" }));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function cancel() {
    if (!run) return;
    try {
      setRun(await api<Run>(`/api/agent/runs/${run.id}/cancel`, { method: "POST" }));
    } catch (e: any) {
      setError(e.message);
    }
  }

  const moved = useMemo(() => new Set((after?.diff_parent.moved || []).map((m) => m.roll_number)), [after]);
  const added = useMemo(() => new Set(after?.diff_parent.added || []), [after]);
  const colors = useMemo(() => courseColors([...(before?.courses || []), ...(after?.courses || [])].map((c) => c.code).filter((v, i, a) => a.indexOf(v) === i)), [before, after]);
  const stats = after?.plan.stats;

  return (
    <>
      <PageTitle
        title="Re-plan"
        subtitle="Describe what changed. The agent understands it, you confirm, the solver repairs the plan moving as few students as possible."
        right={<div className="flex items-center gap-3">{agent && (agent.offline ? <Badge tone="warn">Offline mode</Badge> : <Badge tone="good">Agent: {agent.model}</Badge>)}<SessionPicker onChange={setSel} /></div>}
      />
      <Card className="mb-5">
        <h2 className="mb-1 text-xl font-bold text-brand-dark">How the agent works</h2>
        <p className="mb-3 text-slate-600">Type a change below and watch each step light up. The agent pauses twice for people: you confirm what it understood, and the controller approves the new plan.</p>
        <AgentFlow steps={run?.steps || []} />
      </Card>
      <Card className="mb-5">
        <form onSubmit={submit}>
          <label className="label text-lg" htmlFor="change">What changed?</label>
          <textarea id="change" className="input min-h-24" value={text} onChange={(e) => setText(e.target.value)} maxLength={500}
            placeholder="e.g. Room 204 has no power" />
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <span className="text-sm text-slate-600">Try:</span>
            {EXAMPLES.map((ex) => (
              <button key={ex} type="button" className="rounded-full border border-slate-300 px-3 py-1 text-sm hover:border-brand" onClick={() => setText(ex)}>{ex}</button>
            ))}
            <button className="btn-primary ml-auto" disabled={busy || !text.trim() || !sel}>{busy && !run ? "Understanding…" : "Understand"}</button>
          </div>
          {agent?.offline && (
            <p className="mt-2 text-sm text-slate-600">Offline mode understands: a room closed, a room reopened, seats broken. Add an API key for the rest.</p>
          )}
        </form>
      </Card>
      {error && <ErrorBox message={error} />}

      {run && (
        <div className="grid gap-5 lg:grid-cols-[1fr_1.3fr]">
          <Card>
            <h2 className="mb-3 text-xl font-bold text-brand-dark">Agent steps {run.offline && <Badge tone="warn">Offline mode</Badge>}</h2>
            <ol className="space-y-2" aria-live="polite">
              {run.steps.map((s, i) => (
                <li key={i} className="flex gap-3">
                  <span aria-hidden className={`mt-1 flex h-6 w-6 shrink-0 items-center justify-center rounded-full text-sm font-bold text-white ${s.status === "failed" ? "bg-attention" : s.status === "question" ? "bg-amber-500" : s.status === "running" || s.status === "waiting" ? "bg-slate-400 pulse-dot" : "bg-brand"}`}>
                    {s.status === "failed" ? "!" : s.status === "question" ? "?" : s.status === "running" || s.status === "waiting" ? "…" : "✓"}
                  </span>
                  <div>
                    <p className="font-semibold">{STEP_LABEL[s.step] || s.step} <span className="text-sm font-normal text-slate-500">{fmtTime(s.at)}</span></p>
                    <p className="text-slate-700">{s.message}</p>
                  </div>
                </li>
              ))}
            </ol>
          </Card>
          <div>
            {run.status === "needs_clarification" && (
              <Notice tone="warn"><strong>The agent has a question:</strong> {run.question}<br /><span className="text-base">Edit the text above and press Understand again.</span></Notice>
            )}
            {run.status === "awaiting_confirmation" && (
              <Card className="border-2 border-brand">
                <p className="text-sm font-semibold uppercase tracking-wide text-slate-500">The agent understood</p>
                <p className="mt-1 text-2xl font-bold text-brand-dark">{run.change.summary}</p>
                <pre className="mt-3 overflow-auto rounded-xl bg-slate-50 p-3 text-sm">{JSON.stringify(run.change, null, 2)}</pre>
                <p className="mt-2 text-slate-600">Nothing changes until you confirm.</p>
                <div className="mt-3 flex gap-3">
                  <button className="btn-primary" onClick={confirm} disabled={busy}>Confirm and re-plan</button>
                  <button className="btn-ghost" onClick={cancel}>Cancel</button>
                </div>
              </Card>
            )}
            {run.status === "running" && <Notice>Working… the solver is repairing the plan.</Notice>}
            {run.status === "cancelled" && <Notice>Cancelled. Nothing was changed.</Notice>}
            {run.status === "failed" && run.result?.explanation && <Explain explanation={run.result.explanation} title="The plan could not be repaired" />}
            {run.status === "failed" && run.result?.error && <ErrorBox message={run.result.error} />}
            {run.status === "done" && after && (
              <>
                <div className="grid gap-3 sm:grid-cols-3">
                  <Stat label="Students moved" value={stats?.moved ?? after.diff_parent.moved.length} tone="warn" />
                  <Stat label="Students not moved" value={stats?.not_moved ?? "—"} tone="good" />
                  <Stat label="Rule violations" value={after.plan.violation_count} tone={after.plan.violation_count ? "warn" : "good"} />
                </div>
                <p className="mt-3 text-lg">
                  Plan v{after.plan.version} <PlanStatus status={after.plan.status} />
                  {stats?.stage && <> · solved at stage {stats.stage}</>}
                  {stats?.added ? <> · {stats.added} added</> : null}
                  {stats?.removed ? <> · {stats.removed} removed</> : null}
                </p>
                <div className="mt-3"><VerifierCard verifier={after.verifier} /></div>
                <p className="mt-3 text-slate-600">The controller approves it on the <Link className="underline" to="/plan">Seating plan</Link> / Approval page. Students are told only after approval.</p>
              </>
            )}
          </div>
        </div>
      )}

      {run?.status === "done" && after && (
        <section className="mt-8">
          <h2 className="mb-2 text-2xl font-bold text-brand-dark">Before and after</h2>
          <p className="mb-4 text-lg text-slate-600">Moved students have an orange ring in the new plan.</p>
          {after.diff_parent.moved.length > 0 && (
            <details className="mb-4 rounded-xl border border-slate-200 p-3">
              <summary className="cursor-pointer text-lg font-semibold">List of {after.diff_parent.moved.length} moved students</summary>
              <ul className="mt-2 grid gap-1 sm:grid-cols-2 lg:grid-cols-3">
                {after.diff_parent.moved.map((m) => (
                  <li key={m.roll_number} className="font-mono text-sm">{m.roll_number}: {m.from.room} R{m.from.row}S{m.from.col} → {m.to.room} R{m.to.row}S{m.to.col}</li>
                ))}
              </ul>
            </details>
          )}
          <div className="grid gap-6 2xl:grid-cols-2">
            {before && (
              <div>
                <h3 className="mb-2 text-xl font-bold">Before · v{before.plan.version}</h3>
                <PlanMaps detail={before} size="sm" colors={colors} onlyUsed highlight={moved} />
              </div>
            )}
            <div>
              <h3 className="mb-2 text-xl font-bold">After · v{after.plan.version}</h3>
              <PlanMaps detail={after} size="sm" colors={colors} onlyUsed highlight={new Set([...moved, ...added])} />
            </div>
          </div>
        </section>
      )}
    </>
  );
}
