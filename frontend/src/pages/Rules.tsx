import { useState } from "react";
import { api, fmtDateTime } from "../api";
import { useAuth } from "../auth";
import { Badge, Card, Empty, ErrorBox, Loading, Notice, PageTitle } from "../components/ui";
import { useApi } from "../hooks";

type Rule = { id: number; text: string; spec: any; status: string; understood_by: string; description: string; created_by: string; created_at: string; confirmed_at: string | null };

const KINDS: Record<string, string> = {
  avoid_room: "Course never in rooms",
  only_rooms: "Course only in rooms",
  leave_row_empty: "Keep a row empty",
  no_diagonal: "No diagonal neighbours",
  max_per_room: "At most N per room",
  not_adjacent_courses: "Two courses not side by side",
};

function SpecView({ spec }: { spec: any }) {
  const rows: [string, string][] = [["Kind", KINDS[spec.kind] || spec.kind]];
  if (spec.course) rows.push(["Course", spec.course]);
  if (spec.courses?.length) rows.push(["Courses", spec.courses.join(", ")]);
  if (spec.rooms?.length) rows.push(["Rooms", spec.rooms.join(", ")]);
  if (spec.row != null) rows.push(["Row", String(spec.row)]);
  if (spec.max_students != null) rows.push(["Max students", String(spec.max_students)]);
  return (
    <dl className="grid grid-cols-[9rem_1fr] gap-x-3 gap-y-1 text-lg">
      {rows.map(([k, v]) => (
        <div key={k} className="contents"><dt className="font-semibold text-slate-600">{k}</dt><dd>{v}</dd></div>
      ))}
    </dl>
  );
}

function SpecEditor({ spec, onSave, onCancel }: { spec: any; onSave: (s: any) => void; onCancel: () => void }) {
  const [s, setS] = useState({ ...spec, rooms: (spec.rooms || []).join(", "), courses: (spec.courses || []).join(", ") });
  const list = (v: string) => v.split(",").map((x: string) => x.trim()).filter(Boolean);
  return (
    <div className="grid gap-3 sm:grid-cols-2">
      <label><span className="label">Kind</span>
        <select className="input" value={s.kind} onChange={(e) => setS({ ...s, kind: e.target.value })}>
          {Object.entries(KINDS).map(([k, v]) => <option key={k} value={k}>{v}</option>)}
        </select>
      </label>
      <label><span className="label">Course code</span><input className="input" value={s.course || ""} onChange={(e) => setS({ ...s, course: e.target.value || null })} /></label>
      <label><span className="label">Rooms (comma separated)</span><input className="input" value={s.rooms} onChange={(e) => setS({ ...s, rooms: e.target.value })} /></label>
      <label><span className="label">Two courses (comma separated)</span><input className="input" value={s.courses} onChange={(e) => setS({ ...s, courses: e.target.value })} /></label>
      <label><span className="label">Row</span><input type="number" min={1} className="input" value={s.row ?? ""} onChange={(e) => setS({ ...s, row: e.target.value ? Number(e.target.value) : null })} /></label>
      <label><span className="label">Max students</span><input type="number" min={0} className="input" value={s.max_students ?? ""} onChange={(e) => setS({ ...s, max_students: e.target.value ? Number(e.target.value) : null })} /></label>
      <div className="flex gap-3 sm:col-span-2">
        <button className="btn-primary" onClick={() => onSave({ ...s, rooms: list(s.rooms), courses: list(s.courses) })}>Save changes</button>
        <button className="btn-ghost" onClick={onCancel}>Cancel</button>
      </div>
    </div>
  );
}

export default function Rules() {
  const { me } = useAuth();
  const canEdit = me?.role === "examcell";
  const { data, error, loading, reload } = useApi<{ rules: Rule[] }>("/api/rules");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [answer, setAnswer] = useState<{ question?: string; offline?: boolean; note?: string } | null>(null);
  const [editing, setEditing] = useState<number | null>(null);
  const [err, setErr] = useState<string | null>(null);

  async function understand(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setErr(null);
    setAnswer(null);
    try {
      const r = await api<any>("/api/rules/understand", { body: { text } });
      setAnswer(r.ok ? { offline: r.offline, note: r.note } : { question: r.question, offline: r.offline, note: r.note });
      if (r.ok) setText("");
      reload();
    } catch (e: any) {
      setErr(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function call(path: string, method = "POST", body?: any) {
    setErr(null);
    try {
      await api(path, { method, body });
      setEditing(null);
      reload();
    } catch (e: any) {
      setErr(e.message);
    }
  }

  const pending = data?.rules.filter((r) => r.status === "pending") || [];
  const confirmed = data?.rules.filter((r) => r.status === "confirmed") || [];

  return (
    <>
      <PageTitle title="Rules" subtitle="Type a rule in plain English. Nothing applies until you confirm what the agent understood." />
      {canEdit && (
        <Card className="mb-5">
          <form onSubmit={understand}>
            <label className="label text-lg" htmlFor="rule">New rule</label>
            <div className="flex flex-wrap gap-3">
              <input id="rule" className="input flex-1" value={text} onChange={(e) => setText(e.target.value)} maxLength={400}
                placeholder="e.g. Keep the front row empty in room 201" />
              <button className="btn-primary" disabled={busy || text.trim().length < 3}>{busy ? "Reading…" : "Understand"}</button>
            </div>
          </form>
          {answer?.question && <Notice tone="warn"><strong>Question:</strong> {answer.question}</Notice>}
          {answer?.offline && <p className="mt-2"><Badge tone="warn">Offline mode</Badge> {answer.note}</p>}
        </Card>
      )}
      {err && <ErrorBox message={err} />}
      {loading && !data ? <Loading /> : error ? <ErrorBox message={error} onRetry={reload} /> : (
        <>
          <h2 className="mb-3 text-2xl font-bold text-brand-dark">Waiting for confirmation</h2>
          {pending.length === 0 ? <p className="mb-6 text-slate-600">Nothing waiting.</p> : (
            <div className="mb-8 grid gap-4 lg:grid-cols-2">
              {pending.map((r) => (
                <Card key={r.id} className="border-2 border-attention">
                  <p className="text-slate-600">You typed: “{r.text}”</p>
                  <p className="mt-1 text-xl font-bold text-brand-dark">{r.description}</p>
                  <p className="mb-3 text-sm text-slate-500">Understood by {r.understood_by === "offline" ? "the offline parser" : "the agent"}</p>
                  {editing === r.id ? (
                    <SpecEditor spec={r.spec} onCancel={() => setEditing(null)} onSave={(spec) => call(`/api/rules/${r.id}`, "PUT", { spec })} />
                  ) : (
                    <>
                      <SpecView spec={r.spec} />
                      {canEdit && (
                        <div className="mt-4 flex gap-3">
                          <button className="btn-primary" onClick={() => call(`/api/rules/${r.id}/confirm`)}>Confirm</button>
                          <button className="btn-secondary" onClick={() => setEditing(r.id)}>Edit</button>
                          <button className="btn-ghost" onClick={() => call(`/api/rules/${r.id}`, "DELETE")}>Discard</button>
                        </div>
                      )}
                    </>
                  )}
                </Card>
              ))}
            </div>
          )}
          <h2 className="mb-3 text-2xl font-bold text-brand-dark">Confirmed rules</h2>
          <p className="mb-3 text-slate-600">Always on: one seat per student, no broken seats or closed rooms, capacity, no same course side by side or front/back, accessible students on the ground floor.</p>
          {confirmed.length === 0 ? <Empty title="No extra rules confirmed" /> : (
            <ul className="space-y-3">
              {confirmed.map((r) => (
                <li key={r.id} className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-slate-200 p-4">
                  <div>
                    <p className="text-lg font-semibold">{r.description}</p>
                    <p className="text-sm text-slate-500">Confirmed {fmtDateTime(r.confirmed_at)} · “{r.text}”</p>
                  </div>
                  {canEdit && (
                    <div className="flex gap-2">
                      <button className="btn-ghost" onClick={() => setEditing(r.id)}>Edit</button>
                      <button className="btn-ghost" onClick={() => window.confirm("Remove this rule?") && call(`/api/rules/${r.id}`, "DELETE")}>Remove</button>
                    </div>
                  )}
                  {editing === r.id && (
                    <div className="w-full"><SpecEditor spec={r.spec} onCancel={() => setEditing(null)} onSave={(spec) => call(`/api/rules/${r.id}`, "PUT", { spec })} /></div>
                  )}
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </>
  );
}
