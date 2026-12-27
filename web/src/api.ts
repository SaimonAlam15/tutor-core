// API client. The access token lives only in memory; the refresh token is an httpOnly cookie
// the browser sends to /auth/* (see app/accounts/http.py). A page reload restores the session
// through /auth/refresh.

export class ApiError extends Error {
  constructor(
    public status: number,
    public detail: string,
  ) {
    super(detail);
  }
}

let accessToken: string | null = null;
let refreshing: Promise<boolean> | null = null;
const listeners = new Set<() => void>();

export function getAccessToken(): string | null {
  return accessToken;
}

function setAccessToken(token: string | null): void {
  accessToken = token;
  listeners.forEach((fn) => fn());
}

export function onAuthChange(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

/** The role claim of the current access token, for showing the right screen. The API still
 * checks the role on every request. */
export function currentRole(): string | null {
  if (!accessToken) return null;
  try {
    const payload = accessToken.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
    return JSON.parse(atob(payload)).role ?? null;
  } catch {
    return null;
  }
}

async function detailOf(res: Response): Promise<string> {
  try {
    const body = await res.json();
    if (typeof body.detail === "string") return body.detail;
    // FastAPI validation errors: [{loc, msg, ...}, ...]
    if (Array.isArray(body.detail)) {
      return body.detail
        .map((e: { msg?: string }) => (e.msg ?? "").replace(/^Value error, /, ""))
        .join(". ");
    }
    return JSON.stringify(body.detail ?? body);
  } catch {
    return res.statusText;
  }
}

export async function login(loginName: string, password: string): Promise<void> {
  const res = await fetch("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify({ login: loginName, password }),
  });
  if (!res.ok) throw new ApiError(res.status, await detailOf(res));
  setAccessToken((await res.json()).access_token);
}

/** POST a registration body to an endpoint that signs the new account in (returns the same
 * token response as /auth/login and sets the refresh cookie). */
export async function register(path: string, body: unknown): Promise<void> {
  const res = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    credentials: "same-origin",
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new ApiError(res.status, await detailOf(res));
  setAccessToken((await res.json()).access_token);
}

/** Swap the refresh cookie for a new access token. Concurrent callers share one request,
 * because the server rotates the refresh token and a second use would fail. */
export function refresh(): Promise<boolean> {
  refreshing ??= (async () => {
    try {
      const res = await fetch("/auth/refresh", { method: "POST", credentials: "same-origin" });
      setAccessToken(res.ok ? (await res.json()).access_token : null);
      return res.ok;
    } catch {
      return false;
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

export async function logout(): Promise<void> {
  try {
    await fetch("/auth/logout", { method: "POST", credentials: "same-origin" });
  } finally {
    setAccessToken(null);
  }
}

/** fetch() a JSON endpoint with the access token, refreshing it once on a 401. */
export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const send = () =>
    fetch(path, {
      ...init,
      credentials: "same-origin",
      headers: {
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        ...init.headers,
      },
    });
  let res = await send();
  if (res.status === 401 && (await refresh())) res = await send();
  if (res.status === 401) setAccessToken(null);
  if (!res.ok) throw new ApiError(res.status, await detailOf(res));
  return (await res.json()) as T;
}

const STREAM_TYPE = "application/x-ndjson";

/** Like api(), for endpoints that can stream a Learn reply while it's written (see
 * STREAMING in app/sessions/router.py): onText gets each new piece of the tutor's message,
 * and the promise ends with the usual response body. A reply that isn't streamed arrives
 * whole at the end, so callers can always use this. */
export async function apiStream<T>(
  path: string,
  init: RequestInit,
  onText: (text: string) => void,
): Promise<T> {
  const send = () =>
    fetch(path, {
      ...init,
      credentials: "same-origin",
      headers: {
        Accept: STREAM_TYPE,
        ...(init.body ? { "Content-Type": "application/json" } : {}),
        ...(accessToken ? { Authorization: `Bearer ${accessToken}` } : {}),
        ...init.headers,
      },
    });
  let res = await send();
  if (res.status === 401 && (await refresh())) res = await send();
  if (res.status === 401) setAccessToken(null);
  if (!res.ok) throw new ApiError(res.status, await detailOf(res));
  if (!(res.headers.get("content-type") ?? "").startsWith(STREAM_TYPE)) {
    return (await res.json()) as T; // an answer in one piece
  }

  let result: { body: T } | null = null;
  const handle = (line: string) => {
    if (!line.trim()) return;
    const msg = JSON.parse(line);
    if (msg.type === "delta") onText(msg.text);
    else if (msg.type === "done") result = { body: msg.body as T };
    else throw new ApiError(msg.status ?? 500, msg.detail ?? "Something went wrong.");
  };
  const reader = res.body?.getReader();
  if (!reader) {
    (await res.text()).split("\n").forEach(handle);
  } else {
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      buffer += decoder.decode(value, { stream: !done });
      const lines = buffer.split("\n");
      buffer = lines.pop() ?? "";
      lines.forEach(handle);
      if (done) break;
    }
    handle(buffer);
  }
  if (result === null) throw new ApiError(502, "The reply was cut off. Please try again.");
  return (result as { body: T }).body;
}
