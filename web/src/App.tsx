import { useEffect, useState } from "react";
import { Link, Navigate, NavLink, Route, Routes } from "react-router-dom";
import { logout, refresh } from "./api";
import { useAuth } from "./auth";
import { FlagDetailPage } from "./pages/admin/FlagDetailPage";
import { FlagQueuePage } from "./pages/admin/FlagQueuePage";
import { LoginPage } from "./pages/LoginPage";
import { SignupPage } from "./pages/SignupPage";
import { HomePage } from "./pages/student/HomePage";
import { ProfilePage } from "./pages/student/ProfilePage";
import { SessionPage } from "./pages/student/SessionPage";

function AdminOnly({ role }: { role: string | null }) {
  return (
    <p className="notice">
      This screen is for admins only. Your account is signed in as a {role ?? "user"}.
    </p>
  );
}

function AdminApp() {
  return (
    <>
      <header className="topbar">
        <Link to="/admin/safety" className="brand">
          Tutor admin
        </Link>
        <button className="link" onClick={() => logout()}>
          Sign out
        </button>
      </header>
      <main>
        <Routes>
          <Route path="/admin/safety" element={<FlagQueuePage />} />
          <Route path="/admin/safety/:flagId" element={<FlagDetailPage />} />
          <Route path="*" element={<Navigate to="/admin/safety" replace />} />
        </Routes>
      </main>
    </>
  );
}

function StudentApp() {
  return (
    <>
      <header className="topbar">
        <Link to="/" className="brand">
          Tutor
        </Link>
        <nav className="topnav">
          <NavLink to="/" end>
            Questions
          </NavLink>
          <NavLink to="/profile">Profile</NavLink>
        </nav>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/s/:sessionId" element={<SessionPage />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/admin/*" element={<AdminOnly role="student" />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </>
  );
}

/** Placeholder until the parent screens (sign up, children, reports) land. */
function ParentApp() {
  return (
    <>
      <header className="topbar">
        <span className="brand">Tutor for parents</span>
        <button className="link" onClick={() => logout()}>
          Sign out
        </button>
      </header>
      <main>
        <Routes>
          <Route path="/admin/*" element={<AdminOnly role="parent" />} />
          <Route
            path="*"
            element={<p className="notice">The parent screens are coming soon.</p>}
          />
        </Routes>
      </main>
    </>
  );
}

function SignedOut() {
  return (
    <Routes>
      <Route path="/signup" element={<SignupPage />} />
      <Route path="*" element={<LoginPage />} />
    </Routes>
  );
}

export function App() {
  const { signedIn, role } = useAuth();
  const [restoring, setRestoring] = useState(true);

  // a reload loses the in-memory access token: get a new one from the refresh cookie
  useEffect(() => {
    refresh().finally(() => setRestoring(false));
  }, []);

  if (restoring) return <p className="center muted">Loading…</p>;
  if (!signedIn) return <SignedOut />;
  if (role === "admin") return <AdminApp />;
  if (role === "student") return <StudentApp />;
  return <ParentApp />;
}
