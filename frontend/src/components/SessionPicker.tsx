import { useEffect } from "react";
import { sessionLabel } from "../api";
import { useApi, useExamSession } from "../hooks";

type S = { exam_date: string; exam_session: string; confirmed: number };

/** Date + session chooser. Remembers the choice across pages. */
export default function SessionPicker({ onChange, onNone }: { onChange?: (v: { exam_date: string; exam_session: string }) => void; onNone?: () => void }) {
  const { data } = useApi<S[]>("/api/sessions");
  const [value, setValue] = useExamSession();

  useEffect(() => {
    if (data && data.length === 0) onNone?.();
    if (!data || data.length === 0) return;
    const valid = value && data.some((d) => d.exam_date === value.exam_date && d.exam_session === value.exam_session);
    if (!valid) setValue({ exam_date: data[0].exam_date, exam_session: data[0].exam_session });
  }, [data, value, setValue]);

  useEffect(() => {
    if (value) onChange?.(value);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [value?.exam_date, value?.exam_session]);

  if (!data) return null;
  if (data.length === 0) return <span className="text-slate-500">No exam sessions yet</span>;
  return (
    <label className="flex items-center gap-2 text-base font-semibold text-slate-700">
      Exam
      <select
        className="input w-auto py-1.5"
        value={value ? `${value.exam_date}|${value.exam_session}` : ""}
        onChange={(e) => {
          const [exam_date, exam_session] = e.target.value.split("|");
          setValue({ exam_date, exam_session });
        }}
      >
        {data.map((d) => (
          <option key={`${d.exam_date}|${d.exam_session}`} value={`${d.exam_date}|${d.exam_session}`}>
            {d.exam_date} · {sessionLabel(d.exam_session)} · {d.confirmed} students
          </option>
        ))}
      </select>
    </label>
  );
}
