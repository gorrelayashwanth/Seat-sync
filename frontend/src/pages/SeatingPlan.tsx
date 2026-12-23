import { useCallback, useEffect, useMemo, useState } from "react";
import { api, download, fmtDateTime } from "../api";
import { useAuth } from "../auth";
import Explain from "../components/Explain";
import PlanMaps from "../components/PlanMaps";
import SessionPicker from "../components/SessionPicker";
import VerifierCard from "../components/VerifierCard";
import { Card, Empty, ErrorBox, Loading, Notice, PageTitle, PlanStatus, Stat } from "../components/ui";
import { useEventStream } from "../hooks";
import type { Explanation, PlanDetail, PlanSummary } from "../types";

export default function SeatingPlan() {
  const { me } = useAuth();
  const isExamCell = me?.role === "examcell";
  const [sel, setSel] = useState<{ exam_date: string; exam_session: string } | null>(null);
  const [plans, setPlans] = useState<PlanSummary[] | null>(null);
  const [planId, setPlanId] = useState<number | null>(null);
  const [detail, setDetail] = useState<PlanDetail | null>(null);
  const [mode, setMode] = useState<"compact" | "spread">("compact");
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [explanation, setExplanation] = useState<{ explanation: Explanation; kind: string } | null>(null);
  const [search, setSearch] = useState("");
  const [message, setMessage] = useState<string | null>(null);

  const loadPlans = useCallback(async (keep = true) => {
    if (!sel) return;
    try {
      const list = await api<PlanSummary[]>(`/api/plans?exam_date=${sel.exam_date}&exam_session=${sel.exam_session}`);
      setPlans(list);
      if (!keep || !list.some((p) => p.id === planId)) setPlanId(list[0]?.id ?? null);
    } catch (e: any) {
      setError(e.message);
    }
  }, [sel, planId]);

  const loadDetail = useCallback(async (id: number | null) => {
    if (!id) {
      setDetail(null);
      return;
    }
    try {
      setDetail(await api<PlanDetail>(`/api/plans/${id}`));
    } catch (e: any) {
      setError(e.message);
    }
  }, []);

  useEffect(() => { loadPlans(false); }, [sel]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { loadDetail(planId); }, [planId, loadDetail]);
  useEventStream((m) => {
    if (m.channel === "plan") {
      loadPlans();
      if (m.data.plan_id === planId) loadDetail(planId);
    }
  });

  async function generate() {
    if (!sel) return;
    setBusy("generate");
    setError(null);
    setExplanation(null);
    try {
      const r = await api<any>("/api/plans/generate", { body: { ...sel, mode } });
      if (r.ok) {
        setMessage(`Plan v${r.version} generated in ${r.stats.solve_seconds} s: ${r.stats.students} students in ${r.stats.rooms_used} rooms, ${r.violations} violations.`);
        await loadPlans(false);
        setPlanId(r.plan_id);
      } else {
        setExplanation({ explanation: r.explanation, kind: r.kind });
      }
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  }

  async function act(path: string, body?: any, success?: string) {
    if (!planId) return;
    setBusy(path);
    setError(null);
    try {
      await api(`/api/plans/${planId}/${path}`, { method: "POST", body });
      if (success) setMessage(success);
      await loadPlans();
      await loadDetail(planId);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(null);
    }
  }

  const found = useMemo(() => {
    if (!detail || search.trim().length < 2) return null;
    const q = search.trim().toUpperCase();
    return detail.assignments.filter((a) => a.roll_number.toUpperCase().includes(q)).slice(0, 5);
  }, [detail, search]);

  const plan = detail?.plan;
  return (
    <>
      <PageTitle title="Seating plan" subtitle="The solver assigns seats. The verifier checks them. The controller approves." right={<SessionPicker onChange={setSel} onNone={() => setPlans([])} />} />
      {isExamCell && (
        <Card className="mb-5">
          <div className="flex flex-wrap items-end gap-4">
            <fieldset>
              <legend className="label">How to fill rooms</legend>
              <div className="flex gap-2">
                {([["compact", "Use fewer rooms"], ["spread", "Spread evenly"]] as const).map(([v, label]) => (
                  <label key={v} className={`cursor-pointer rounded-xl border-2 px-4 py-2 text-lg font-semibold ${mode === v ? "border-brand bg-brand-light text-brand-dark" : "border-slate-300"}`}>
                    <input type="radio" name="mode" value={v} checked={mode === v} onChange={() => setMode(v)} className="sr-only" />
                    {label}
                  </label>
                ))}
              </div>
            </fieldset>
            <button className="btn-primary" onClick={generate} disabled={!sel || !!busy}>
              {busy === "generate" ? "Solving…" : "Generate plan"}
            </button>
          </div>
        </Card>
      )}
      {error && <ErrorBox message={error} />}
      {message && <Notice tone="good">{message}</Notice>}
      {explanation && <Explain explanation={explanation.explanation} title={explanation.kind === "clash" ? "Exam clashes must be fixed first" : explanation.kind === "empty" ? "Nothing to plan" : "No valid plan is possible"} />}

      {plans === null ? (
        <Loading />
      ) : plans.length === 0 ? (
        <Empty title="No plan for this session yet">{isExamCell ? "Choose how to fill rooms and press Generate plan." : "The exam cell has not generated a plan yet."}</Empty>
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-3">
            <label className="flex items-center gap-2 text-lg font-semibold">
              Version
              <select className="input w-auto py-1.5" value={planId ?? ""} onChange={(e) => setPlanId(Number(e.target.value))}>
                {plans.map((p) => (
                  <option key={p.id} value={p.id}>v{p.version} · {p.status.replace("_", " ")} · {p.reason}</option>
                ))}
              </select>
            </label>
            {plan && <PlanStatus status={plan.status} />}
            {plan?.emergency && <span className="font-semibold text-attention">Emergency publish: {plan.emergency_reason}</span>}
          </div>
          {!detail ? (
            <Loading />
          ) : (
            <>
              <div className="mb-4 grid gap-4 md:grid-cols-4">
                <Stat label="Students seated" value={detail.assignments.length} />
                <Stat label="Rooms used" value={plan!.stats.rooms_used ?? "—"} />
                <Stat label="Rule violations" value={plan!.violation_count} tone={plan!.violation_count ? "warn" : "good"} />
                <Stat label="Solver time" value={`${plan!.stats.solve_seconds ?? "—"} s`} hint={`${plan!.stats.solver_status ?? ""} · ${plan!.mode === "spread" ? "spread evenly" : "fewer rooms"}`} />
              </div>
              <div className="mb-4"><VerifierCard verifier={detail.verifier} onRecheck={() => act("verify")} /></div>
              {plan!.review_comment && (
                <Notice tone={plan!.status === "rejected" ? "warn" : "good"}>
                  <strong>{plan!.status === "rejected" ? "Rejected" : "Reviewed"} by {plan!.reviewed_by}</strong> ({fmtDateTime(plan!.reviewed_at)}): {plan!.review_comment}
                </Notice>
              )}
              <div className="mb-5 flex flex-wrap items-center gap-3">
                {isExamCell && (plan!.status === "draft" || plan!.status === "rejected") && (
                  <button className="btn-primary" disabled={!!busy || plan!.violation_count > 0} onClick={() => act("submit", undefined, "Sent to the controller for approval.")}>
                    Send for approval
                  </button>
                )}
                <button className="btn-secondary" onClick={() => download(`/api/plans/${plan!.id}/pdf`, "plan.pdf").catch((e) => setError(e.message))}>
                  Download room charts (PDF)
                </button>
                {["draft", "pending_approval", "rejected"].includes(plan!.status) && (
                  <button className="btn-attention" disabled={!!busy || plan!.violation_count > 0} onClick={() => {
                    const reason = window.prompt(isExamCell ? "Emergency publish on exam day. Reason (required):" : "Emergency publish. Reason:");
                    if (reason === null) return;
                    if (isExamCell && !reason.trim()) { setError("A reason is required."); return; }
                    act("emergency-publish", { reason }, "Published in an emergency. Students can now see their seats.");
                  }}>
                    Emergency publish
                  </button>
                )}
                <label className="ml-auto flex items-center gap-2 text-lg font-semibold">
                  Find roll number
                  <input className="input w-44 font-mono uppercase" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="CS001" />
                </label>
              </div>
              {found && (
                <p className="mb-4 rounded-xl bg-brand-light p-3 text-lg" role="status">
                  {found.length === 0 ? "No student with that roll number in this plan." : found.map((a) => `${a.roll_number}: Room ${a.room}, row ${a.row}, seat ${a.col} (${a.course_code})`).join(" · ")}
                </p>
              )}
              <PlanMaps detail={detail} search={search.trim().length >= 2 ? search.trim() : undefined}
                onPdf={(room) => download(`/api/plans/${plan!.id}/pdf?room=${encodeURIComponent(room)}`, `room_${room}.pdf`).catch((e) => setError(e.message))} />
            </>
          )}
        </>
      )}
    </>
  );
}
