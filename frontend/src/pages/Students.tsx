import { useState } from "react";
import SessionPicker from "../components/SessionPicker";
import { Badge, Empty, ErrorBox, Loading, PageTitle } from "../components/ui";
import { useApi } from "../hooks";

type Row = { registration_id: string; version: number; roll_number: string; full_name: string; branch: string; course_code: string; course_name: string; exam_date: string; exam_session: string; needs_accessible_seat: boolean; status: string; source: string };

export default function Students() {
  const [sel, setSel] = useState<{ exam_date: string; exam_session: string } | null>(null);
  const [q, setQ] = useState("");
  const path = sel ? `/api/students?exam_date=${sel.exam_date}&exam_session=${sel.exam_session}` : null;
  const { data, error, loading, reload } = useApi<Row[]>(path);
  const rows = (data || []).filter((r) => !q || `${r.roll_number} ${r.full_name} ${r.course_code}`.toLowerCase().includes(q.toLowerCase()));
  return (
    <>
      <PageTitle title="Students" subtitle="Registrations received from the portal or uploads." right={<SessionPicker onChange={setSel} />} />
      <input className="input mb-4 max-w-md" placeholder="Search roll number, name or course" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search students" />
      {error ? <ErrorBox message={error} onRetry={reload} /> : loading && !data ? <Loading /> : !sel ? <Empty title="No registrations yet" /> : rows.length === 0 ? <Empty title="No matching students" /> : (
        <>
          <p className="mb-2 text-slate-600">{rows.length} shown · {rows.filter((r) => r.status === "confirmed").length} confirmed</p>
          <div className="overflow-x-auto rounded-xl border border-slate-200">
            <table className="table-base">
              <thead><tr><th>Roll</th><th>Name</th><th>Branch</th><th>Course</th><th>Accessible</th><th>Status</th><th>Source</th><th>Ver.</th></tr></thead>
              <tbody>
                {rows.map((r) => (
                  <tr key={r.registration_id}>
                    <td className="font-mono font-semibold">{r.roll_number}</td>
                    <td>{r.full_name}</td>
                    <td>{r.branch}</td>
                    <td>{r.course_code} <span className="text-slate-500">· {r.course_name}</span></td>
                    <td>{r.needs_accessible_seat ? "♿ Yes" : ""}</td>
                    <td><Badge tone={r.status === "confirmed" ? "good" : "muted"}>{r.status}</Badge></td>
                    <td>{r.source}</td>
                    <td>{r.version}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </>
  );
}
