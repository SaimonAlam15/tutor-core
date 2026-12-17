import { Link } from "react-router-dom";
import { register } from "../api";
import { StudentAccountForm } from "../components/StudentAccountForm";

/** Student self-registration. POST /students/register signs the new account in, so the app
 * switches to the student home as soon as it returns. */
export function SignupPage() {
  return (
    <main className="login">
      <h1>Create your account</h1>
      <StudentAccountForm
        submitLabel="Create account"
        busyLabel="Creating your account…"
        onSubmit={(body) => register("/students/register", body)}
      />
      <p className="muted center-text">
        Already have an account? <Link to="/">Sign in</Link>
        <br />
        Are you a parent? <Link to="/signup/parent">Create a parent account</Link>
      </p>
    </main>
  );
}
