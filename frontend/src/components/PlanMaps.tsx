import { useMemo } from "react";
import type { PlanDetail } from "../types";
import SeatMap, { CourseLegend, courseColors, type SeatInfo } from "./SeatMap";
import { Badge, Card } from "./ui";

export function useCourseColors(detail: PlanDetail | null) {
  return useMemo(() => courseColors((detail?.courses || []).map((c) => c.code)), [detail]);
}

export default function PlanMaps({ detail, highlight, search, onlyUsed = true, size = "md", colors, onPdf }: {
  detail: PlanDetail;
  highlight?: Set<string>;
  search?: string;
  onlyUsed?: boolean;
  size?: "sm" | "md" | "lg";
  colors?: ReturnType<typeof courseColors>;
  onPdf?: (room: string) => void;
}) {
  const own = useCourseColors(detail);
  const palette = colors || own;
  const byRoom = useMemo(() => {
    const m: Record<string, Record<string, SeatInfo>> = {};
    for (const a of detail.assignments) {
      (m[a.room] ||= {})[`${a.row}-${a.col}`] = {
        roll: a.roll_number, course: a.course_code, accessible: a.accessible, name: a.full_name,
        highlight: highlight?.has(a.roll_number),
      };
    }
    return m;
  }, [detail, highlight]);
  const counts = useMemo(() => {
    const c: Record<string, number> = {};
    detail.assignments.forEach((a) => (c[a.course_code] = (c[a.course_code] || 0) + 1));
    return c;
  }, [detail]);
  const rooms = detail.rooms.filter((r) => !onlyUsed || r.used || r.closed);
  return (
    <>
      <div className="mb-4">
        <CourseLegend courses={detail.courses.map((c) => ({ ...c, count: counts[c.code] }))} colors={palette} />
      </div>
      <div className="grid gap-5 2xl:grid-cols-2">
        {rooms.map((r) => {
          const n = Object.keys(byRoom[r.name] || {}).length;
          return (
            <Card key={r.name} className={r.closed ? "border-2 border-attention" : ""}>
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <h3 className="text-2xl font-bold text-brand-dark">Room {r.name}</h3>
                <div className="flex flex-wrap items-center gap-2">
                  {r.ground_floor && <Badge tone="good">Ground floor</Badge>}
                  {r.closed && <Badge tone="warn">Closed</Badge>}
                  <Badge>{n} / {r.usable_seats} seats</Badge>
                  {onPdf && n > 0 && <button className="btn-ghost" onClick={() => onPdf(r.name)}>PDF</button>}
                </div>
              </div>
              <div className="overflow-x-auto">
                <SeatMap room={r} seats={byRoom[r.name]} colors={palette} size={size} search={search} />
              </div>
            </Card>
          );
        })}
      </div>
    </>
  );
}
