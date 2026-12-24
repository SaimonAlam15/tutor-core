import { describe, expect, it } from "vitest";
import { API_PATHS } from "../apiPaths";

// every app source file, as text
const sources = import.meta.glob<string>(["../**/*.{ts,tsx}", "!../__tests__/**"], {
  query: "?raw",
  import: "default",
  eager: true,
});

describe("API paths", () => {
  it("lists every API path the app calls, so the dev proxy forwards it", () => {
    const called = new Set<string>();
    for (const text of Object.values(sources)) {
      for (const m of text.matchAll(/\b(?:api(?:<[^>]*>)?|fetch|register)\(\s*["'`](\/[a-z-]+)/g)) {
        called.add(m[1]);
      }
    }
    expect(called).toContain("/photos"); // the one that was missing (photo questions, PR 27)
    expect([...called].filter((p) => !API_PATHS.includes(p))).toEqual([]);
  });
});
