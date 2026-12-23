import { cleanup, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

// jsdom has no canvas or createImageBitmap: the shrinking step is faked, the rest is real
vi.mock("../photo", async (importOriginal) => ({
  ...(await importOriginal<typeof import("../photo")>()),
  shrinkPhoto: vi.fn(async (file: File) => {
    if (file.name.endsWith(".heic")) throw new Error("can't decode");
    return "data:image/jpeg;base64,AAAA";
  }),
}));

const token = (role: string) => `x.${btoa(JSON.stringify({ role }))}.y`;
const T0 = "2026-12-21T09:00:00Z";
const READ = "Simplify $\\frac{3}{4} + \\sqrt{25}$";

type Handler = (url: string, init?: RequestInit) => [number, unknown];
let routes: Handler;
const calls: { url: string; init?: RequestInit }[] = [];

beforeEach(() => {
  calls.length = 0;
  vi.stubGlobal("URL", Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => {} }));
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      calls.push({ url, init });
      const [status, body] =
        url === "/auth/refresh" ? [200, { access_token: token("student") }] : routes(url, init);
      return new Response(JSON.stringify(body), { status });
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const bodyOf = (url: string) =>
  JSON.parse(calls.filter((c) => c.url === url && c.init?.body).at(-1)!.init!.body as string);
const photo = (name = "q.jpg") => new File(["x"], name, { type: "image/jpeg" });
const reading = (over: object = {}) => ({
  status: "ok",
  text: READ,
  has_diagram: false,
  message: "Here's what I read.",
  photo_read_id: 41,
  ...over,
});
const session = {
  id: "sess1",
  subject: "maths",
  grade: 8,
  question: READ,
  status: "open",
  attempts_used: 0,
  attempts_left: 3,
  hints_given: 0,
  from_photo: true,
  can_request_solution: false,
  created_at: T0,
  turns: [],
};

function renderHome() {
  return render(
    <MemoryRouter initialEntries={["/"]}>
      <App />
    </MemoryRouter>,
  );
}

describe("asking with a photo", () => {
  it("reads the photo into the box, keeps the typed note, and starts a photo session", async () => {
    routes = (url) => {
      if (url === "/sessions" && calls.at(-1)?.init?.method === "POST") return [201, session];
      if (url === "/sessions") return [200, []];
      if (url === "/photos/read") return [200, reading()];
      return [404, {}];
    };
    const user = userEvent.setup();
    renderHome();
    const box = await screen.findByLabelText("Your question");
    await user.type(box, "only part b");
    await user.upload(screen.getByLabelText(/Add a photo/), photo());

    expect(await screen.findByText(/Here's what I read from your photo/)).toBeInTheDocument();
    expect(bodyOf("/photos/read")).toEqual({ image: "data:image/jpeg;base64,AAAA", note: "only part b" });
    expect(box).toHaveValue(`${READ}\n\nonly part b`);
    expect(document.querySelector(".math-preview .katex")).not.toBeNull(); // maths preview

    await user.click(screen.getByRole("button", { name: "Ask the tutor" }));
    expect(await screen.findByText("Your question (from your photo)")).toBeInTheDocument();
    expect(bodyOf("/sessions")).toEqual({
      question: `${READ}\n\nonly part b`,
      subject: "maths",
      mode: "solve",
      photo_read_id: 41,
    });
  });

  it("turns a photo of a chapter page into a request to learn the topic", async () => {
    const ask = "Can you teach me about Fractions: equivalent fractions?";
    routes = (url) => {
      if (url === "/sessions") return [200, []];
      if (url === "/photos/read") return [200, reading({ text: ask, kind: "topic" })];
      return [404, {}];
    };
    const user = userEvent.setup();
    renderHome();
    const box = await screen.findByLabelText("Your question");
    await user.upload(screen.getByLabelText(/Add a photo/), photo());

    expect(await screen.findByText(/This page explains a topic/)).toBeInTheDocument();
    expect(screen.queryByText(/Here's what I read from your photo/)).toBeNull();
    expect(box).toHaveValue(ask);
    // in Solve, the notice offers Learn, which fits a topic better
    await user.click(screen.getByRole("button", { name: "Switch to Learn a topic" }));
    expect(screen.getByRole("button", { name: "Learn a topic" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.queryByRole("button", { name: "Switch to Learn a topic" })).toBeNull();
    expect(screen.getByText(/The tutor will teach it/)).toBeInTheDocument();
  });

  it("shows what to do when the photo has no question, and asks without a photo id", async () => {
    routes = (url) => {
      if (url === "/sessions" && calls.at(-1)?.init?.method === "POST") return [201, { ...session, from_photo: false }];
      if (url === "/sessions") return [200, []];
      if (url === "/photos/read")
        return [200, reading({ status: "no_question", text: "", photo_read_id: null, message: "I couldn't find a maths question in that photo." })];
      return [404, {}];
    };
    const user = userEvent.setup();
    renderHome();
    await screen.findByLabelText("Your question");
    await user.upload(screen.getByLabelText(/Add a photo/), photo());
    expect(await screen.findByRole("alert")).toHaveTextContent("couldn't find a maths question");
    expect(screen.queryByText(/Here's what I read/)).toBeNull();

    await user.type(screen.getByLabelText("Your question"), "Solve 3x = 9");
    await user.click(screen.getByRole("button", { name: "Ask the tutor" }));
    await screen.findByRole("button", { name: "Hint" });
    expect(bodyOf("/sessions")).toEqual({
      question: "Solve 3x = 9",
      subject: "maths",
      mode: "solve",
    });
  });

  it("removing the photo clears the text it put in the box", async () => {
    routes = (url) => {
      if (url === "/sessions") return [200, []];
      if (url === "/photos/read") return [200, reading({ has_diagram: true })];
      return [404, {}];
    };
    const user = userEvent.setup();
    renderHome();
    await screen.findByLabelText("Your question");
    await user.upload(screen.getByLabelText(/Add a photo/), photo());
    expect(await screen.findByText(/described the diagram in words/)).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Remove photo" }));
    expect(screen.getByLabelText("Your question")).toHaveValue("");
    expect(screen.queryByText(/Here's what I read/)).toBeNull();
  });

  it("explains a photo the browser can't open, without calling the server", async () => {
    routes = (url) => (url === "/sessions" ? [200, []] : [404, {}]);
    const user = userEvent.setup();
    renderHome();
    await screen.findByLabelText("Your question");
    await user.upload(screen.getByLabelText(/Add a photo/), photo("IMG_1.heic"));
    expect(await screen.findByRole("alert")).toHaveTextContent("couldn't be opened");
    expect(calls.some((c) => c.url === "/photos/read")).toBe(false);
  });

  it("shows the server's message when the daily photo limit is reached", async () => {
    routes = (url) => {
      if (url === "/sessions") return [200, []];
      if (url === "/photos/read") return [429, { detail: "You've sent 30 photos today" }];
      return [404, {}];
    };
    const user = userEvent.setup();
    renderHome();
    await screen.findByLabelText("Your question");
    await user.upload(screen.getByLabelText(/Add a photo/), photo());
    expect(await screen.findByRole("alert")).toHaveTextContent("30 photos today");
  });

  it("marks photo questions in the list", async () => {
    routes = (url) => (url === "/sessions" ? [200, [session]] : [404, {}]);
    renderHome();
    expect(await screen.findByText("📷 Photo")).toBeInTheDocument();
  });
});
