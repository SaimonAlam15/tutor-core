import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api } from "../../api";
import { ConsentCheck } from "../../components/ConsentCheck";
import { StudentAccountForm } from "../../components/StudentAccountForm";
import type { StudentProfile } from "../../types";

/** POST /parents/me/children: creates the child's account, already linked. The parent stays
 * signed in as themselves; the child signs in on their own device with the login set here. */
export function AddChildPage() {
  const navigate = useNavigate();
  const [agreed, setAgreed] = useState(false);
  return (
    <>
      <Link to="/" className="back">
        ← Your children
      </Link>
      <h1>Add a child account</h1>
      <p className="muted small">
        Your child will sign in with the username or email and password you set here.
      </p>
      <StudentAccountForm
        forChild
        extraFields={<ConsentCheck checked={agreed} onChange={setAgreed} />}
        submitLabel="Create account"
        busyLabel="Creating the account…"
        onSubmit={async (body) => {
          const child = await api<StudentProfile>("/parents/me/children", {
            method: "POST",
            body: JSON.stringify({ ...body, consent: agreed }),
          });
          navigate(`/child/${child.id}`, { replace: true });
        }}
      />
    </>
  );
}
