import type { Explanation } from "../types";

export default function Explain({ explanation, title = "No valid plan is possible" }: { explanation: Explanation; title?: string }) {
  return (
    <div role="alert" className="my-4 rounded-2xl border-2 border-attention bg-attention-light p-5">
      <h2 className="text-2xl font-bold text-attention">{title}</h2>
      <p className="mt-2 text-lg font-semibold">Why</p>
      <ul className="ml-6 list-disc text-lg">
        {explanation.reasons.map((r, i) => <li key={i}>{r}</li>)}
      </ul>
      <p className="mt-3 text-lg font-semibold">What you can do</p>
      <ul className="ml-6 list-disc text-lg">
        {explanation.suggestions.map((s, i) => <li key={i}>{s}</li>)}
      </ul>
      <p className="mt-3 text-sm text-slate-600">No rule was broken to force a plan. Nothing was saved.</p>
    </div>
  );
}
