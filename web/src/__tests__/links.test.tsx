import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

const token = (role: string) => `x.${btoa(JSON.stringify({ role }))}.y`;
const T0 = "2026-12-28T09:00:00Z";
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
  link_requests: 1,
};
const nadia = { parent_id: "p1", display_name: "Nadia", linked_at: T0 };
const karim = { parent_id: "p2", display_name: "Karim", linked_at: T0 };
const request = { id: 7, display_name: "Karim", email: "karim@example.com", asked_at: T0 };

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  sessionStorage.clear();
});

function open(path: string, role: string, routes: (url: string, method: string) => unknown) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const body =
        url === "/auth/refresh" ? { access_token: token(role) } : routes(url, init?.method ?? "GET");
      return new Response(JSON.stringify(body ?? {}), { status: body ? 200 : 404 });
    }),
  );
  render(
    <MemoryRouter initialEntries={[path]}>
      <App />
    </MemoryRouter>,
  );
  return userEvent.setup();
}

describe("a second adult", () => {
  it("is told to wait after accepting the invite", async () => {
    const user = open("/invite/tok1", "parent", (url) => {
      if (url === "/invites/tok1")
        return { inviter_name: "Rafi", inviter_role: "student", invitee_role: "parent", needs_consent: true, expires_at: T0 };
      if (url === "/invites/tok1/accept") return { linked_with: "Rafi", status: "waiting" };
    });
    await user.click(await screen.findByRole("checkbox"));
    await user.click(screen.getByRole("button", { name: "Accept" }));
    expect(await screen.findByText(/that parent needs to\s+approve you first/)).toBeInTheDocument();
  });

  it("shows up on the first parent's list and is approved on the child's page", async () => {
    let approved = false;
    const user = open("/", "parent", (url, method) => {
      if (url === "/parents/me/children") return [child];
      if (url === "/parents/me/link-requests") return [{ child_name: "Mim", asked_at: T0 }];
      if (url === "/parents/me/children/c1") return child;
      if (url.endsWith("/requests/7/approve") && method === "POST") approved = true;
      if (url.endsWith("/adults") || url.endsWith("/approve"))
        return {
          adults: [{ ...nadia, is_you: true }, ...(approved ? [{ ...karim, is_you: false }] : [])],
          requests: approved ? [] : [request],
          limit: 3,
        };
    });
    expect(await screen.findByText(/Waiting for Mim's other parent/)).toBeInTheDocument();
    await user.click(await screen.findByText("Someone asked to be linked"));
    expect(await screen.findByText("Nadia (you)")).toBeInTheDocument();
    expect(screen.getByText(/karim@example.com/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Approve" }));
    expect(await screen.findByText("Karim")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Approve" })).toBeNull();
  });
});

describe("admin families page", () => {
  it("finds a child and removes a linked adult after a confirmation", async () => {
    const removed: string[] = [];
    const family = {
      student_id: "c1",
      display_name: "Rafi",
      grade: 8,
      login: "rafi_8",
      date_of_birth: "2013-01-01",
      permission: "given",
      permission_from: { name: "Huma", contact: "01711000000" },
      deletion_due: null,
      adults: [
        { ...nadia, email: "nadia@example.com" },
        { ...karim, email: "karim@example.com" },
      ],
      requests: [],
    };
    const user = open("/admin/families", "admin", (url, method) => {
      if (url === "/admin/families/permissions")
        return { students: 9, allowed: 4, no_link: 2, no_answer: 3, refused: 0, ended: 0 };
      if (url === "/admin/families?q=rafi") return [family];
      if (method === "DELETE") {
        removed.push(url);
        return { ...family, adults: [family.adults[0]] };
      }
    });
    expect(await screen.findByText("4 of 9")).toBeInTheDocument();
    await user.type(await screen.findByLabelText(/^Child's name/), "rafi");
    await user.click(screen.getByRole("button", { name: "Search" }));
    await user.click(await screen.findByRole("button", { name: "Remove Karim" }));
    expect(screen.getByText(/Huma · 01711000000/)).toBeInTheDocument();
    expect(removed).toEqual([]);
    await user.click(screen.getByRole("button", { name: "Yes, remove" }));
    expect(await screen.findByRole("button", { name: "Remove Nadia" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Remove Karim" })).toBeNull();
    expect(removed).toEqual(["/admin/families/c1/adults/p2"]);
  });
});
