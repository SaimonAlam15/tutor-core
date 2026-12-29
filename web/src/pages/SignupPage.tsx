import { Link } from "react-router-dom";
import { register } from "../api";
import { PermissionWhy } from "../components/PermissionWhy";
import { PilotCodeField, useSignupCode } from "../components/PilotCodeField";
import { StudentAccountForm } from "../components/StudentAccountForm";

/** Student self-registration. POST /students/register signs the new account in, so the app
 * switches to the student home as soon as it returns. */
export function SignupPage() {
  const pilot = useSignupCode();
  return (
    <main className="login">
      <h1>Create your account</h1>
      <section className="notice bottom-gap">
        <p>
          <strong>You'll need a parent or guardian to agree before you can use the tutor.</strong>{" "}
          After you sign up, we'll give you a link to send them. They don't need an account, and
          they won't see your questions.
        </p>
        <PermissionWhy />
      </section>
      <StudentAccountForm
        submitLabel="Create account"
        busyLabel="Creating your account…"
        onSubmit={(body) => register("/students/register", pilot.withCode(body))}
        extraFields={
          <>
            {pilot.required && <PilotCodeField code={pilot.code} setCode={pilot.setCode} />}
            <p className="small muted">
              Read our{" "}
              <Link to="/privacy" target="_blank">
                privacy notice
              </Link>
              .
            </p>
          </>
        }
      />
      <p className="muted center-text">
        Already have an account? <Link to="/">Sign in</Link>
        <br />
        Are you a parent? <Link to="/signup/parent">Create a parent account</Link>
      </p>
    </main>
  );
}
