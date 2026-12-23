// A picture of the agent's LangGraph workflow. Each box lights up from the run's
// real steps (sent live from the backend), so a demo shows exactly where the agent is.

type Step = { step: string; status: string; message: string };

const NODES: { id: string; title: string; who: string; what: string; match: string[] }[] = [
  { id: "understand", title: "1. Understand", who: "Agent (Claude or offline parser)",
    what: "Reads your sentence and turns it into a structured change. Names are hidden from the model.", match: ["understand"] },
  { id: "confirm", title: "2. You confirm", who: "Exam cell (human)",
    what: "The agent stops here. Nothing changes until a person checks what it understood.", match: ["confirm"] },
  { id: "apply", title: "3. Apply change", who: "SeatSync",
    what: "Marks the room closed or the seats broken in the database.", match: ["apply"] },
  { id: "replan", title: "4. Re-plan", who: "OR-Tools solver",
    what: "Stage 1 keeps everyone else fixed. Stage 2 moves as few students as possible.", match: ["replan", "analyse", "stage1", "stage2"] },
  { id: "verify", title: "5. Verify", who: "Independent checker",
    what: "Re-checks every seating rule on the stored plan. It does not trust the solver.", match: ["verify"] },
  { id: "await_approval", title: "6. Controller approves", who: "Controller (human)",
    what: "Students are told only after the controller approves on the Approval page.", match: ["await_approval"] },
];

function stateOf(node: (typeof NODES)[number], steps: Step[]): "idle" | "running" | "done" | "failed" | "question" {
  const mine = steps.filter((s) => node.match.includes(s.step));
  if (!mine.length) return "idle";
  const last = mine[mine.length - 1];
  if (last.status === "failed") return "failed";
  if (last.status === "question") return "question";
  if (last.status === "running" || last.status === "waiting") return "running";
  return "done";
}

const STYLE = {
  idle: "border-slate-200 bg-white text-slate-500",
  running: "border-brand bg-brand-light text-brand-dark ring-2 ring-brand/40 pulse-dot",
  done: "border-brand bg-brand text-white",
  failed: "border-attention bg-attention-light text-attention",
  question: "border-amber-500 bg-amber-50 text-amber-800",
};
const ICON = { idle: "○", running: "…", done: "✓", failed: "!", question: "?" };

export default function AgentFlow({ steps }: { steps: Step[] }) {
  const explained = steps.some((s) => s.step === "explain");
  return (
    <div>
      <ol className="grid gap-2 sm:grid-cols-3 lg:grid-cols-6" aria-label="Agent workflow">
        {NODES.map((n, i) => {
          const st = stateOf(n, steps);
          return (
            <li key={n.id} className={`relative rounded-xl border-2 p-3 transition-colors ${STYLE[st]}`}>
              <p className="flex items-center justify-between font-bold">
                <span>{n.title}</span>
                <span aria-label={st}>{ICON[st]}</span>
              </p>
              <p className={`text-xs font-semibold uppercase tracking-wide ${st === "done" ? "text-white/80" : "text-slate-500"}`}>{n.who}</p>
              <p className={`mt-1 text-sm ${st === "done" ? "text-white/90" : "text-slate-700"}`}>{n.what}</p>
              {i < NODES.length - 1 && <span aria-hidden className="absolute -right-2 top-1/2 hidden -translate-y-1/2 text-lg text-slate-400 lg:block">›</span>}
            </li>
          );
        })}
      </ol>
      {explained && (
        <p className="mt-2 rounded-lg bg-attention-light p-2 text-sm font-semibold text-attention">
          No valid plan exists, so the agent took the other branch: it explains why (Stage 3) and suggests fixes instead of sending anything for approval.
        </p>
      )}
    </div>
  );
}
