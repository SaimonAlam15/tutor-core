import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { PRIVACY_NOTICE_VERSION } from "../privacy";

const token = (role: string) => `x.${btoa(JSON.stringify({ role }))}.y`;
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
  deletion_due: null as string | null,
  link_requests: 0,
};
const URL_ = "/parents/me/children/c1";

type Handler = (url: string, method: string, body: unknown) => [number, unknown];
let handler: Handler;

beforeEach(() => {
  sessionStorage.clear();
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const body = init?.body ? JSON.parse(init.body as string) : undefined;
      const [status, answer] = handler(url, init?.method ?? "GET", body);
      return new Response(answer === null ? null : JSON.stringify(answer), { status });
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function open(path: string, role: string | null, routes: Handler) {
  let signedIn = role;
  handler = (url, method, body) => {
    if (url === "/auth/refresh")
      return signedIn ? [200, { access_token: token(signedIn) }] : [401, {}];
    if (url === "/auth/logout") {
      signedIn = null;
      return [204, null];
    }
    return routes(url, method, body);
  };
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  return userEvent.setup();
}

describe("privacy notice", () => {
  it("can be read signed out, with the contact from the server", async () => {
    open("/privacy", null, (url) =>
      url === "/auth/signup-options"
        ? [200, { code_required: false, privacy_contact: "Tutor team, hi@example.com" }]
        : [404, {}],
    );
    expect(await screen.findByRole("heading", { name: "Privacy notice" })).toBeInTheDocument();
    expect(await screen.findByText(/any question or complaint, contact Tutor team, hi@example.com/)).toBeInTheDocument();
    expect(screen.getByText(`Version ${PRIVACY_NOTICE_VERSION}`)).toBeInTheDocument();
  });
});

describe("student sign-up", () => {
  it("says a parent has to agree, and why, before the form", async () => {
    open("/signup", null, () => [404, {}]);
    const why = await screen.findByText(/a guardian or parent is okay with that/);
    const name = screen.getByLabelText("Your name");
    expect(why.compareDocumentPosition(name)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
  });
});

describe("a student who may not use the tutor yet", () => {
  const home = (permission: string, extra: object = {}) =>
    open("/", "student", (url, method, body) => {
      if (url === "/students/me") return [200, { ...child, permission, ...extra }];
      if (url === "/students/me/birth-date" || url === "/students/me/consent") {
        sent = { method, body };
        return [200, { ...child, permission: url.endsWith("consent") ? "given" : "needs_parent" }];
      }
      if (url === "/students/me/consent-link")
        return [201, { token: "tok", expires_at: "2027-01-04T09:00:00Z" }];
      if (url === "/sessions") return [200, []];
      return [404, {}];
    });
  let sent: unknown;

  it("gets a link for a parent that says they won't see any work", async () => {
    const user = home("needs_parent");
    expect(await screen.findByText(/doesn't let them see your questions/)).toBeInTheDocument();
    expect(screen.getByText(/a guardian or parent is okay with that/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ask the tutor" })).toBeNull();
    await user.click(screen.getByRole("button", { name: "Create permission link" }));
    expect(await screen.findByLabelText("Permission link")).toHaveValue(
      `${window.location.origin}/app/permission/tok`,
    );
  });

  it("is told when a parent said no", async () => {
    home("needs_parent", { parent_refused: true });
    expect(await screen.findByText(/said no to the tutor/)).toBeInTheDocument();
  });

  it("is asked for a missing date of birth first", async () => {
    const user = home("needs_birth_date", { date_of_birth: null });
    await user.type(await screen.findByLabelText("Date of birth"), "2012-05-01");
    await user.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Ask a parent for permission")).toBeInTheDocument();
    expect(sent).toEqual({ method: "PUT", body: { date_of_birth: "2012-05-01" } });
  });

  it("can tick that a parent agreed, where the server allows it", async () => {
    const user = home("needs_tick");
    await user.click(await screen.findByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Continue" }));
    expect(await screen.findByRole("button", { name: "Ask the tutor" })).toBeInTheDocument();
  });
});

describe("a parent without an account", () => {
  const LINK = "/consents/links/tok";
  const preview = { student_name: "Rafi", age: 15, expires_at: "2027-01-04T09:00:00Z" };
  let sent: unknown;
  const openLink = () =>
    open("/permission/tok", null, (url, method, body) => {
      if (url !== LINK) return [404, {}];
      if (method === "GET") return [200, preview];
      sent = body;
      const agree = (body as { agree: boolean }).agree;
      return [200, { student_name: "Rafi", manage_token: agree ? "mine" : null }];
    });

  it("agrees, corrects the age and gets a private link", async () => {
    const user = openLink();
    expect(await screen.findByText(/Agreeing doesn't show you Rafi's questions/)).toBeInTheDocument();
    expect(screen.getByText("15 years old")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "That's wrong" }));
    await user.type(screen.getByLabelText("Rafi's date of birth"), "2014-05-01");
    await user.type(screen.getByLabelText("Your name"), "Nadia");
    await user.type(screen.getByLabelText("Your phone number or email"), "nadia@example.com");
    const agree = screen.getByRole("button", { name: "I agree" });
    expect(agree).toBeDisabled();
    await user.click(screen.getByRole("checkbox"));
    await user.click(agree);
    expect(await screen.findByLabelText("Your private link")).toHaveValue(
      `${window.location.origin}/app/permission/manage/mine`,
    );
    expect(sent).toEqual({
      agree: true,
      name: "Nadia",
      contact: "nadia@example.com",
      date_of_birth: "2014-05-01",
    });
  });

  it("can disagree without giving any details", async () => {
    const user = openLink();
    await user.click(await screen.findByRole("button", { name: "I don't agree" }));
    await user.click(screen.getByRole("button", { name: "Yes, I don't agree" }));
    expect(await screen.findByText(/Rafi can't use the tutor/)).toBeInTheDocument();
    expect(sent).toEqual({ agree: false });
  });

  it("sees that a used link no longer works", async () => {
    open("/permission/tok", null, () => [410, { detail: "gone" }]);
    expect(await screen.findByRole("alert")).toHaveTextContent("already used");
  });

  it("can take the permission back, and delete the account and undo that", async () => {
    let now = {
      student_name: "Rafi",
      given_at: "2026-12-28T09:00:00Z",
      active: true,
      deletion_due: null as string | null,
    };
    const user = open("/permission/manage/mine", null, (url, method) => {
      if (url === "/consents/given/mine" && method === "DELETE") now = { ...now, active: false };
      else if (url.endsWith("/deletion"))
        now = { ...now, deletion_due: method === "POST" ? "2027-01-04T09:00:00Z" : null };
      else if (url !== "/consents/given/mine") return [404, {}];
      return [200, now];
    });
    await user.click(await screen.findByRole("button", { name: "Take back my permission" }));
    await user.click(screen.getByRole("button", { name: "Yes, take it back" }));
    expect(await screen.findByText(/You took back your permission/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Delete Rafi's account" }));
    await user.click(screen.getByRole("button", { name: "Yes, delete the account" }));
    await user.click(await screen.findByRole("button", { name: "Keep the account" }));
    expect(await screen.findByRole("button", { name: "Delete Rafi's account" })).toBeInTheDocument();
  });
});

describe("a child's account page", () => {
  it("is where the parent's list sends a child who needs approval, and records it", async () => {
    let consent = false;
    const user = open("/", "parent", (url, method) => {
      if (url === `${URL_}/consent` && method === "PUT") consent = true;
      const now = { ...child, permission: consent ? "given" : "needs_parent" };
      if (url === "/parents/me/children") return [200, [now]];
      if (url === URL_ || url === `${URL_}/consent`) return [200, now];
      return [404, {}];
    });
    await user.click(await screen.findByText("Needs your approval"));
    const allow = await screen.findByRole("button", { name: "Let Rafi use the tutor" });
    expect(allow).toBeDisabled();
    await user.click(screen.getByRole("checkbox"));
    await user.click(allow);
    expect(await screen.findByRole("button", { name: "Withdraw agreement" })).toBeInTheDocument();
  });

  it("deletes the account after a password, and can undo it", async () => {
    const user = open("/child/c1/account", "parent", (url, method, body) => {
      if (url === URL_) return [200, child];
      if (url === `${URL_}/adults`) return [200, { adults: [], requests: [], limit: 3 }];
      if (url === `${URL_}/deletion` && method === "POST") {
        if ((body as { password: string }).password !== "right-one")
          return [403, { detail: "that password isn't right" }];
        return [200, { ...child, deletion_due: "2027-01-04T09:00:00Z" }];
      }
      if (url === `${URL_}/deletion` && method === "DELETE") return [200, child];
      return [404, {}];
    });
    await user.click(await screen.findByRole("button", { name: "Delete Rafi's account" }));
    const password = screen.getByLabelText(/^Your password/);
    await user.type(password, "wrong");
    await user.click(screen.getByRole("button", { name: "Delete account" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("isn't right");

    await user.clear(password);
    await user.type(password, "right-one");
    await user.click(screen.getByRole("button", { name: "Delete account" }));
    expect(await screen.findByText("This account is being deleted.")).toBeInTheDocument();

    await user.click(screen.getByRole("button", { name: "Keep the account" }));
    expect(await screen.findByRole("button", { name: "Delete Rafi's account" })).toBeInTheDocument();
  });
});

describe("deleting your own account", () => {
  it("signs the student out", async () => {
    const user = open("/profile", "student", (url) => {
      if (url === "/students/me") return [200, child];
      if (url === "/students/me/deletion") return [200, { deletion_due: "2027-01-04T09:00:00Z" }];
      return [404, {}];
    });
    await user.click(await screen.findByRole("button", { name: "Delete my account" }));
    await user.type(screen.getByLabelText(/^Your password/), "right-one");
    await user.click(screen.getByRole("button", { name: "Delete account" }));
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });
});
