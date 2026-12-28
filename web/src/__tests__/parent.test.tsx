import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import type { ChildReport, SessionDetail } from "../types";

const token = (role: string) => `x.${btoa(JSON.stringify({ role }))}.y`;
const T0 = "2026-12-17T09:00:00Z";
const child = {
  id: "c1",
  display_name: "Rafi",
  grade: 8,
  board: "cambridge",
  language: "English",
  interests: "",
  date_of_birth: "2013-01-01",
  permission: "given",
  parent_refused: false,
  deletion_due: null,
  link_requests: 0,
};
const summary = {
  id: "sess1",
  subject: "maths",
  grade: 8,
  question: "Solve 3x + 5 = 20",
  status: "solved",
  attempts_used: 1,
  attempts_left: 0,
  hints_given: 0,
  can_request_solution: false,
  created_at: T0,
};
const report: ChildReport = {
  student_id: "c1",
  display_name: "Rafi",
  grade: 8,
  days: 7,
  since: "2026-12-11T00:00:00Z",
  until: T0,
  sessions: 3,
  solved: 2,
  solved_first_try: 1,
  solution_shown: 1,
  still_open: 0,
  hints_used: 4,
  attempts: 5,
  topics: [{ topic: "linear equations", sessions: 3, solved: 2 }],
  learn_sessions: 0,
  explored_topics: [],
  by_day: [
    { day: "2026-12-16", sessions: 1 },
    { day: "2026-12-17", sessions: 2 },
  ],
  recent: [summary as ChildReport["recent"][number]],
};

type Handler = (url: string, init?: RequestInit) => [number, unknown];
let handler: Handler;
const calls: { url: string; init?: RequestInit }[] = [];

beforeEach(() => {
  calls.length = 0;
  sessionStorage.clear();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      const [status, body] = handler(url, init);
      return new Response(JSON.stringify(body), { status });
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const bodyOf = (url: string) =>
  JSON.parse(calls.find((c) => c.url === url && c.init?.body)!.init!.body as string);

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

function asParent(routes: Handler) {
  handler = (url, init) =>
    url === "/auth/refresh" ? [200, { access_token: token("parent") }] : routes(url, init);
}

describe("parent sign up", () => {
  it("registers with just name, email and password (reports default to weekly on the server)", async () => {
    let signedUp = false;
    handler = (url) => {
      if (url === "/auth/refresh") return [401, {}];
      if (url === "/parents/register") {
        signedUp = true;
        return [201, { access_token: token("parent") }];
      }
      if (url === "/parents/me/children" && signedUp) return [200, []];
      return [404, {}];
    };
    renderAt("/signup/parent");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your name"), "Mum");
    await user.type(screen.getByLabelText("Email"), "mum@example.com");
    await user.type(screen.getByLabelText(/^Password/), "longenough");
    expect(screen.queryByLabelText("Progress reports")).toBeNull();
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByText(/No children linked yet/)).toBeInTheDocument();
    expect(bodyOf("/parents/register")).toEqual({
      display_name: "Mum",
      email: "mum@example.com",
      password: "longenough",
    });
  });
});

describe("parent sign up with a pilot code", () => {
  it("sends the code the parent typed", async () => {
    handler = (url) => {
      if (url === "/auth/signup-options") return [200, { code_required: true }];
      if (url === "/parents/register") return [403, { detail: "that pilot code isn't right" }];
      return [401, {}];
    };
    renderAt("/signup/parent");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your name"), "Mum");
    await user.type(screen.getByLabelText("Email"), "mum@example.com");
    await user.type(screen.getByLabelText(/^Password/), "longenough");
    await user.type(await screen.findByLabelText(/^Pilot code/), "dhaka-pilot");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("pilot code isn't right");
    expect(bodyOf("/parents/register")).toEqual({
      display_name: "Mum",
      email: "mum@example.com",
      password: "longenough",
      signup_code: "dhaka-pilot",
    });
  });
});

describe("parent app", () => {
  it("adds a child account and opens the child's report", async () => {
    asParent((url, init) => {
      if (url === "/parents/me/children" && init?.method === "POST") return [201, child];
      if (url === "/parents/me/children") return [200, []];
      if (url === "/parents/me/children/c1/report") return [200, { ...report, sessions: 0, recent: [] }];
      return [404, {}];
    });
    renderAt("/");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("link", { name: "Add a child account" }));
    await user.type(await screen.findByLabelText("Child's name"), "Rafi");
    await user.type(screen.getByLabelText("Username"), "rafi");
    await user.type(screen.getByLabelText("Date of birth"), "2013-05-01");
    await user.type(screen.getByLabelText(/^Password/), "longenough");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(calls.some((c) => c.init?.body)).toBe(false); // not before agreeing to the notice
    await user.click(screen.getByRole("checkbox", { name: /parent or guardian/ }));
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("heading", { name: "Rafi" })).toBeInTheDocument();
    expect(bodyOf("/parents/me/children")).toMatchObject({
      display_name: "Rafi",
      username: "rafi",
      date_of_birth: "2013-05-01",
      consent: true,
    });
    expect(screen.getByText("No questions in this period.")).toBeInTheDocument();
  });

  it("shows the report and switches the period", async () => {
    asParent((url) => {
      if (url.startsWith("/parents/me/children/c1/report")) {
        return [200, url.endsWith("days=30") ? { ...report, days: 30, sessions: 9 } : report];
      }
      return [404, {}];
    });
    renderAt("/child/c1");
    expect(await screen.findByText("linear equations")).toBeInTheDocument();
    expect(screen.getByText("first try, no hints").previousSibling).toHaveTextContent("1");
    expect(screen.getByText("Solve 3x + 5 = 20")).toBeInTheDocument();
    expect(screen.getByText(/: 2 questions/)).toBeInTheDocument(); // the table view

    await userEvent.setup().click(screen.getByRole("button", { name: "Last 30 days" }));
    expect(await screen.findByText("9")).toBeInTheDocument();
  });

  it("lists topics explored in Learn chats separately", async () => {
    const learnChat = { ...summary, id: "l1", mode: "learn", question: "What are fractions?" };
    asParent((url) =>
      url.startsWith("/parents/me/children/c1/report")
        ? [200, { ...report, learn_sessions: 2, explored_topics: ["fractions", "angles"], recent: [learnChat] }]
        : [404, {}],
    );
    renderAt("/child/c1");
    expect(await screen.findByText("Topics explored")).toBeInTheDocument();
    expect(screen.getByText(/opened 2 Learn chats to understand/)).toBeInTheDocument();
    expect(screen.getByText("angles")).toBeInTheDocument();
    expect(screen.getByText("Learn")).toHaveClass("pill", "learn"); // the recent chat's pill
  });

  it("shows a child's session read-only", async () => {
    const detail: SessionDetail = {
      ...(summary as SessionDetail),
      turns: [
        {
          position: 0,
          action: "start",
          student_input: null,
          step: "nudge",
          created_at: T0,
          reply: { step: "nudge", message: "What could you do first?", flags: { safety_concern: false, off_topic: false } },
        },
        {
          position: 1,
          action: "answer",
          student_input: "x = 5",
          step: "check_feedback",
          created_at: "t1",
          reply: { step: "check_feedback", message: "Yes!", answer_verdict: "correct", flags: { safety_concern: false, off_topic: false } },
        },
      ],
    };
    asParent((url) =>
      url === "/parents/me/children/c1/sessions/sess1" ? [200, detail] : [404, {}],
    );
    renderAt("/child/c1/s/sess1");
    expect(await screen.findByText("x = 5")).toBeInTheDocument();
    expect(screen.getByText("Correct!")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Hint" })).toBeNull();
    expect(screen.queryByLabelText("Your answer")).toBeNull();
  });

  it("saves the report frequency", async () => {
    asParent((url, init) => {
      if (url === "/parents/me" && init?.method === "PATCH") {
        return [200, { id: "p1", display_name: "Mum", report_frequency: "daily" }];
      }
      if (url === "/parents/me") return [200, { id: "p1", display_name: "Mum", report_frequency: "weekly" }];
      return [404, {}];
    });
    renderAt("/profile");
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Progress reports"), "daily");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("button", { name: "Saved" })).toBeInTheDocument();
    expect(bodyOf("/parents/me")).toEqual({ report_frequency: "daily" });
  });
});

describe("invite links", () => {
  it("copies a new invite link with the Copy button", async () => {
    asParent((url) => {
      if (url === "/parents/me/children") return [200, []];
      if (url === "/invites") return [201, { token: "tok9", invitee_role: "student", expires_at: T0 }];
      return [404, {}];
    });
    renderAt("/");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Create invite link" }));
    await user.click(await screen.findByRole("button", { name: "Copy" }));
    // userEvent.setup() gives the page a fake clipboard we can read back
    expect(await navigator.clipboard.readText()).toBe(`${window.location.origin}/app/invite/tok9`);
    expect(screen.getByRole("button", { name: "Copied" })).toBeInTheDocument();
  });

  const preview = {
    inviter_name: "Rafi",
    inviter_role: "student",
    invitee_role: "parent",
    needs_consent: true,
    expires_at: T0,
  };

  it("signed out: shows who invited you, then accepts after sign-in", async () => {
    let signedIn = false;
    handler = (url) => {
      if (url === "/auth/refresh") return [401, {}];
      if (url === "/invites/tok1") return [200, preview];
      if (url === "/auth/login") {
        signedIn = true;
        return [200, { access_token: token("parent") }];
      }
      if (url === "/invites/tok1/accept" && signedIn) {
        return [200, { parent_id: "p1", student_id: "c1", linked_with: "Rafi", status: "linked" }];
      }
      if (url === "/parents/me/children") return [200, []];
      return [404, {}];
    };
    renderAt("/invite/tok1");
    const user = userEvent.setup();
    expect(await screen.findByText(/as their parent/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Create a parent account" })).toHaveAttribute(
      "href",
      "/signup/parent",
    );
    expect(sessionStorage.getItem("pendingInvite")).toBe("tok1");

    await user.click(screen.getByRole("link", { name: "I already have an account" }));
    await user.type(await screen.findByLabelText("Email or username"), "mum@example.com");
    await user.type(screen.getByLabelText("Password"), "longenough");
    await user.click(screen.getByRole("button", { name: "Sign in" }));

    // back on the invite page, signed in
    expect(await screen.findByRole("button", { name: "Accept" })).toBeDisabled();
    await user.click(screen.getByRole("checkbox", { name: /I'm Rafi's parent or guardian/ }));
    await user.click(screen.getByRole("button", { name: "Accept" }));
    expect(bodyOf("/invites/tok1/accept")).toEqual({ consent: true });
    expect(await screen.findByText("You're now linked with Rafi.")).toBeInTheDocument();
    expect(sessionStorage.getItem("pendingInvite")).toBeNull();
  });

  it("tells a student that a parent invite isn't for them", async () => {
    handler = (url) => {
      if (url === "/auth/refresh") return [200, { access_token: token("student") }];
      if (url === "/invites/tok1") return [200, preview];
      return [404, {}];
    };
    renderAt("/invite/tok1");
    expect(await screen.findByText(/signed in as a student/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Accept" })).toBeNull();
  });

  it("explains an expired or used invite", async () => {
    handler = (url) => {
      if (url === "/auth/refresh") return [401, {}];
      return [410, { detail: "this invite has expired or was already used" }];
    };
    renderAt("/invite/old");
    expect(await screen.findByText(/expired or was already used. Ask for a new one/)).toBeInTheDocument();
    expect(sessionStorage.getItem("pendingInvite")).toBeNull();
  });
});
