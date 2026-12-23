import { useState } from "react";
import { api, download } from "../api";
import { Badge, Card, ErrorBox, Notice } from "./ui";

type PreviewRow = { row: number; state: string; data: Record<string, any>; errors: { field: string; message: string }[]; notes: string[] };
type Preview = { token: string; file: string; total: number; counts: Record<string, number>; rows: PreviewRow[] };

const TONE: Record<string, "good" | "warn" | "muted" | "default"> = { ready: "good", error: "warn", duplicate: "warn", skip: "muted" };
const LABEL: Record<string, string> = { ready: "Ready", error: "Error", duplicate: "Duplicate", skip: "Already stored" };

export default function UploadPanel({ onImported }: { onImported?: () => void }) {
  const [file, setFile] = useState<File | null>(null);
  const [preview, setPreview] = useState<Preview | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<string | null>(null);

  async function doPreview() {
    if (!file) return;
    setBusy(true);
    setError(null);
    setResult(null);
    try {
      const form = new FormData();
      form.append("file", file);
      setPreview(await api<Preview>("/api/uploads/preview", { form }));
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  async function confirm() {
    if (!preview) return;
    setBusy(true);
    try {
      const r = await api<{ imported: number; skipped: number }>(`/api/uploads/${preview.token}/confirm`, { method: "POST" });
      setResult(`Imported ${r.imported} registration(s). ${r.skipped} skipped.`);
      setPreview(null);
      setFile(null);
      onImported?.();
    } catch (e: any) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card>
      <h2 className="text-xl font-bold text-brand-dark">Backup: upload Excel or CSV</h2>
      <p className="text-slate-600">Same fields and the same checks as the live connection. Nothing is imported until you confirm.</p>
      <div className="mt-3 flex flex-wrap items-center gap-3">
        <input type="file" accept=".csv,.xlsx" aria-label="Registration file" className="text-base"
          onChange={(e) => { setFile(e.target.files?.[0] || null); setPreview(null); }} />
        <button className="btn-secondary" disabled={!file || busy} onClick={doPreview}>Preview</button>
        <button className="btn-ghost" onClick={() => download("/api/uploads/template", "template.xlsx").catch((e) => setError(e.message))}>
          Download template
        </button>
      </div>
      {error && <ErrorBox message={error} />}
      {result && <Notice tone="good">{result}</Notice>}
      {preview && (
        <div className="mt-4">
          <div className="mb-2 flex flex-wrap items-center gap-2 text-lg">
            <strong>{preview.file}</strong>: {preview.total} rows ·
            {Object.entries(preview.counts).map(([k, v]) => (
              <Badge key={k} tone={TONE[k]}>{LABEL[k] || k}: {v}</Badge>
            ))}
          </div>
          <div className="max-h-96 overflow-auto rounded-xl border border-slate-200">
            <table className="table-base">
              <thead className="sticky top-0 bg-white">
                <tr><th>Row</th><th>Status</th><th>Roll</th><th>Course</th><th>Exam</th><th>Problems</th></tr>
              </thead>
              <tbody>
                {preview.rows.map((r) => (
                  <tr key={r.row} className={r.state === "ready" ? "" : "bg-attention-light/40"}>
                    <td>{r.row}</td>
                    <td><Badge tone={TONE[r.state]}>{LABEL[r.state] || r.state}</Badge></td>
                    <td className="font-mono">{String(r.data.roll_number ?? "")}</td>
                    <td>{String(r.data.course_code ?? "")}</td>
                    <td>{String(r.data.exam_date ?? "")} {String(r.data.exam_session ?? "")}</td>
                    <td className="text-sm">
                      {r.errors.map((e, i) => <div key={i}><strong>{e.field}</strong>: {e.message}</div>)}
                      {r.notes.map((n, i) => <div key={`n${i}`}>{n}</div>)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex gap-3">
            <button className="btn-primary" disabled={busy || !preview.counts.ready} onClick={confirm}>
              Import {preview.counts.ready || 0} ready row(s)
            </button>
            <button className="btn-ghost" onClick={() => setPreview(null)}>Cancel</button>
          </div>
        </div>
      )}
    </Card>
  );
}
