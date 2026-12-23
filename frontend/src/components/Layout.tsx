import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useAuth } from "../auth";

const NAV: Record<string, { to: string; label: string }[]> = {
  examcell: [
    { to: "/dashboard", label: "Dashboard" },
    { to: "/live", label: "Live transfer" },
    { to: "/upload", label: "Upload data" },
    { to: "/students", label: "Students" },
    { to: "/rooms", label: "Rooms" },
    { to: "/rules", label: "Rules" },
    { to: "/plan", label: "Seating plan" },
    { to: "/replan", label: "Re-plan" },
    { to: "/changelog", label: "Change log" },
  ],
  controller: [
    { to: "/approval", label: "Approval" },
    { to: "/dashboard", label: "Dashboard" },
    { to: "/live", label: "Live transfer" },
    { to: "/students", label: "Students" },
    { to: "/plan", label: "Seating plan" },
    { to: "/changelog", label: "Change log" },
  ],
  student: [{ to: "/my-seat", label: "My seat" }],
};

const ROLE_LABEL: Record<string, string> = { examcell: "Exam cell", controller: "Controller", student: "Student" };

export function Logo() {
  return (
    <span className="flex items-center gap-2 text-2xl font-extrabold tracking-tight text-brand-dark">
      <img src="/favicon.svg" alt="" className="h-8 w-8" />
      SeatSync
    </span>
  );
}

export default function Layout() {
  const { me, logout } = useAuth();
  const navigate = useNavigate();
  const items = me ? NAV[me.role] : [];
  return (
    <div className="flex min-h-screen flex-col">
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-[1500px] flex-wrap items-center gap-x-6 gap-y-2 px-4 py-3">
          <Logo />
          <nav aria-label="Main" className="flex flex-1 flex-wrap gap-1">
            {items.map((i) => (
              <NavLink
                key={i.to}
                to={i.to}
                className={({ isActive }) =>
                  `rounded-lg px-3 py-1.5 text-base font-semibold ${isActive ? "bg-brand-dark text-white" : "text-brand-dark hover:bg-brand-light"}`
                }
              >
                {i.label}
              </NavLink>
            ))}
          </nav>
          {me && (
            <div className="flex items-center gap-3">
              <span className="text-right text-sm leading-tight">
                <span className="block font-semibold">{me.name}</span>
                <span className="text-slate-500">{ROLE_LABEL[me.role]}</span>
              </span>
              <button
                className="btn-ghost"
                onClick={async () => {
                  await logout();
                  navigate("/login");
                }}
              >
                Log out
              </button>
            </div>
          )}
        </div>
      </header>
      <main className="mx-auto w-full max-w-[1500px] flex-1 px-4 py-6">
        <Outlet />
      </main>
      <Footer />
    </div>
  );
}

export function Footer() {
  return (
    <footer className="border-t border-slate-200 py-3 text-center text-sm text-slate-500">
      SeatSync prototype · <span className="rounded bg-attention-light px-2 py-0.5 font-semibold text-attention">Demo data</span>{" "}
      · invented names and example.com emails only
    </footer>
  );
}
