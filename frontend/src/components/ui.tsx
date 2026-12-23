import type { ReactNode } from "react";

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div role="status" className="flex items-center gap-3 py-10 text-lg text-slate-600">
      <span className="pulse-dot inline-block h-3 w-3 rounded-full bg-brand" aria-hidden />
      {label}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div role="alert" className="my-4 rounded-xl border-2 border-attention bg-attention-light p-4 text-lg">
      <p className="font-semibold text-attention">Something went wrong</p>
      <p className="mt-1 text-slate-800">{message}</p>
      {onRetry && (
        <button className="btn-secondary mt-3" onClick={onRetry}>
          Try again
        </button>
      )}
    </div>
  );
}

export function Empty({ title, children }: { title: string; children?: ReactNode }) {
  return (
    <div className="my-6 rounded-xl border-2 border-dashed border-slate-300 p-8 text-center">
      <p className="text-xl font-semibold text-slate-700">{title}</p>
      {children && <div className="mt-2 text-slate-600">{children}</div>}
    </div>
  );
}

export function PageTitle({ title, subtitle, right }: { title: string; subtitle?: ReactNode; right?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div>
        <h1 className="text-3xl font-bold text-brand-dark">{title}</h1>
        {subtitle && <p className="mt-1 text-lg text-slate-600">{subtitle}</p>}
      </div>
      {right}
    </div>
  );
}

export function Card({ children, className = "" }: { children: ReactNode; className?: string }) {
  return <section className={`rounded-2xl border border-slate-200 bg-white p-5 shadow-sm ${className}`}>{children}</section>;
}

export function Stat({ label, value, tone = "default", hint }: { label: string; value: ReactNode; tone?: "default" | "good" | "warn"; hint?: ReactNode }) {
  const color = tone === "good" ? "text-brand" : tone === "warn" ? "text-attention" : "text-brand-dark";
  return (
    <Card>
      <p className="text-base font-medium text-slate-600">{label}</p>
      <p className={`mt-1 text-4xl font-bold tabular-nums ${color}`}>{value}</p>
      {hint && <p className="mt-1 text-sm text-slate-600">{hint}</p>}
    </Card>
  );
}

export function Badge({ children, tone = "default" }: { children: ReactNode; tone?: "default" | "good" | "warn" | "muted" }) {
  const cls =
    tone === "good"
      ? "bg-brand-light text-brand-dark"
      : tone === "warn"
        ? "bg-attention-light text-attention"
        : tone === "muted"
          ? "bg-slate-100 text-slate-600"
          : "bg-slate-100 text-slate-800";
  return <span className={`inline-flex items-center rounded-full px-3 py-0.5 text-sm font-semibold ${cls}`}>{children}</span>;
}

const STATUS: Record<string, { label: string; tone: "default" | "good" | "warn" | "muted" }> = {
  draft: { label: "Draft", tone: "default" },
  pending_approval: { label: "Waiting for approval", tone: "warn" },
  published: { label: "Published", tone: "good" },
  rejected: { label: "Rejected", tone: "warn" },
  superseded: { label: "Replaced", tone: "muted" },
};

export function PlanStatus({ status }: { status: string }) {
  const s = STATUS[status] || { label: status, tone: "default" as const };
  return <Badge tone={s.tone}>{s.label}</Badge>;
}

export function Notice({ tone = "info", children }: { tone?: "info" | "warn" | "good"; children: ReactNode }) {
  const cls =
    tone === "warn"
      ? "border-attention bg-attention-light"
      : tone === "good"
        ? "border-brand bg-brand-light"
        : "border-slate-300 bg-slate-50";
  return <div className={`my-3 rounded-xl border-l-8 p-4 text-lg ${cls}`}>{children}</div>;
}
