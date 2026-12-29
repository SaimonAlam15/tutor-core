import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

const token = (role: string) => `x.${btoa(JSON.stringify({ role }))}.y`;
type Call = { url: string; body: unknown };
let calls: Call[];
let routes: (url: string) => [number, unknown];

beforeEach(() => {
  sessionStorage.clear();
  calls = [];
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function open(path: string, role: string | null, answer: typeof routes) {
  let signedIn = role;
  routes = answer;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      if (init?.body) calls.push({ url, body: JSON.parse(init.body as string) });
      let [status, body]: [number, unknown] = [404, {}];
      if (url === "/auth/refresh")
        [status, body] = signedIn ? [200, { access_token: token(signedIn) }] : [401, {}];
      else if (url === "/auth/logout") {
        signedIn = null;
        [status, body] = [204, null];
      } else [status, body] = routes(url);
      return new Response(body === null ? null : JSON.stringify(body), { status });
    }),
  );
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  return userEvent.setup();
}

describe("forgot password", () => {
  it("asks for a link from the sign-in page, without saying if the account exists", async () => {
    const user = open("/", null, (url) =>
      url === "/auth/forgot-password" ? [202, { status: "ok" }] : [404, {}],
    );
    await user.click(await screen.findByRole("link", { name: "Forgot password?" }));
    await user.type(screen.getByLabelText("Your email"), "nadia@example.com");
    await user.click(screen.getByRole("button", { name: "Email me a link" }));
    expect(await screen.findByText(/If that account has an email address/)).toBeInTheDocument();
    expect(calls).toEqual([{ url: "/auth/forgot-password", body: { login: "nadia@example.com" } }]);
  });
});

describe("choosing a new password", () => {
  const fill = async (user: ReturnType<typeof userEvent.setup>, first: string, second: string) => {
    await user.type(await screen.findByLabelText(/New password/), first);
    await user.type(screen.getByLabelText("The same password again"), second);
    await user.click(screen.getByRole("button", { name: "Save new password" }));
  };

  it("works while someone is signed in, then goes to sign in", async () => {
    const user = open("/reset-password#abc", "student", (url) =>
      url === "/auth/reset-password" ? [200, { status: "ok" }] : [404, {}],
    );
    await fill(user, "new-password-1", "new-password-1");
    expect(await screen.findByText(/Your password is changed/)).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Sign in" })).toBeInTheDocument();
    expect(calls).toEqual([
      { url: "/auth/reset-password", body: { token: "abc", password: "new-password-1" } },
    ]);
  });

  it("checks that both passwords match before sending", async () => {
    const user = open("/reset-password#abc", null, () => [500, {}]);
    await fill(user, "new-password-1", "new-password-2");
    expect(screen.getByRole("alert")).toHaveTextContent("don't match");
    expect(calls).toEqual([]);
  });

  it("offers a new link when this one is used up", async () => {
    const user = open("/reset-password#abc", null, () => [410, { detail: "gone" }]);
    await fill(user, "new-password-1", "new-password-1");
    expect(await screen.findByRole("link", { name: "Get a new link" })).toBeInTheDocument();
  });
});

describe("a parent sets a child's password", () => {
  const child = (extra: object) => ({
    id: "c1",
    display_name: "Rafi",
    permission: "given",
    deletion_due: null,
    username: "rafi_7",
    has_email: false,
    link_requests: 0,
    ...extra,
  });
  const serve = (extra: object) => (url: string): [number, unknown] =>
    url.endsWith("/adults") ? [200, { adults: [], requests: [], limit: 3 }] : [200, child(extra)];

  it("for a child with a username", async () => {
    const user = open("/child/c1/account", "parent", serve({}));
    await user.click(await screen.findByRole("button", { name: "Set a new password" }));
    await user.type(screen.getByLabelText(/Rafi's new password/), "new-password-1");
    await user.type(screen.getByLabelText("Your own password, to confirm"), "mine");
    await user.click(screen.getByRole("button", { name: "Save password" }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent("Password changed"));
    expect(calls).toEqual([
      {
        url: "/parents/me/children/c1/password",
        body: { password: "mine", new_password: "new-password-1" },
      },
    ]);
  });

  it("not for a child with an email", async () => {
    open("/child/c1/account", "parent", serve({ username: null, has_email: true }));
    expect(await screen.findByText(/to get a link by/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Set a new password" })).toBeNull();
  });
});
