import { useEffect, useState } from "react";
import { Link, Navigate, Route, Routes } from "react-router-dom";
import { logout, refresh } from "./api";
import { useAuth } from "./auth";
import { FlagDetailPage } from "./pages/FlagDetailPage";
import { FlagQueuePage } from "./pages/FlagQueuePage";
import { LoginPage } from "./pages/LoginPage";

export function App() {
  const { signedIn, role } = useAuth();
  const [restoring, setRestoring] = useState(true);

  // a reload loses the in-memory access token: get a new one from the refresh cookie
  useEffect(() => {
    refresh().finally(() => setRestoring(false));
  }, []);

  if (restoring) return <p className="center muted">Loading…</p>;
  if (!signedIn) return <LoginPage />;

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
        {role !== "admin" ? (
          <p className="notice">
            This screen is for admins only. Your account is signed in as a {role ?? "user"}.
          </p>
        ) : (
          <Routes>
            <Route path="/admin/safety" element={<FlagQueuePage />} />
            <Route path="/admin/safety/:flagId" element={<FlagDetailPage />} />
            <Route path="*" element={<Navigate to="/admin/safety" replace />} />
          </Routes>
        )}
      </main>
    </>
  );
}
