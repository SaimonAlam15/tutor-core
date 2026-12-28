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
  has_consent: true,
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

describe("a student without a parent's agreement", () => {
  it("gets a link to send a parent instead of the question box", async () => {
    open("/", "student", (url) => {
      if (url === "/students/me") return [200, { ...child, has_consent: false }];
      if (url === "/sessions") return [200, []];
      return [404, {}];
    });
    expect(await screen.findByText("Ask a parent to approve your account")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Create invite link" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Ask the tutor" })).toBeNull();
  });
});

describe("a child's account page", () => {
  it("is where the parent's list sends a child who needs approval, and records it", async () => {
    let consent = false;
    const user = open("/", "parent", (url, method) => {
      if (url === `${URL_}/consent` && method === "PUT") consent = true;
      const now = { ...child, has_consent: consent };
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
