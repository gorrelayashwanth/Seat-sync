import { StrictMode, type ReactNode } from "react";
import { createRoot } from "react-dom/client";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth, type Role } from "./auth";
import Layout from "./components/Layout";
import { Loading } from "./components/ui";
import "./index.css";
import Approval from "./pages/Approval";
import ChangeLog from "./pages/ChangeLog";
import Dashboard from "./pages/Dashboard";
import LiveTransfer from "./pages/LiveTransfer";
import Login from "./pages/Login";
import MySeat from "./pages/MySeat";
import Replan from "./pages/Replan";
import Rooms from "./pages/Rooms";
import Rules from "./pages/Rules";
import SeatingPlan from "./pages/SeatingPlan";
import Upload from "./pages/Upload";
import Students from "./pages/Students";

// Hiding a page is only convenience: every API route also checks the role on the server.
function Only({ roles, children }: { roles: Role[]; children: ReactNode }) {
  const { me, loading } = useAuth();
  if (loading) return <Loading />;
  if (!me) return <Navigate to="/login" replace />;
  if (!roles.includes(me.role)) return <Navigate to={me.home} replace />;
  return <>{children}</>;
}

function Home() {
  const { me, loading } = useAuth();
  if (loading) return <Loading />;
  return <Navigate to={me ? me.home : "/login"} replace />;
}

const STAFF: Role[] = ["examcell", "controller"];

createRoot(document.getElementById("root")!).render(
  <StrictMode>
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route element={<Layout />}>
            <Route path="/" element={<Home />} />
            <Route path="/dashboard" element={<Only roles={STAFF}><Dashboard /></Only>} />
            <Route path="/live" element={<Only roles={STAFF}><LiveTransfer /></Only>} />
            <Route path="/students" element={<Only roles={STAFF}><Students /></Only>} />
            <Route path="/rooms" element={<Only roles={STAFF}><Rooms /></Only>} />
            <Route path="/rules" element={<Only roles={STAFF}><Rules /></Only>} />
            <Route path="/plan" element={<Only roles={STAFF}><SeatingPlan /></Only>} />
            <Route path="/upload" element={<Only roles={["examcell"]}><Upload /></Only>} />
            <Route path="/replan" element={<Only roles={["examcell"]}><Replan /></Only>} />
            <Route path="/approval" element={<Only roles={STAFF}><Approval /></Only>} />
            <Route path="/changelog" element={<Only roles={STAFF}><ChangeLog /></Only>} />
            <Route path="/my-seat" element={<Only roles={["student"]}><MySeat /></Only>} />
            <Route path="*" element={<Home />} />
          </Route>
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  </StrictMode>,
);
