import { useEffect, useMemo, useState } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import SeatMap from "../components/SeatMap";
import SessionPicker from "../components/SessionPicker";
import { Card, ErrorBox, Loading, Notice, PageTitle } from "../components/ui";

type RoomCard = {
  key: string;
  id?: number;
  name: string;
  capacity: number;
  rows: number;
  cols: number;
  autoGrid: boolean;
  ground_floor: boolean;
  closed: boolean;
  broken_seats: number[][];
};

export function suggestGrid(capacity: number): [number, number] {
  if (capacity <= 0) return [1, 1];
  const cols = capacity >= 24 ? 8 : Math.max(1, Math.min(capacity, 6));
  return [Math.ceil(capacity / cols), cols];
}

function usable(r: RoomCard) {
  if (r.closed) return 0;
  const broken = new Set(r.broken_seats.map(([a, b]) => `${a}-${b}`));
  let n = 0;
  let idx = 0;
  for (let row = 1; row <= r.rows; row++)
    for (let col = 1; col <= r.cols; col++) {
      idx++;
      if (idx <= r.capacity && !broken.has(`${row}-${col}`)) n++;
    }
  return n;
}

let counter = 0;
const newKey = () => `new-${++counter}`;

export default function Rooms() {
  const { me } = useAuth();
  const canEdit = me?.role === "examcell";
  const [rooms, setRooms] = useState<RoomCard[] | null>(null);
  const [saved, setSaved] = useState<string>("");
  const [howMany, setHowMany] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [summary, setSummary] = useState<{ registered: number; accessible_needed: number } | null>(null);
  const [sel, setSel] = useState<{ exam_date: string; exam_session: string } | null>(null);

  async function load() {
    try {
      const data = await api<any[]>("/api/rooms");
      const cards = data.map((r) => ({ key: `id-${r.id}`, id: r.id, name: r.name, capacity: r.capacity, rows: r.rows, cols: r.cols,
        autoGrid: false, ground_floor: r.ground_floor, closed: r.closed, broken_seats: r.broken_seats }));
      setRooms(cards);
      setSaved(JSON.stringify(cards.map(strip)));
      setHowMany(String(cards.length || ""));
    } catch (e: any) {
      setError(e.message);
    }
  }
  useEffect(() => { load(); }, []);

  useEffect(() => {
    if (!sel) return;
    api(`/api/rooms/summary?exam_date=${sel.exam_date}&exam_session=${sel.exam_session}`).then(setSummary).catch(() => setSummary(null));
  }, [sel]);

  const totals = useMemo(() => {
    const list = rooms || [];
    return {
      usable: list.reduce((s, r) => s + usable(r), 0),
      ground: list.filter((r) => r.ground_floor).reduce((s, r) => s + usable(r), 0),
    };
  }, [rooms]);
  const dirty = rooms !== null && JSON.stringify(rooms.map(strip)) !== saved;

  function setCount(n: number) {
    if (!rooms || !Number.isFinite(n) || n < 0 || n > 60) return;
    if (n < rooms.length) {
      const removed = rooms.slice(n).map((r) => r.name || "(unnamed)");
      if (!window.confirm(`Remove ${removed.length} room(s): ${removed.join(", ")}?`)) return;
      setRooms(rooms.slice(0, n));
    } else {
      const extra: RoomCard[] = [];
      for (let i = rooms.length; i < n; i++) {
        const [r, c] = suggestGrid(40);
        extra.push({ key: newKey(), name: "", capacity: 40, rows: r, cols: c, autoGrid: true, ground_floor: false, closed: false, broken_seats: [] });
      }
      setRooms([...rooms, ...extra]);
    }
  }

  function update(key: string, patch: Partial<RoomCard>) {
    setRooms((prev) =>
      (prev || []).map((r) => {
        if (r.key !== key) return r;
        const next = { ...r, ...patch };
        if (patch.capacity !== undefined && next.autoGrid) {
          const [rr, cc] = suggestGrid(next.capacity);
          next.rows = rr;
          next.cols = cc;
        }
        next.broken_seats = next.broken_seats.filter(([a, b]) => a <= next.rows && b <= next.cols);
        return next;
      }),
    );
  }

  function toggleSeat(key: string, row: number, col: number) {
    setRooms((prev) =>
      (prev || []).map((r) => {
        if (r.key !== key) return r;
        const has = r.broken_seats.some(([a, b]) => a === row && b === col);
        return { ...r, broken_seats: has ? r.broken_seats.filter(([a, b]) => !(a === row && b === col)) : [...r.broken_seats, [row, col]] };
      }),
    );
  }

  async function save() {
    if (!rooms) return;
    const missing = rooms.filter((r) => !r.name.trim());
    if (missing.length) {
      setError("Every room needs a name.");
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await api("/api/rooms", { method: "PUT", body: { rooms: rooms.map((r) => ({ id: r.id, name: r.name.trim(), capacity: r.capacity, rows: r.rows, cols: r.cols, ground_floor: r.ground_floor, closed: r.closed, broken_seats: r.broken_seats })) } });
      await load();
      setMessage("Rooms saved.");
      setTimeout(() => setMessage(null), 3000);
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  if (!rooms) return error ? <ErrorBox message={error} onRetry={load} /> : <Loading />;

  const registered = summary?.registered ?? null;
  const diff = registered === null ? null : totals.usable - registered;

  return (
    <>
      <PageTitle title="Rooms" subtitle="Room name and capacity are all you need. Click a seat to mark it broken." right={<SessionPicker onChange={setSel} />} />
      <div className={`sticky top-0 z-10 mb-5 rounded-2xl border-2 p-4 ${diff !== null && diff < 0 ? "border-attention bg-attention-light" : "border-brand bg-brand-light"}`}>
        <div className="flex flex-wrap items-center gap-x-8 gap-y-2 text-xl">
          <span><strong className="tabular-nums">{totals.usable}</strong> usable seats</span>
          <span><strong className="tabular-nums">{registered ?? "—"}</strong> registered students</span>
          {diff !== null && (
            <span className={`font-bold ${diff < 0 ? "text-attention" : "text-brand-dark"}`}>
              {diff < 0 ? `⚠ ${-diff} seats short — add a room or repair seats` : `${diff} seats spare`}
            </span>
          )}
          {summary && summary.accessible_needed > totals.ground && (
            <span className="font-bold text-attention">⚠ {summary.accessible_needed} need accessible seats, {totals.ground} ground-floor seats</span>
          )}
          {canEdit && (
            <span className="ml-auto flex items-center gap-3">
              {dirty && <span className="text-base font-semibold text-attention">Unsaved changes</span>}
              <button className="btn-primary" onClick={save} disabled={busy || !dirty}>{busy ? "Saving…" : "Save rooms"}</button>
            </span>
          )}
        </div>
      </div>
      {error && <ErrorBox message={error} />}
      {message && <Notice tone="good">{message}</Notice>}
      {canEdit && (
        <Card className="mb-5">
          <label className="flex flex-wrap items-center gap-3 text-xl font-semibold" htmlFor="howmany">
            How many rooms?
            <input id="howmany" type="number" min={0} max={60} className="input w-28" value={howMany}
              onChange={(e) => setHowMany(e.target.value)}
              onBlur={() => setCount(parseInt(howMany || "0", 10))}
              onKeyDown={(e) => e.key === "Enter" && setCount(parseInt(howMany || "0", 10))} />
            <button className="btn-secondary" onClick={() => setCount(parseInt(howMany || "0", 10))}>Set</button>
          </label>
        </Card>
      )}
      {rooms.length === 0 && <Notice>No rooms yet. Enter how many rooms you have.</Notice>}
      <div className="grid gap-5 xl:grid-cols-2">
        {rooms.map((r, i) => (
          <Card key={r.key} className={r.closed ? "border-2 border-attention" : ""}>
            <div className="mb-3 flex flex-wrap items-end gap-3">
              <div>
                <label className="label" htmlFor={`name-${r.key}`}>Room name</label>
                <input id={`name-${r.key}`} className="input w-36" value={r.name} disabled={!canEdit} placeholder={`e.g. ${201 + i}`}
                  onChange={(e) => update(r.key, { name: e.target.value })} />
              </div>
              <div>
                <label className="label" htmlFor={`cap-${r.key}`}>Capacity</label>
                <input id={`cap-${r.key}`} type="number" min={1} max={500} className="input w-28" value={r.capacity} disabled={!canEdit}
                  onChange={(e) => update(r.key, { capacity: Math.max(1, Math.min(500, parseInt(e.target.value || "1", 10))) })} />
              </div>
              <div>
                <label className="label" htmlFor={`rows-${r.key}`}>Rows</label>
                <input id={`rows-${r.key}`} type="number" min={1} max={40} className="input w-20" value={r.rows} disabled={!canEdit}
                  onChange={(e) => update(r.key, { rows: Math.max(1, parseInt(e.target.value || "1", 10)), autoGrid: false })} />
              </div>
              <div>
                <label className="label" htmlFor={`cols-${r.key}`}>Seats per row</label>
                <input id={`cols-${r.key}`} type="number" min={1} max={40} className="input w-20" value={r.cols} disabled={!canEdit}
                  onChange={(e) => update(r.key, { cols: Math.max(1, parseInt(e.target.value || "1", 10)), autoGrid: false })} />
              </div>
            </div>
            {r.rows * r.cols < r.capacity && (
              <p className="mb-2 font-semibold text-attention">{r.rows} × {r.cols} = {r.rows * r.cols} seats is less than the capacity {r.capacity}.</p>
            )}
            <div className="mb-3 flex flex-wrap gap-5 text-lg">
              <label className="flex items-center gap-2">
                <input type="checkbox" className="h-5 w-5 accent-brand" checked={r.ground_floor} disabled={!canEdit}
                  onChange={(e) => update(r.key, { ground_floor: e.target.checked })} />
                Ground floor (accessible)
              </label>
              <label className="flex items-center gap-2">
                <input type="checkbox" className="h-5 w-5 accent-attention" checked={r.closed} disabled={!canEdit}
                  onChange={(e) => update(r.key, { closed: e.target.checked })} />
                Closed
              </label>
              <span className="text-slate-600"><strong>{usable(r)}</strong> usable · {r.broken_seats.length} broken</span>
            </div>
            <div className="overflow-x-auto">
              <SeatMap room={r} size="sm" onSeatClick={canEdit ? (row, col) => toggleSeat(r.key, row, col) : undefined} />
            </div>
          </Card>
        ))}
      </div>
    </>
  );
}

function strip(r: RoomCard) {
  const { key: _k, autoGrid: _a, ...rest } = r;
  return rest;
}
