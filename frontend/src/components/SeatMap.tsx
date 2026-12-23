// One room drawn as a grid. Colour shows the course, and the course text is always printed too.

export type SeatInfo = { roll?: string; course?: string; accessible?: boolean; highlight?: boolean; name?: string };
export type RoomShape = {
  name: string;
  rows: number;
  cols: number;
  capacity: number;
  broken_seats: number[][];
  closed?: boolean;
  ground_floor?: boolean;
  empty_rows?: number[];
};

const PALETTE = [
  { bg: "#DBEAFE", fg: "#1E3A8A", border: "#93C5FD" },
  { bg: "#EDE9FE", fg: "#4C1D95", border: "#C4B5FD" },
  { bg: "#FEF3C7", fg: "#78350F", border: "#FCD34D" },
  { bg: "#FCE7F3", fg: "#831843", border: "#F9A8D4" },
  { bg: "#CCFBF1", fg: "#134E4A", border: "#5EEAD4" },
  { bg: "#E0E7FF", fg: "#312E81", border: "#A5B4FC" },
  { bg: "#FFE4E6", fg: "#881337", border: "#FDA4AF" },
  { bg: "#ECFCCB", fg: "#365314", border: "#BEF264" },
];

export function courseColors(courses: string[]) {
  const map: Record<string, (typeof PALETTE)[number]> = {};
  [...courses].sort().forEach((c, i) => (map[c] = PALETTE[i % PALETTE.length]));
  return map;
}

export function shortCourse(code: string) {
  const parts = code.split("-");
  return parts.length > 1 ? parts.slice(1).join("-") : code;
}

type Props = {
  room: RoomShape;
  seats?: Record<string, SeatInfo>;
  colors?: Record<string, (typeof PALETTE)[number]>;
  onSeatClick?: (row: number, col: number) => void;
  size?: "sm" | "md" | "lg";
  showRoll?: boolean;
  search?: string;
};

export default function SeatMap({ room, seats = {}, colors = {}, onSeatClick, size = "md", showRoll = true, search }: Props) {
  const broken = new Set(room.broken_seats.map(([r, c]) => `${r}-${c}`));
  const emptyRows = new Set(room.empty_rows || []);
  const cell = size === "sm" ? "h-9 w-9 text-[10px]" : size === "lg" ? "h-20 w-24 text-sm" : "h-14 w-16 text-xs";
  const cells = [];
  let index = 0;
  for (let r = 1; r <= room.rows; r++) {
    for (let c = 1; c <= room.cols; c++) {
      index++;
      const key = `${r}-${c}`;
      const exists = index <= room.capacity;
      const isBroken = broken.has(key);
      const s = seats[key];
      const label = `Row ${r} seat ${c}`;
      if (!exists) {
        cells.push(<div key={key} className={cell} aria-hidden />);
        continue;
      }
      const matched = search && s?.roll && s.roll.toUpperCase().includes(search.toUpperCase());
      let style: React.CSSProperties = {};
      let cls = `${cell} relative flex flex-col items-center justify-center rounded-md border-2 leading-tight`;
      let content: React.ReactNode = null;
      let title = label;
      if (isBroken) {
        cls += " border-attention bg-attention-light text-attention";
        content = <span className="font-bold">✕</span>;
        title += ": broken";
      } else if (s?.course) {
        const col = colors[s.course] || PALETTE[0];
        style = { background: col.bg, color: col.fg, borderColor: s.highlight ? "#E2641A" : col.border };
        if (s.highlight) cls += " ring-4 ring-attention";
        content = (
          <>
            <span className="font-bold">{shortCourse(s.course)}</span>
            {showRoll && size !== "sm" && <span className="font-mono">{s.roll}</span>}
            {s.accessible && (
              <span className="absolute right-0.5 top-0 text-[10px]" aria-label="accessible seat">
                ♿
              </span>
            )}
          </>
        );
        title += `: ${s.roll} ${s.name ? `(${s.name}) ` : ""}${s.course}${s.accessible ? ", accessible" : ""}`;
      } else if (emptyRows.has(r)) {
        cls += " border-dashed border-slate-300 bg-slate-50 text-slate-400";
        content = <span>rule</span>;
        title += ": kept empty by a rule";
      } else {
        cls += " border-slate-300 bg-white text-slate-400";
        content = size === "sm" ? null : <span>{`${r}·${c}`}</span>;
        title += ": free";
      }
      if (matched) cls += " outline outline-4 outline-offset-2 outline-brand-dark";
      cells.push(
        onSeatClick ? (
          <button key={key} type="button" className={`${cls} cursor-pointer hover:brightness-95`} style={style} title={title}
            aria-label={title} aria-pressed={isBroken} onClick={() => onSeatClick(r, c)}>
            {content}
          </button>
        ) : (
          <div key={key} className={cls} style={style} title={title} role="img" aria-label={title}>
            {content}
          </div>
        ),
      );
    }
  }
  return (
    <div className={`inline-block ${room.closed ? "opacity-50" : ""}`}>
      <div className="mb-2 rounded-md bg-brand-dark py-1 text-center text-xs font-semibold uppercase tracking-widest text-white">
        Front
      </div>
      <div className="grid gap-1" style={{ gridTemplateColumns: `repeat(${room.cols}, min-content)` }}>
        {cells}
      </div>
    </div>
  );
}

export function CourseLegend({ courses, colors }: { courses: { code: string; name: string; count?: number }[]; colors: ReturnType<typeof courseColors> }) {
  return (
    <ul className="flex flex-wrap gap-2" aria-label="Course colours">
      {courses.map((c) => {
        const col = colors[c.code];
        return (
          <li key={c.code} className="flex items-center gap-2 rounded-full border-2 px-3 py-1 text-sm font-semibold"
            style={{ background: col?.bg, color: col?.fg, borderColor: col?.border }}>
            <span className="font-bold">{shortCourse(c.code)}</span>
            <span>{c.code} · {c.name}{c.count !== undefined ? ` · ${c.count}` : ""}</span>
          </li>
        );
      })}
      <li className="flex items-center gap-2 rounded-full border-2 border-attention bg-attention-light px-3 py-1 text-sm font-semibold text-attention">
        ✕ Broken seat
      </li>
      <li className="flex items-center gap-2 rounded-full border-2 border-slate-300 px-3 py-1 text-sm font-semibold text-slate-600">
        ♿ Accessible seat
      </li>
    </ul>
  );
}
