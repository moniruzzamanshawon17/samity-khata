import type { Page } from "./types";

const BASE = (import.meta.env.VITE_API_BASE as string | undefined) || "/api/v1";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/*
 * Session handling
 *
 * The short-lived access token (15 min) lives only in this module's memory,
 * never in localStorage, so an XSS bug can't read it out of storage. The
 * long-lived refresh token is an httpOnly cookie that JavaScript can't see at
 * all; POST /auth/refresh swaps it for a new access token (and rotates it).
 *
 * - On page load, AuthProvider calls refreshSession() to restore the login.
 * - Shortly before the access token expires, it is refreshed in the background.
 * - A request that still gets 401 refreshes once and retries once.
 * - If the refresh fails, the session has really ended: onSessionEnded fires.
 */
let accessToken: string | null = null;
let expiresAt = 0;
let refreshing: Promise<boolean> | null = null;
let refreshTimer: ReturnType<typeof setTimeout> | undefined;

type EndReason = "expired" | "logout";
let onSessionEnded: (reason: EndReason) => void = () => {};
export function setSessionEndedHandler(fn: (reason: EndReason) => void) {
  onSessionEnded = fn;
}

export function hasSession(): boolean {
  return accessToken !== null;
}

interface TokenBody {
  access_token: string;
  expires_in: number;
}

function storeToken(t: TokenBody) {
  accessToken = t.access_token;
  expiresAt = Date.now() + t.expires_in * 1000;
  clearTimeout(refreshTimer);
  // Refresh a minute early (but not more often than every 10 s).
  refreshTimer = setTimeout(() => void refreshSession(), Math.max(10_000, t.expires_in * 1000 - 60_000));
}

export function clearSession() {
  accessToken = null;
  expiresAt = 0;
  clearTimeout(refreshTimer);
}

/** Swap the refresh cookie for a new access token. Concurrent callers share one request. */
export function refreshSession(): Promise<boolean> {
  refreshing ??= (async () => {
    try {
      const res = await fetch(buildUrl("/auth/refresh"), { method: "POST", credentials: "include" });
      if (!res.ok) {
        const hadSession = accessToken !== null;
        clearSession();
        if (hadSession) onSessionEnded("expired");
        return false;
      }
      storeToken((await res.json()) as TokenBody);
      return true;
    } catch {
      return accessToken !== null && Date.now() < expiresAt; // offline: keep a still-valid token
    } finally {
      refreshing = null;
    }
  })();
  return refreshing;
}

type Query = Record<string, string | number | boolean | null | undefined>;

function buildUrl(path: string, query?: Query) {
  const qs = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) {
    if (v !== undefined && v !== null && v !== "") qs.set(k, String(v));
  }
  const s = qs.toString();
  return `${BASE}${path}${s ? `?${s}` : ""}`;
}

/** FastAPI sends `detail` as a string (our errors) or a list (422 validation). */
function messageFrom(body: unknown, status: number): string {
  const detail = (body as { detail?: unknown } | null)?.detail;
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((d: { loc?: (string | number)[]; msg?: string }) => {
        const field = (d.loc ?? []).filter((p) => p !== "body" && p !== "query").join(".");
        const msg = (d.msg ?? "Invalid value").replace(/^Value error, /, "");
        return field ? `${field}: ${msg}` : msg;
      })
      .join(" · ");
  }
  if (status === 0) return "Cannot reach the server. Check your connection.";
  if (status === 429) return "Too many requests. Please wait a moment and try again.";
  if (status >= 500) return "The server had a problem. Please try again.";
  return `Request failed (${status})`;
}

interface RequestOptions {
  query?: Query;
  body?: unknown;
  form?: FormData;
  auth?: boolean;
  signal?: AbortSignal;
  headers?: Record<string, string>;
}

async function send(method: string, path: string, opts: RequestOptions): Promise<Response> {
  const headers: Record<string, string> = { Accept: "application/json", ...opts.headers };
  if (accessToken && opts.auth !== false) headers.Authorization = `Bearer ${accessToken}`;
  let body: BodyInit | undefined;
  if (opts.form) body = opts.form;
  else if (opts.body !== undefined) {
    headers["Content-Type"] = "application/json";
    body = JSON.stringify(opts.body);
  }
  try {
    return await fetch(buildUrl(path, opts.query), {
      method,
      headers,
      body,
      signal: opts.signal,
      credentials: "include", // the refresh cookie for /auth/*
    });
  } catch (e) {
    if (opts.signal?.aborted) throw e; // cancelled by the caller
    throw new ApiError(0, messageFrom(null, 0));
  }
}

async function request<T>(method: string, path: string, opts: RequestOptions = {}): Promise<T> {
  let res = await send(method, path, opts);
  // The access token may have just expired: refresh once and retry once.
  if (res.status === 401 && opts.auth !== false && (await refreshSession())) {
    res = await send(method, path, opts);
  }
  if (res.status === 204) return undefined as T;
  let data: unknown = null;
  try {
    data = await res.json();
  } catch {
    /* empty or non-JSON body */
  }
  if (!res.ok) {
    if (res.status === 401 && opts.auth !== false && accessToken !== null) {
      clearSession();
      onSessionEnded("expired");
    }
    throw new ApiError(res.status, messageFrom(data, res.status));
  }
  return data as T;
}

/** Download a file endpoint (e.g. an .xlsx report) and save it in the browser. */
export async function download(path: string, query?: Query, fallbackName = "download") {
  let res = await send("GET", path, { query });
  if (res.status === 401 && (await refreshSession())) res = await send("GET", path, { query });
  if (!res.ok) throw await apiErrorFrom(res);
  const name = /filename="([^"]+)"/.exec(res.headers.get("content-disposition") ?? "")?.[1] ?? fallbackName;
  const url = URL.createObjectURL(await res.blob());
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** For callers that need the raw Response (e.g. reading a stream): URL + auth header. */
export function apiUrl(path: string) {
  return buildUrl(path);
}
/** Auth header with a token that is valid now (refreshes first if it's about to expire). */
export async function freshAuthHeaders(): Promise<Record<string, string>> {
  if (accessToken && Date.now() > expiresAt - 30_000) await refreshSession();
  return accessToken ? { Authorization: `Bearer ${accessToken}` } : {};
}
/** Turns a non-OK Response into an ApiError. */
export async function apiErrorFrom(res: Response): Promise<ApiError> {
  let data: unknown = null;
  try {
    data = await res.json();
  } catch {
    /* non-JSON body */
  }
  return new ApiError(res.status, messageFrom(data, res.status));
}

export const api = {
  get: <T>(path: string, query?: Query, opts: { signal?: AbortSignal } = {}) =>
    request<T>("GET", path, { query, ...opts }),
  post: <T>(
    path: string,
    body?: unknown,
    opts: { auth?: boolean; signal?: AbortSignal; headers?: Record<string, string> } = {},
  ) => request<T>("POST", path, { body, ...opts }),
  patch: <T>(path: string, body: unknown) => request<T>("PATCH", path, { body }),
  del: (path: string) => request<void>("DELETE", path),
  upload: <T>(path: string, form: FormData) => request<T>("POST", path, { form }),
  /** Logged-in token exchange; stores the access token in memory. */
  login: async (email: string, password: string) => {
    const t = await request<TokenBody>("POST", "/auth/login", { body: { email, password }, auth: false });
    storeToken(t);
  },
  logout: async () => {
    try {
      await request<void>("POST", "/auth/logout", { auth: false });
    } finally {
      clearSession();
    }
  },
};

/**
 * Walks every page of a list endpoint (the API caps size at 100). Throws
 * instead of silently cutting the list short if it is longer than maxPages.
 */
export async function fetchAll<T>(path: string, query: Query = {}, maxPages = 20): Promise<T[]> {
  const out: T[] = [];
  for (let page = 1; page <= maxPages; page++) {
    const res = await api.get<Page<T>>(path, { ...query, page, size: 100 });
    out.push(...res.items);
    if (out.length >= res.total || res.items.length === 0) return out;
  }
  throw new ApiError(0, `Too many results to load at once (over ${maxPages * 100}); narrow the filter.`);
}

/** Runs async jobs with a small concurrency limit, keeping input order. */
export async function mapLimit<A, B>(items: A[], limit: number, fn: (a: A) => Promise<B>): Promise<B[]> {
  const out: B[] = new Array(items.length);
  let next = 0;
  const workers = Array.from({ length: Math.min(limit, items.length) }, async () => {
    while (next < items.length) {
      const i = next++;
      out[i] = await fn(items[i]!);
    }
  });
  await Promise.all(workers);
  return out;
}

/** A message for people, not a status code. */
export function errorText(e: unknown): string {
  if (e instanceof ApiError) return e.message;
  if (e instanceof DOMException && e.name === "AbortError") return "Cancelled";
  return e instanceof Error ? e.message : "Something went wrong";
}

/** A new random key for one money entry, so a retry can't record it twice. */
export function newIdempotencyKey(): string {
  return crypto.randomUUID();
}
