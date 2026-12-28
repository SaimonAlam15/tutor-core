import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { splitFirstSentence } from "../components/Transcript";
import type { SessionDetail, TurnView } from "../types";

const token = (role: string) => `x.${btoa(JSON.stringify({ role }))}.y`;
const T0 = "2026-12-17T09:00:00Z";

const reply = (step: string, message: string, extra: object = {}) => ({
  step,
  message,
  flags: { safety_concern: false, off_topic: false, safety_level: "none" },
  ...extra,
});
const turn = (position: number, action: string, input: string | null, r: object, at = T0) =>
  ({ position, action, student_input: input, step: "nudge", reply: r, created_at: at }) as TurnView;

const session: SessionDetail = {
  id: "sess1",
  mode: "solve",
  subject: "maths",
  grade: 8,
  question: "Solve 3x + 5 = 20",
  status: "open",
  attempts_used: 0,
  attempts_left: 3,
  hints_given: 0,
  can_request_solution: false,
  created_at: T0,
  turns: [turn(0, "start", null, reply("nudge", "What could you do to both sides of $3x + 5 = 20$?"))],
};

type Handler = (url: string, init?: RequestInit) => [number, unknown];
let handler: Handler;
const calls: { url: string; init?: RequestInit }[] = [];

beforeEach(() => {
  calls.length = 0;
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

const bodyOf = (url: string) => JSON.parse(calls.find((c) => c.url === url && c.init?.body)!.init!.body as string);

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

/** Signed in as a student; `routes` answers the API calls after /auth/refresh. */
function asStudent(routes: Handler) {
  handler = (url, init) =>
    url === "/auth/refresh" ? [200, { access_token: token("student") }] : routes(url, init);
}

describe("student sign up", () => {
  it("registers with a username and lands on the home screen", async () => {
    let signedUp = false;
    handler = (url) => {
      if (url === "/auth/refresh") return [401, { detail: "no cookie" }];
      if (url === "/students/register") {
        signedUp = true;
        return [201, { access_token: token("student") }];
      }
      if (url === "/sessions" && signedUp) return [200, []];
      return [404, {}];
    };
    renderAt("/signup");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your name"), "Rafi");
    await user.selectOptions(screen.getByLabelText("Grade"), "9");
    await user.type(screen.getByLabelText(/^Things you like/), "cricket");
    await user.type(screen.getByLabelText("Username"), "rafi_9");
    await user.type(screen.getByLabelText("Date of birth"), "2013-05-01");
    await user.type(screen.getByLabelText(/^Password/), "longenough");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByText(/Ask your first question/)).toBeInTheDocument();
    expect(bodyOf("/students/register")).toEqual({
      display_name: "Rafi",
      grade: 9,
      date_of_birth: "2013-05-01",
      board: "cambridge",
      language: "English",
      interests: "cricket",
      username: "rafi_9",
      password: "longenough",
    });
  });

  it("shows the server's message when the login is taken", async () => {
    handler = (url) =>
      url === "/students/register" ? [409, { detail: "username already registered" }] : [401, {}];
    renderAt("/signup");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your name"), "Rafi");
    await user.type(screen.getByLabelText("Username"), "rafi");
    await user.type(screen.getByLabelText("Date of birth"), "2013-05-01");
    await user.type(screen.getByLabelText(/^Password/), "longenough");
    await user.click(screen.getByRole("button", { name: "Create account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("username already registered");
  });
});

describe("pilot lockdown", () => {
  it("asks for the pilot code when the server needs one and sends it", async () => {
    handler = (url) => {
      if (url === "/auth/signup-options") return [200, { code_required: true }];
      if (url === "/students/register") return [403, { detail: "that pilot code isn't right" }];
      return [401, {}];
    };
    renderAt("/signup");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your name"), "Rafi");
    await user.type(screen.getByLabelText("Username"), "rafi");
    await user.type(screen.getByLabelText("Date of birth"), "2013-05-01");
    await user.type(screen.getByLabelText(/^Password/), "longenough");
    await user.type(await screen.findByLabelText(/^Pilot code/), " dhaka-pilot ");
    await user.click(screen.getByRole("button", { name: "Create account" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("pilot code isn't right");
    expect(bodyOf("/students/register").signup_code).toBe("dhaka-pilot");
  });

  it("hides the pilot code box when sign-up is open", async () => {
    handler = (url) =>
      url === "/auth/signup-options" ? [200, { code_required: false }] : [401, {}];
    renderAt("/signup");
    await screen.findByLabelText("Your name");
    expect(screen.queryByLabelText(/^Pilot code/)).toBeNull();
  });

  it("shows the daily limit message when a new question is refused", async () => {
    asStudent((url, init) => {
      if (url === "/sessions" && init?.method === "POST")
        return [429, { detail: "You've asked 20 questions today. Come back tomorrow!" }];
      if (url === "/sessions") return [200, []];
      return [404, {}];
    });
    renderAt("/");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your question"), "Solve 3x + 5 = 20");
    await user.click(screen.getByRole("button", { name: "Ask the tutor" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Come back tomorrow");
  });
});

describe("student home and tutor chat", () => {
  it("starts a session and shows the tutor's first reply with rendered maths", async () => {
    asStudent((url, init) => {
      if (url === "/sessions" && init?.method === "POST") return [201, session];
      if (url === "/sessions") return [200, []];
      return [404, {}];
    });
    const { container } = renderAt("/");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your question"), "Solve 3x + 5 = 20");
    await user.click(screen.getByRole("button", { name: "Ask the tutor" }));

    expect(await screen.findByText(/What could you do to both sides/)).toBeInTheDocument();
    expect(container.querySelector(".bubble.tutor .katex")).not.toBeNull();
    expect(bodyOf("/sessions")).toEqual({
      question: "Solve 3x + 5 = 20",
      subject: "maths",
      mode: "solve",
    });
    // only one request for the session: the new session came along with the navigation
    expect(calls.filter((c) => c.url === "/sessions/sess1")).toHaveLength(0);
    expect(screen.getByText("3 tries left")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Show solution" })).toBeNull();
  });

  it("lists past sessions with their status", async () => {
    asStudent((url) =>
      url === "/sessions" ? [200, [{ ...session, status: "solved" }]] : [404, {}],
    );
    renderAt("/");
    expect(await screen.findByText("Solve 3x + 5 = 20")).toBeInTheDocument();
    expect(screen.getByText("Solved")).toHaveClass("pill");
  });

  it("checks a wrong answer and shows the hint the server added, without a fake request", async () => {
    asStudent((url) => {
      if (url === "/sessions/sess1") return [200, session];
      if (url === "/sessions/sess1/actions") {
        return [
          200,
          {
            session: { ...session, attempts_used: 1, attempts_left: 2, hints_given: 1 },
            turns: [
              turn(1, "answer", "x = 6", reply("check_feedback", "Not quite.", { answer_verdict: "incorrect" }), "t1"),
              turn(2, "hint", null, reply("hint", "Subtract 5 from both sides first."), "t1"),
            ],
          },
        ];
      }
      return [404, {}];
    });
    renderAt("/s/sess1");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your answer"), "x = 6");
    await user.click(screen.getByRole("button", { name: "Check" }));

    expect(await screen.findByText("Subtract 5 from both sides first.")).toBeInTheDocument();
    expect(screen.getByText("Not quite", { selector: ".verdict" })).toBeInTheDocument();
    expect(bodyOf("/sessions/sess1/actions")).toEqual({ type: "answer", text: "x = 6" });
    const studentSaid = [...document.querySelectorAll(".bubble.student")].map((b) => b.textContent);
    expect(studentSaid).toEqual(["x = 6"]); // no "Can I have a hint?" for the automatic hint
    expect(screen.getByText("2 tries left")).toBeInTheDocument();
  });

  it("marks a correct step as correct and keeps the question open", async () => {
    asStudent((url) => {
      if (url === "/sessions/sess1") return [200, session];
      if (url === "/sessions/sess1/actions") {
        return [200, {
          session,
          turns: [turn(1, "answer", "3x = 15", reply("check_feedback", "Yes! What is x?", { answer_verdict: "correct_step" }), "t1")],
        }];
      }
      return [404, {}];
    });
    renderAt("/s/sess1");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your answer"), "3x = 15");
    await user.click(screen.getByRole("button", { name: "Check" }));

    expect(await screen.findByText("Correct!")).toHaveClass("verdict", "correct");
    expect(screen.queryByText("Not quite")).toBeNull();
    expect(screen.getByText("3 tries left")).toBeInTheDocument();
    expect(screen.getByLabelText("Your answer")).toBeInTheDocument();
  });

  it("answers with the maths buttons, previews the maths and sends it on Enter", async () => {
    asStudent((url) => {
      if (url === "/sessions/sess1") return [200, session];
      if (url === "/sessions/sess1/actions") {
        return [200, {
          session,
          turns: [turn(1, "answer", "$x^{2}$ + 2x + 10", reply("check_feedback", "Yes!", { answer_verdict: "correct_step" }), "t1")],
        }];
      }
      return [404, {}];
    });
    renderAt("/s/sess1");
    const user = userEvent.setup();
    const box = await screen.findByLabelText("Your answer");
    await user.type(box, "x");
    await user.click(screen.getByRole("button", { name: "Power, like x²" }));
    await user.keyboard("2{End} + 2x + 10");
    expect(box).toHaveValue("$x^{2}$ + 2x + 10");
    expect(document.querySelector(".action-bar .math-preview .katex")).not.toBeNull();
    await user.keyboard("{Enter}");

    expect(await screen.findByText("Correct!")).toBeInTheDocument();
    expect(bodyOf("/sessions/sess1/actions")).toEqual({ type: "answer", text: "$x^{2}$ + 2x + 10" });
    expect(document.querySelector(".bubble.student .katex")).not.toBeNull();
  });

  it("asks for a hint and an explanation in the student's chosen style", async () => {
    let n = 0;
    asStudent((url) => {
      if (url === "/sessions/sess1") return [200, session];
      if (url === "/sessions/sess1/actions") {
        n += 1;
        return [200, { session, turns: [turn(n, n === 1 ? "hint" : "explain", n === 1 ? null : "in Bangla", reply("hint", `reply ${n}`), `t${n}`)] }];
      }
      return [404, {}];
    });
    renderAt("/s/sess1");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Hint" }));
    expect(await screen.findByText("reply 1")).toBeInTheDocument();
    expect(screen.getByText("Can I have a hint?")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Explain differently" }));
    await user.click(screen.getByRole("button", { name: "in Bangla" }));
    expect(await screen.findByText("reply 2")).toBeInTheDocument();
    expect(screen.getByText("Can you explain it in Bangla?")).toBeInTheDocument();
    const sent = calls.filter((c) => c.url === "/sessions/sess1/actions").map((c) => JSON.parse(c.init!.body as string));
    expect(sent).toEqual([{ type: "hint" }, { type: "explain", text: "in Bangla" }]);
  });

  it("offers the solution only once the ladder allows it, then ends the session", async () => {
    const unlocked = { ...session, attempts_used: 2, can_request_solution: true };
    asStudent((url) => {
      if (url === "/sessions/sess1") return [200, unlocked];
      if (url === "/sessions/sess1/actions") {
        return [200, {
          session: { ...unlocked, status: "solution_shown", can_request_solution: false, attempts_left: 0 },
          turns: [turn(1, "solution", null, reply("solution", "$x = 5$"), "t1")],
        }];
      }
      return [404, {}];
    });
    renderAt("/s/sess1");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Show solution" }));
    expect(await screen.findByText(/Here's the full solution/)).toBeInTheDocument();
    expect(screen.queryByLabelText("Your answer")).toBeNull();
    expect(screen.getByRole("link", { name: "Ask another question" })).toBeInTheDocument();
  });

  it("shows the help card under an urgent safety reply", async () => {
    asStudent((url) =>
      url === "/sessions/sess1"
        ? [200, { ...session, turns: [turn(0, "start", null, reply("nudge", "I'm really sorry.", {
            flags: { safety_concern: true, off_topic: false, safety_level: "urgent" } }))] }]
        : [404, {}],
    );
    renderAt("/s/sess1");
    const card = await screen.findByRole("note");
    expect(within(card).getByRole("link", { name: "1098" })).toHaveAttribute("href", "tel:1098");
  });

  it("shows the server's reason when an action is refused", async () => {
    asStudent((url) => {
      if (url === "/sessions/sess1") return [200, session];
      return [409, { detail: "this question is finished (solved); start a new session" }];
    });
    renderAt("/s/sess1");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Hint" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("this question is finished");
  });
});

describe("student profile", () => {
  it("saves only the changed fields and creates a parent invite link", async () => {
    const profile = { id: "s1", display_name: "Rafi", grade: 8, board: "cambridge", language: "English", interests: "" };
    asStudent((url, init) => {
      if (url === "/students/me" && init?.method === "PATCH") return [200, { ...profile, grade: 9 }];
      if (url === "/students/me") return [200, profile];
      if (url === "/invites") return [201, { token: "tok123", invitee_role: "parent", expires_at: T0 }];
      return [404, {}];
    });
    renderAt("/profile");
    const user = userEvent.setup();
    await user.selectOptions(await screen.findByLabelText("Grade"), "9");
    await user.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByRole("button", { name: "Saved" })).toBeInTheDocument();
    expect(bodyOf("/students/me")).toEqual({ grade: 9 });

    await user.click(screen.getByRole("button", { name: "Create invite link" }));
    expect(await screen.findByLabelText("Invite link")).toHaveValue(
      `${window.location.origin}/app/invite/tok123`,
    );
  });
});

describe("question screen polish", () => {
  it("lands a signed-in student on the questions page, not the page they left", async () => {
    let signedIn = false;
    handler = (url) => {
      if (url === "/auth/refresh") return [401, { detail: "no cookie" }];
      if (url === "/auth/login") {
        signedIn = true;
        return [200, { access_token: token("student") }];
      }
      if (url === "/sessions" && signedIn) return [200, []];
      return [404, {}];
    };
    renderAt("/profile");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Email or username"), "rafi_9");
    await user.type(screen.getByLabelText("Password"), "longenough");
    await user.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("What do you want to work on?")).toBeInTheDocument();
  });

  it("has a sign out button in the top nav", async () => {
    asStudent((url) => (url === "/sessions" ? [200, []] : [200, {}]));
    renderAt("/");
    const nav = await screen.findByRole("navigation");
    await userEvent.setup().click(within(nav).getByRole("button", { name: "Sign out" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(calls.some((c) => c.url === "/auth/logout")).toBe(true);
  });

  it("asks the question on Enter and keeps Shift+Enter for a new line", async () => {
    asStudent((url, init) => {
      if (url === "/sessions" && init?.method === "POST") return [201, session];
      if (url === "/sessions") return [200, []];
      return [404, {}];
    });
    renderAt("/");
    const user = userEvent.setup();
    const box = await screen.findByLabelText("Your question");
    await user.type(box, "Solve 3x + 5 = 20{Shift>}{Enter}{/Shift}for x");
    expect(box).toHaveValue("Solve 3x + 5 = 20\nfor x");
    expect(calls.some((c) => c.url === "/sessions" && c.init?.method === "POST")).toBe(false);
    await user.type(box, "{Enter}");
    expect(await screen.findByText(/What could you do to both sides/)).toBeInTheDocument();
    expect(bodyOf("/sessions").question).toBe("Solve 3x + 5 = 20\nfor x");
  });

  it("does nothing on Enter when the box is empty", async () => {
    asStudent((url) => (url === "/sessions" ? [200, []] : [404, {}]));
    renderAt("/");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your question"), "{Enter}");
    expect(calls.some((c) => c.url === "/sessions" && c.init?.method === "POST")).toBe(false);
  });

  it("highlights the 'usually covered later' line of the first above-level reply only", async () => {
    const above = { safety_concern: false, off_topic: false, safety_level: "none", above_level: true };
    const hard: SessionDetail = {
      ...session,
      question: "Differentiate $x^3$",
      above_level: true,
      turns: [
        turn(0, "start", null, {
          step: "nudge",
          message:
            "This one is usually covered in grade 10, so don't worry if it feels tough. What happens to the power $3$ when you differentiate $x^{3.5}$?",
          flags: above,
        }),
        turn(1, "hint", null, { step: "hint", message: "Bring the power down. Then subtract one.", flags: above }, "t1"),
      ],
    };
    asStudent((url) => (url === "/sessions/sess1" ? [200, hard] : [404, {}]));
    const { container } = renderAt("/s/sess1");
    const note = await screen.findByRole("note");
    expect(note).toHaveTextContent("Challenge question");
    expect(note).toHaveTextContent("usually covered in grade 10, so don't worry if it feels tough.");
    expect(note).not.toHaveTextContent("What happens");
    expect(container.querySelectorAll(".level-note")).toHaveLength(1);
    // its own card, before the first reply (not inside it)
    expect(note.closest(".bubble")).toBeNull();
    expect(note.nextElementSibling).toHaveClass("bubble", "tutor");
    expect(note.nextElementSibling).toHaveTextContent(/^Let's|^What happens/);
    expect(screen.getByText(/Bring the power down/)).toBeInTheDocument();
  });
});

describe("splitFirstSentence", () => {
  it("ignores full stops inside maths", () => {
    expect(splitFirstSentence("Try $x = 2.5$ first. Then check.")).toEqual([
      "Try $x = 2.5$ first.",
      "Then check.",
    ]);
  });
  it("splits at the first line break", () => {
    expect(splitFirstSentence("Usually taught later\nLet's start")).toEqual([
      "Usually taught later",
      "Let's start",
    ]);
  });
  it("keeps a one-sentence reply whole", () => {
    expect(splitFirstSentence("Usually covered later!")).toEqual(["Usually covered later!", ""]);
  });
});

describe("learn mode", () => {
  const learnSession: SessionDetail = {
    ...session,
    id: "learn1",
    mode: "learn",
    question: "What are fractions used for?",
    attempts_left: 0,
    turns: [turn(0, "start", null, reply("learn", "Fractions describe parts of a whole."))],
  };

  it("asks in the mode the student picks, remembers it, and shows Learn chats", async () => {
    asStudent((url) => {
      if (url === "/sessions" && calls.at(-1)?.init?.method === "POST") return [201, learnSession];
      if (url === "/sessions") return [200, [{ ...learnSession, turns: undefined }]];
      return [404, {}];
    });
    renderAt("/");
    expect(await screen.findByText("Learn", { selector: ".pill" })).toHaveClass("learn");
    const user = userEvent.setup();
    // Solve is the default for a new student
    expect(screen.getByRole("button", { name: "Solve a problem" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    await user.click(screen.getByRole("button", { name: "Learn a topic" }));
    expect(screen.getByLabelText("Your question")).toHaveAttribute(
      "placeholder",
      "e.g. What are fractions used for?",
    );
    await user.type(screen.getByLabelText("Your question"), "What are fractions used for?");
    await user.click(screen.getByRole("button", { name: "Ask the tutor" }));

    expect(await screen.findByText("Fractions describe parts of a whole.")).toBeInTheDocument();
    expect(bodyOf("/sessions")).toEqual({
      question: "What are fractions used for?",
      subject: "maths",
      mode: "learn",
    });
    expect(localStorage.getItem("tutor.mode")).toBe("learn"); // picked again next time
    localStorage.clear();
    expect(screen.getByText("You asked")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Learn a topic" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    // no ladder in Learn: no hints, tries or solution
    expect(screen.queryByRole("button", { name: "Hint" })).toBeNull();
    expect(screen.queryByText(/tries? left/)).toBeNull();
  });

  it("sends follow-up messages in a Learn chat", async () => {
    asStudent((url) => {
      if (url === "/sessions/learn1") return [200, learnSession];
      if (url === "/sessions/learn1/actions")
        return [
          200,
          {
            session: learnSession,
            turns: [
              turn(1, "message", "Where are they used?", reply("learn", "In recipes and sport.")),
            ],
          },
        ];
      return [404, {}];
    });
    renderAt("/s/learn1");
    const user = userEvent.setup();
    await user.type(await screen.findByLabelText("Your message"), "Where are they used?");
    await user.click(screen.getByRole("button", { name: "Send" }));

    expect(await screen.findByText("In recipes and sport.")).toBeInTheDocument();
    expect(screen.getByText("Where are they used?").closest("li")).toHaveClass("bubble", "student");
    expect(bodyOf("/sessions/learn1/actions")).toEqual({
      type: "message",
      text: "Where are they used?",
    });
  });

  it("offers to solve a problem typed into a Learn chat, in Solve mode", async () => {
    const withProblem = {
      ...learnSession,
      turns: [
        ...learnSession.turns,
        turn(
          1,
          "message",
          "Solve 2x + 3 = 11",
          reply("learn", "Let's work through that one step by step.", {
            problem: "Solve 2x + 3 = 11",
            flags: {
              safety_concern: false,
              off_topic: false,
              homework_problem: true,
            },
          }),
        ),
      ],
    };
    const solve = {
      ...session,
      id: "solve2",
      question: "Solve 2x + 3 = 11",
      from_session_id: "learn1",
    };
    asStudent((url) => {
      if (url === "/sessions/learn1") return [200, withProblem];
      if (url === "/sessions") return [201, solve];
      return [404, {}];
    });
    renderAt("/s/learn1");
    await userEvent
      .setup()
      .click(await screen.findByRole("button", { name: "Solve it step by step" }));
    expect(await screen.findByRole("button", { name: "Hint" })).toBeInTheDocument();
    expect(bodyOf("/sessions")).toEqual({
      question: "Solve 2x + 3 = 11",
      mode: "solve",
      from_session_id: "learn1",
    });
    expect(screen.getByRole("link", { name: "← Back to the earlier chat" })).toHaveAttribute(
      "href",
      "/s/learn1",
    );
  });

  it("switches modes: Learn -> a practice problem, Solve -> a Learn chat on the topic", async () => {
    const practice = {
      ...session,
      id: "p1",
      question: "Solve 4x = 12",
      from_session_id: "learn1",
    };
    const topic = {
      ...learnSession,
      id: "l2",
      question: "Can you teach me about ratio?",
    };
    asStudent((url) => {
      if (url === "/sessions/learn1") return [200, learnSession];
      if (url === "/sessions/learn1/practice") return [201, practice];
      if (url === "/sessions/p1/learn") return [201, topic];
      return [404, {}];
    });
    renderAt("/s/learn1");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Solve a problem" }));
    expect(await screen.findByText("Solve 4x = 12")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Solve a problem" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    await user.click(screen.getByRole("button", { name: "Learn a topic" }));
    expect(await screen.findByText("Can you teach me about ratio?")).toBeInTheDocument();
    expect(calls.filter((c) => c.init?.method === "POST" && c.url.startsWith("/sessions")).map((c) => c.url)).toEqual([
      "/sessions/learn1/practice",
      "/sessions/p1/learn",
    ]);
  });

  it("points a topic sent to Solve to Learn, and carries it over", async () => {
    const topicInSolve = {
      ...session,
      id: "s9",
      question: "What are fractions?",
      learn_instead: true,
      attempts_left: 0,
      can_request_solution: false,
      turns: [
        turn(
          0,
          "start",
          null,
          reply("nudge", "Solve is for specific problems. Learn mode fits this better.", {
            flags: { safety_concern: false, off_topic: false, learn_instead: true },
          }),
        ),
      ],
    };
    const moved = { ...learnSession, id: "l9", question: "What are fractions?", from_session_id: "s9" };
    asStudent((url) => {
      if (url === "/sessions/s9") return [200, topicInSolve];
      if (url === "/sessions/s9/learn") return [201, moved];
      return [404, {}];
    });
    renderAt("/s/s9");
    const user = userEvent.setup();
    expect(await screen.findByText(/Learn mode fits this better/)).toBeInTheDocument();
    // the ladder is closed: no answer box, hints or tries
    expect(screen.queryByLabelText("Your answer")).toBeNull();
    expect(screen.queryByRole("button", { name: "Hint" })).toBeNull();
    expect(screen.queryByText(/tries? left/)).toBeNull();
    expect(screen.getByText(/Next time, pick/)).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Learn about this instead" }));
    expect(await screen.findByText("Fractions describe parts of a whole.")).toBeInTheDocument();
    expect(screen.getByText("You asked")).toBeInTheDocument();
    expect(calls.some((c) => c.url === "/sessions/s9/learn" && c.init?.method === "POST")).toBe(true);
  });

  it("reopens the other mode's chat on a switch, with no new tutor reply", async () => {
    const solveSide = { ...session, id: "s5", other_mode_session_id: "l5" };
    const learnSide = { ...learnSession, id: "l5", other_mode_session_id: "s5", from_session_id: "s5" };
    asStudent((url) => {
      if (url === "/sessions/s5") return [200, solveSide];
      if (url === "/sessions/l5") return [200, learnSide];
      return [404, {}];
    });
    renderAt("/s/s5");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Learn a topic" }));
    expect(await screen.findByText("Fractions describe parts of a whole.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Solve a problem" }));
    expect(await screen.findByRole("button", { name: "Hint" })).toBeInTheDocument();
    expect(calls.filter((c) => c.init?.method === "POST" && c.url.startsWith("/sessions"))).toEqual([]);
  });
});

describe("learn replies while they're written", () => {
  it("shows the pieces as they arrive, then the finished chat", async () => {
    const learnSession: SessionDetail = {
      ...session,
      id: "l7",
      mode: "learn",
      question: "What are angles?",
      attempts_left: 0,
      turns: [turn(0, "start", null, reply("learn", "Angles measure turns."))],
    };
    let release: () => void = () => {};
    const gate = new Promise<void>((r) => (release = r));
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        calls.push({ url, init });
        if (url === "/auth/refresh") return new Response(JSON.stringify({ access_token: token("student") }));
        if (url === "/sessions" && init?.method === "POST") {
          const enc = new TextEncoder();
          const body = new ReadableStream({
            async start(c) {
              c.enqueue(enc.encode('{"type": "delta", "text": "Angles measure"}\n'));
              await gate;
              c.enqueue(enc.encode('{"type": "delta", "text": " turns."}\n'));
              c.enqueue(enc.encode(JSON.stringify({ type: "done", status: 201, body: learnSession }) + "\n"));
              c.close();
            },
          });
          return new Response(body, { headers: { "Content-Type": "application/x-ndjson" } });
        }
        if (url === "/sessions") return new Response("[]");
        return new Response("{}", { status: 404 });
      }),
    );
    renderAt("/");
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "Learn a topic" }));
    await user.type(screen.getByLabelText("Your question"), "What are angles?");
    await user.click(screen.getByRole("button", { name: "Ask the tutor" }));

    expect(await screen.findByText("Angles measure")).toBeInTheDocument(); // before it's done
    const post = calls.find((c) => c.url === "/sessions" && c.init?.method === "POST")!;
    expect((post.init!.headers as Record<string, string>).Accept).toBe("application/x-ndjson");
    release();
    expect(await screen.findByText("You asked")).toBeInTheDocument();
    expect(screen.getByText("Angles measure turns.")).toBeInTheDocument();
    localStorage.clear();
  });
});
