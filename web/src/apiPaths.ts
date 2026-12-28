// First path segments the API serves. The Vite dev server forwards these to uvicorn, and the
// service worker never answers them from its cache. A new API module must be added here, or the
// dev server answers its calls itself with a 404 ("Not Found"). apiPaths.test.ts checks this.
export const API_PATHS = [
  "/auth",
  "/admin",
  "/sessions",
  "/photos",
  "/students",
  "/parents",
  "/invites",
  "/consents",
  "/reports",
];
