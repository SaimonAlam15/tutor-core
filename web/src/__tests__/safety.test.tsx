import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import type { FlagDetail, FlagPage } from "../types";

// An access token whose payload says role=admin (the signature is never checked client-side).
const token = (role: string) => `x.${btoa(JSON.stringify({ role }))}.y`;

const summary = {
  id: 7,
  created_at: "2026-12-15T09:00:00Z",
  student: { id: "s1", display_name: "Rafi", grade: 8, login: "rafi" },
  session_id: "sess1",
  question: "What is 3/4 of 64?",
  student_input: "my brother hits me",
  tutor_message: "I'm sorry to hear that.",
  reviewed_at: null,
  outcome: null,
};
const page: FlagPage = { total: 1, items: [summary] };
const detail: FlagDetail = {
  ...summary,
  review_note: null,
  reviewed_by: null,
  parents: [{ display_name: "Mum", email: "mum@example.com" }],
  permission_from: null,
  flagged_position: 1,
  turns: [
    { position: 0, action: "start", student_input: null, step: "nudge", created_at: summary.created_at,
      reply: { step: "nudge", message: "What does 'of' mean here?", flags: { safety_concern: false, off_topic: false } } },
    { position: 1, action: "explain", student_input: "my brother hits me", step: "explain_my_way", created_at: summary.created_at,
      reply: { step: "explain_my_way", message: "I'm sorry to hear that.", flags: { safety_concern: true, off_topic: false } } },
  ],
};

type Handler = (url: string, init?: RequestInit) => [number, unknown];
let handler: Handler;
const calls: { url: string; init?: RequestInit }[] = [];

beforeEach(() => {
  calls.length = 0;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    calls.push({ url, init });
    const [status, body] = handler(url, init);
    return new Response(JSON.stringify(body), { status });
  }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function renderAt(path: string) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
}

describe("admin safety screen", () => {
  it("shows the sign-in form when there is no refresh cookie", async () => {
    handler = () => [401, { detail: "please sign in again" }];
    renderAt("/admin/safety");
    expect(await screen.findByRole("heading", { name: "Sign in" })).toBeInTheDocument();
  });

  it("tells non-admins the screen isn't for them", async () => {
    handler = (url) => (url === "/auth/refresh" ? [200, { access_token: token("parent") }] : [403, {}]);
    renderAt("/admin/safety");
    expect(await screen.findByText(/for admins only/)).toBeInTheDocument();
  });

  it("lists the queue with the unreviewed count and a bearer token", async () => {
    handler = (url) => (url === "/auth/refresh" ? [200, { access_token: token("admin") }] : [200, page]);
    renderAt("/admin/safety");
    expect(await screen.findByText("“my brother hits me”")).toBeInTheDocument();
    expect(screen.getByText("1")).toHaveClass("badge");
    const list = calls.find((c) => c.url.startsWith("/admin/safety-flags"))!;
    expect(list.url).toBe("/admin/safety-flags?reviewed=false&limit=50&offset=0");
    expect((list.init!.headers as Record<string, string>).Authorization).toBe(`Bearer ${token("admin")}`);
  });

  it("opens the queue after an admin signs in, not a blank page", async () => {
    let signedIn = false;
    handler = (url) => {
      if (url === "/auth/login") {
        signedIn = true;
        return [200, { access_token: token("admin") }];
      }
      if (url.startsWith("/admin/safety-flags") && signedIn) return [200, page];
      return [401, {}];
    };
    renderAt("/");
    await userEvent.type(await screen.findByLabelText("Email or username"), "admin@example.com");
    await userEvent.type(screen.getByLabelText("Password"), "longenough");
    await userEvent.click(screen.getByRole("button", { name: "Sign in" }));
    expect(await screen.findByText("“my brother hits me”")).toBeInTheDocument();
  });

  it("warns when a flag will be erased with its account", async () => {
    const erased_on = "2027-01-04T09:00:00Z";
    handler = (url) => {
      if (url === "/auth/refresh") return [200, { access_token: token("admin") }];
      if (url === "/admin/safety-flags/7") return [200, { ...detail, erased_on }];
      return [200, { total: 1, items: [{ ...summary, erased_on }] }];
    };
    renderAt("/admin/safety");
    await userEvent.click(await screen.findByText(/Erased after January 4, 2027/));
    expect(await screen.findByText("This account is being deleted.")).toBeInTheDocument();
  });

  it("refreshes the access token once on a 401 and retries", async () => {
    let refreshes = 0;
    let lists = 0;
    handler = (url) => {
      if (url === "/auth/refresh") return [200, { access_token: token("admin") + ++refreshes }];
      return ++lists === 1 ? [401, { detail: "expired" }] : [200, page];
    };
    renderAt("/admin/safety");
    expect(await screen.findByText("“my brother hits me”")).toBeInTheDocument();
    expect(refreshes).toBe(2); // once on load, once after the 401
  });

  it("shows the whole session with the flagged turn and saves a confirmed review", async () => {
    handler = (url, init) => {
      if (url === "/auth/refresh") return [200, { access_token: token("admin") }];
      if (url.endsWith("/review")) {
        const body = JSON.parse(init!.body as string);
        return [200, { ...detail, reviewed_at: "2026-12-15T10:00:00Z", outcome: body.outcome, review_note: body.note, reviewed_by: "admin@example.com" }];
      }
      return [200, detail];
    };
    renderAt("/admin/safety/7");
    expect(await screen.findByText("What does 'of' mean here?")).toBeInTheDocument();
    expect(screen.getByText("Flagged turn").closest("li")).toHaveClass("flagged");
    expect(screen.getByRole("link", { name: "mum@example.com" })).toHaveAttribute("href", "mailto:mum@example.com");

    const user = userEvent.setup();
    await user.click(screen.getByLabelText(/Contact parent/));
    await user.type(screen.getByLabelText(/Note/), "Called mum");
    await user.click(screen.getByRole("button", { name: "Save review" }));
    expect(calls.some((c) => c.url.endsWith("/review"))).toBe(false); // asks to confirm first
    await user.click(screen.getByRole("button", { name: "Confirm: Contact parent" }));

    await waitFor(() => expect(screen.getByText("Called mum")).toBeInTheDocument());
    const post = calls.find((c) => c.url.endsWith("/review"))!;
    expect(JSON.parse(post.init!.body as string)).toEqual({ outcome: "contact_parent", note: "Called mum" });
    expect(screen.queryByRole("button", { name: /Save review/ })).not.toBeInTheDocument();
  });

  it("explains a 409 when someone else reviewed it first", async () => {
    handler = (url) => {
      if (url === "/auth/refresh") return [200, { access_token: token("admin") }];
      if (url.endsWith("/review")) return [409, { detail: "this flag was already reviewed" }];
      return [200, detail];
    };
    renderAt("/admin/safety/7");
    const user = userEvent.setup();
    await user.click(await screen.findByLabelText(/False alarm/));
    await user.click(screen.getByRole("button", { name: "Save review" }));
    await user.click(screen.getByRole("button", { name: "Confirm: False alarm" }));
    expect(await screen.findByText(/Someone else reviewed this flag already/)).toBeInTheDocument();
  });
});
