import { download, sessionLabel, fmtDateTime } from "../api";
import { Card, ErrorBox, Loading, Notice, Empty } from "../components/ui";
import { useApi } from "../hooks";

type Exam = {
  registration_id: string;
  course_code: string;
  course_name: string;
  exam_date: string;
  exam_session: string;
  published: boolean;
  seat: { room: string; row: number; seat: number } | null;
  changed: boolean;
  previous_seat: { room: string; row: number; seat: number } | null;
  plan_version?: number;
};
type MeData = { roll_number: string; full_name: string; branch: string; exams: Exam[]; notices: { id: number; kind: string; message: string; created_at: string }[] };

export default function MySeat() {
  const { data, error, loading, reload } = useApi<MeData>("/api/student/me");
  if (loading && !data) return <Loading label="Loading your seat…" />;
  if (error) return <ErrorBox message={error} onRetry={reload} />;
  if (!data) return null;
  return (
    <div className="mx-auto max-w-xl">
      <h1 className="text-3xl font-bold text-brand-dark">My seat</h1>
      <p className="mb-4 text-lg text-slate-600">
        {data.full_name} · <span className="font-mono">{data.roll_number}</span> · {data.branch}
      </p>
      {data.exams.length === 0 && <Empty title="No confirmed exam registrations">If you registered, check with the exam cell.</Empty>}
      <div className="space-y-4">
        {data.exams.map((e) => (
          <Card key={e.registration_id}>
            <p className="text-sm font-semibold uppercase tracking-wide text-slate-500">{e.course_code}</p>
            <h2 className="text-2xl font-bold text-brand-dark">{e.course_name}</h2>
            <p className="mt-1 text-lg">
              {new Date(e.exam_date + "T00:00:00").toLocaleDateString([], { weekday: "long", day: "numeric", month: "long", year: "numeric" })}
              {" · "}
              {sessionLabel(e.exam_session)}
            </p>
            {e.changed && e.seat && (
              <Notice tone="warn">
                <strong>Your seat has changed.</strong> New seat: Room {e.seat.room}, row {e.seat.row}, seat {e.seat.seat}.
                {e.previous_seat && <> (Before: Room {e.previous_seat.room}, row {e.previous_seat.row}, seat {e.previous_seat.seat}.)</>}
              </Notice>
            )}
            {e.seat ? (
              <>
                <dl className="mt-4 grid grid-cols-3 gap-3 text-center">
                  {[["Room", e.seat.room], ["Row", e.seat.row], ["Seat", e.seat.seat]].map(([k, v]) => (
                    <div key={k as string} className="rounded-xl bg-brand-light p-3">
                      <dt className="text-sm font-semibold text-brand-dark">{k}</dt>
                      <dd className="text-4xl font-extrabold text-brand-dark">{v}</dd>
                    </div>
                  ))}
                </dl>
                <button
                  className="btn-secondary mt-4 w-full"
                  onClick={() => download(`/api/student/hall-ticket/${e.registration_id}`, "hall_ticket.pdf").catch((err) => alert(err.message))}
                >
                  Download hall ticket (PDF)
                </button>
              </>
            ) : (
              <Notice>Your seat is not published yet. Check again later.</Notice>
            )}
          </Card>
        ))}
      </div>
      {data.notices.length > 0 && (
        <section className="mt-6">
          <h2 className="mb-2 text-xl font-bold text-brand-dark">Notices</h2>
          <ul className="space-y-2">
            {data.notices.map((n) => (
              <li key={n.id} className={`rounded-xl border-l-8 p-3 ${n.kind === "seat_changed" ? "border-attention bg-attention-light" : "border-brand bg-brand-light"}`}>
                <p className="font-semibold">{n.message}</p>
                <p className="text-sm text-slate-600">{fmtDateTime(n.created_at)}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
