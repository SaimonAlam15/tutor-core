import { useEffect, useState } from "react";
import { Link, Navigate, NavLink, Outlet, Route, Routes, useLocation, useNavigate } from "react-router-dom";
import { logout, refresh } from "./api";
import { useAuth } from "./auth";
import { FamiliesPage } from "./pages/admin/FamiliesPage";
import { FlagDetailPage } from "./pages/admin/FlagDetailPage";
import { FlagQueuePage } from "./pages/admin/FlagQueuePage";
import { pendingInvite } from "./invite";
import { ForgotPasswordPage } from "./pages/ForgotPasswordPage";
import { InvitePage } from "./pages/InvitePage";
import { LoginPage } from "./pages/LoginPage";
import { AddChildPage } from "./pages/parent/AddChildPage";
import { ChildAccountPage } from "./pages/parent/ChildAccountPage";
import { ChildPage } from "./pages/parent/ChildPage";
import { ChildSessionPage } from "./pages/parent/ChildSessionPage";
import { ParentHomePage } from "./pages/parent/ParentHomePage";
import { ParentProfilePage } from "./pages/parent/ParentProfilePage";
import { ManagePermissionPage } from "./pages/ManagePermissionPage";
import { PermissionPage } from "./pages/PermissionPage";
import { PrivacyPage } from "./pages/PrivacyPage";
import { ParentSignupPage } from "./pages/ParentSignupPage";
import { ResetPasswordPage } from "./pages/ResetPasswordPage";
import { SignupPage } from "./pages/SignupPage";
import { HomePage } from "./pages/student/HomePage";
import { ProfilePage } from "./pages/student/ProfilePage";
import { SessionPage } from "./pages/student/SessionPage";

/** A parent's permission links work signed out, and also on a phone where someone is signed in. */
const PERMISSION_ROUTES = (
  <>
    <Route path="/permission/:token" element={<PermissionPage />} />
    <Route path="/permission/manage/:token" element={<ManagePermissionPage />} />
  </>
);

function AdminOnly({ role }: { role: string | null }) {
  return (
    <p className="notice">
      This screen is for admins only. Your account is signed in as a {role ?? "user"}.
    </p>
  );
}

/** Where an unknown path (e.g. /signup just after signing up) goes: the pending invite if
 * there is one, else home. */
function Fallback({ home = "/" }: { home?: string }) {
  const token = pendingInvite();
  return <Navigate to={token ? `/invite/${token}` : home} replace />;
}

/** After signing in or signing up from an invite link, go back to the invite to accept it. */
function PendingInviteRedirect() {
  const navigate = useNavigate();
  const { pathname } = useLocation();
  useEffect(() => {
    const token = pendingInvite();
    if (token && !pathname.startsWith("/invite/")) navigate(`/invite/${token}`, { replace: true });
    // only when the signed-in app first opens
  }, []);
  return null;
}

function SignOutButton() {
  return (
    <button className="link" onClick={() => logout()}>
      Sign out
    </button>
  );
}

function AdminApp() {
  return (
    <>
      <PendingInviteRedirect />
      <header className="topbar">
        <Link to="/admin/safety" className="brand">
          Tutor admin
        </Link>
        <nav className="topnav">
          <NavLink to="/admin/safety">Safety flags</NavLink>
          <NavLink to="/admin/families">Families</NavLink>
          <SignOutButton />
        </nav>
      </header>
      <main>
        <Routes>
          {/* not a redirect: signing in also goes to "/", which left a redirect here blank */}
          <Route path="/" element={<FlagQueuePage />} />
          <Route path="/admin/safety" element={<FlagQueuePage />} />
          <Route path="/admin/safety/:flagId" element={<FlagDetailPage />} />
          <Route path="/admin/families" element={<FamiliesPage />} />
          <Route path="/invite/:token" element={<InvitePage />} />
          <Route path="/privacy" element={<PrivacyPage />} />
          {PERMISSION_ROUTES}
          <Route path="*" element={<Fallback home="/admin/safety" />} />
        </Routes>
      </main>
    </>
  );
}

function StudentApp() {
  return (
    <>
      <PendingInviteRedirect />
      <header className="topbar">
        <Link to="/" className="brand">
          Tutor
        </Link>
        <nav className="topnav">
          <NavLink to="/" end>
            Questions
          </NavLink>
          <NavLink to="/profile">Profile</NavLink>
          <SignOutButton />
        </nav>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/s/:sessionId" element={<SessionPage />} />
          <Route path="/profile" element={<ProfilePage />} />
          <Route path="/invite/:token" element={<InvitePage />} />
          <Route path="/privacy" element={<PrivacyPage />} />
          {PERMISSION_ROUTES}
          <Route path="/admin/*" element={<AdminOnly role="student" />} />
          <Route path="*" element={<Fallback />} />
        </Routes>
      </main>
    </>
  );
}

function ParentApp() {
  return (
    <>
      <PendingInviteRedirect />
      <header className="topbar">
        <Link to="/" className="brand">
          Tutor for parents
        </Link>
        <nav className="topnav">
          <NavLink to="/" end>
            Children
          </NavLink>
          <NavLink to="/profile">Profile</NavLink>
          <SignOutButton />
        </nav>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<ParentHomePage />} />
          <Route path="/children/new" element={<AddChildPage />} />
          <Route path="/child/:childId" element={<ChildPage />} />
          <Route path="/child/:childId/account" element={<ChildAccountPage />} />
          <Route path="/child/:childId/s/:sessionId" element={<ChildSessionPage />} />
          <Route path="/profile" element={<ParentProfilePage />} />
          <Route path="/invite/:token" element={<InvitePage />} />
          <Route path="/privacy" element={<PrivacyPage />} />
          {PERMISSION_ROUTES}
          <Route path="/admin/*" element={<AdminOnly role="parent" />} />
          <Route path="*" element={<Fallback />} />
        </Routes>
      </main>
    </>
  );
}

function SignedOut() {
  return (
    <Routes>
      <Route path="/forgot-password" element={<ForgotPasswordPage />} />
      <Route path="/signup" element={<SignupPage />} />
      <Route path="/signup/parent" element={<ParentSignupPage />} />
      <Route
        path="/invite/:token"
        element={
          <main>
            <InvitePage />
          </main>
        }
      />
      <Route
        path="/privacy"
        element={
          <main>
            <PrivacyPage />
            <Link to="/">Go to sign in</Link>
          </main>
        }
      />
      <Route
        element={
          <main>
            <Outlet />
          </main>
        }
      >
        {PERMISSION_ROUTES}
      </Route>
      <Route path="*" element={<LoginPage />} />
    </Routes>
  );
}

export function App() {
  const { signedIn, role } = useAuth();
  const { pathname } = useLocation();
  const [restoring, setRestoring] = useState(true);

  // a reload loses the in-memory access token: get a new one from the refresh cookie
  useEffect(() => {
    refresh().finally(() => setRestoring(false));
  }, []);

  if (restoring) return <p className="center muted">Loading…</p>;
  // from an email, so it has to work on a phone where someone is signed in
  if (pathname === "/reset-password") return <ResetPasswordPage />;
  if (!signedIn) return <SignedOut />;
  if (role === "admin") return <AdminApp />;
  if (role === "student") return <StudentApp />;
  return <ParentApp />;
}
