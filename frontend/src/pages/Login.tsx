import { useState } from "react";
import { Navigate, useNavigate } from "react-router-dom";
import { api } from "../api";
import { useAuth, type Me } from "../auth";
import { Footer, Logo } from "../components/Layout";

export default function Login() {
  const { me, setMe } = useAuth();
  const navigate = useNavigate();
  const [mode, setMode] = useState<"student" | "staff">("student");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [roll, setRoll] = useState("");
  const [dob, setDob] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");

  if (me) return <Navigate to={me.home} replace />;

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      const m =
        mode === "student"
          ? await api<Me>("/api/auth/student/login", { body: { roll_number: roll, date_of_birth: dob } })
          : await api<Me>("/api/auth/staff/login", { body: { email, password } });
      setMe(m);
      navigate(m.home, { replace: true });
    } catch (err: any) {
      setError(err.message);
    } finally {
      setBusy(false);
    }
  }

  const tab = (value: "student" | "staff", title: string, hint: string) => (
    <button
      type="button"
      role="tab"
      aria-selected={mode === value}
      onClick={() => {
        setMode(value);
        setError(null);
      }}
      className={`flex-1 rounded-2xl border-2 p-4 text-left ${mode === value ? "border-brand bg-brand-light" : "border-slate-200 hover:border-brand"}`}
    >
      <span className="block text-xl font-bold text-brand-dark">{title}</span>
      <span className="text-sm text-slate-600">{hint}</span>
    </button>
  );

  return (
    <div className="flex min-h-screen flex-col bg-gradient-to-b from-brand-light to-white">
      <main className="mx-auto flex w-full max-w-lg flex-1 flex-col justify-center px-4 py-10">
        <div className="mb-8 text-center">
          <div className="inline-block">
            <Logo />
          </div>
          <p className="mt-2 text-lg text-slate-600">Exam seating, planned by a solver and approved by a person.</p>
        </div>
        <div role="tablist" className="mb-5 flex gap-3">
          {tab("student", "Student", "See your exam seat")}
          {tab("staff", "Staff", "Exam cell or controller")}
        </div>
        <form onSubmit={submit} className="rounded-2xl border border-slate-200 bg-white p-6 shadow-sm">
          {mode === "student" ? (
            <>
              <label className="label" htmlFor="roll">Roll number</label>
              <input id="roll" className="input mb-4 uppercase" autoComplete="username" value={roll}
                onChange={(e) => setRoll(e.target.value)} placeholder="e.g. CS001" required />
              <label className="label" htmlFor="dob">Date of birth</label>
              <input id="dob" type="date" className="input mb-2" value={dob} onChange={(e) => setDob(e.target.value)} required />
              <p className="mb-4 text-sm text-slate-500">Demo login only. A real version would use an OTP or the college login.</p>
            </>
          ) : (
            <>
              <label className="label" htmlFor="email">Email</label>
              <input id="email" type="email" className="input mb-4" autoComplete="username" value={email}
                onChange={(e) => setEmail(e.target.value)} required />
              <label className="label" htmlFor="password">Password</label>
              <input id="password" type="password" className="input mb-4" autoComplete="current-password" value={password}
                onChange={(e) => setPassword(e.target.value)} required />
            </>
          )}
          {error && (
            <p role="alert" className="mb-4 rounded-lg bg-attention-light p-3 font-semibold text-attention">
              {error}
            </p>
          )}
          <button className="btn-primary w-full" disabled={busy}>
            {busy ? "Signing in…" : "Sign in"}
          </button>
        </form>
      </main>
      <Footer />
    </div>
  );
}
