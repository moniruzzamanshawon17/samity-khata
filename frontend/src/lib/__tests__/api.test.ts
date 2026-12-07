import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { api, clearSession, hasSession, refreshSession, setSessionEndedHandler } from "../api";

const json = (status: number, body: unknown) =>
  new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });

describe("session handling", () => {
  const fetchMock = vi.fn();
  beforeEach(() => {
    clearSession();
    fetchMock.mockReset();
    vi.stubGlobal("fetch", fetchMock);
  });
  afterEach(() => vi.unstubAllGlobals());

  it("keeps the access token in memory, not in localStorage", async () => {
    fetchMock.mockResolvedValueOnce(json(200, { access_token: "tok-1", expires_in: 900 }));
    await api.login("a@example.com", "password1");
    expect(hasSession()).toBe(true);
    expect(localStorage.length).toBe(0);
  });

  it("refreshes once on a 401 and retries the request", async () => {
    fetchMock
      .mockResolvedValueOnce(json(200, { access_token: "old", expires_in: 900 })) // login
      .mockResolvedValueOnce(json(401, { detail: "expired" })) // GET with old token
      .mockResolvedValueOnce(json(200, { access_token: "new", expires_in: 900 })) // refresh
      .mockResolvedValueOnce(json(200, { ok: true })); // retried GET
    await api.login("a@example.com", "password1");
    expect(await api.get("/auth/me")).toEqual({ ok: true });
    const retried = fetchMock.mock.calls[3]![1] as RequestInit;
    expect((retried.headers as Record<string, string>).Authorization).toBe("Bearer new");
  });

  it("ends the session when the refresh cookie is no good", async () => {
    const ended = vi.fn();
    setSessionEndedHandler(ended);
    fetchMock
      .mockResolvedValueOnce(json(200, { access_token: "old", expires_in: 900 }))
      .mockResolvedValueOnce(json(401, { detail: "expired" }))
      .mockResolvedValueOnce(json(401, { detail: "Your session has expired" }));
    await api.login("a@example.com", "password1");
    await expect(api.get("/members")).rejects.toThrow();
    expect(ended).toHaveBeenCalledWith("expired");
    expect(hasSession()).toBe(false);
  });

  it("shares one refresh between concurrent callers", async () => {
    fetchMock.mockResolvedValue(json(200, { access_token: "t", expires_in: 900 }));
    await Promise.all([refreshSession(), refreshSession(), refreshSession()]);
    expect(fetchMock).toHaveBeenCalledTimes(1);
  });
});
