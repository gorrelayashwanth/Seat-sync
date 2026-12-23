import { fmtTime } from "../api";
import type { Verifier } from "../types";
import { Card } from "./ui";

const RULE_NAMES: Record<string, string> = {
  one_seat_each: "Every student has exactly one seat",
  not_confirmed: "Only confirmed registrations are seated",
  clash: "No exam clashes",
  double_booked: "No seat has two students",
  closed_room: "No closed rooms used",
  unusable_seat: "No broken or missing seats used",
  capacity: "Room capacity respected",
  accessible_ground_floor: "Accessible seats on the ground floor",
  same_course_adjacent: "Same course not side by side or front/back",
  course_mismatch: "Seat course matches registration",
};

export default function VerifierCard({ verifier, onRecheck }: { verifier: Verifier; onRecheck?: () => void }) {
  if (!verifier || verifier.checked === undefined) return null;
  return (
    <Card className={verifier.ok ? "border-2 border-brand" : "border-2 border-attention"}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 className={`text-xl font-bold ${verifier.ok ? "text-brand-dark" : "text-attention"}`}>
          {verifier.ok ? "✓ Verifier: 0 violations" : `✕ Verifier: ${verifier.violation_count} violation(s)`}
        </h2>
        {onRecheck && <button className="btn-ghost" onClick={onRecheck}>Check again</button>}
      </div>
      <p className="text-slate-600">
        Independent check of the stored plan · {verifier.checked.students_seated} of {verifier.checked.students_expected} students seated ·{" "}
        {verifier.checked.rooms_used} rooms · {verifier.checked.confirmed_rules} confirmed rule(s) · checked {fmtTime(verifier.checked_at)}
      </p>
      {!verifier.ok && (
        <ul className="mt-2 max-h-60 list-disc overflow-auto pl-6">
          {verifier.violations.map((v, i) => (
            <li key={i}><strong>{RULE_NAMES[v.rule] || v.rule}</strong>: {v.message}</li>
          ))}
        </ul>
      )}
    </Card>
  );
}
