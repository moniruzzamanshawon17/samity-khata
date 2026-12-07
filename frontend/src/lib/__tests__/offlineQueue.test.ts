import "fake-indexeddb/auto";
import { beforeEach, describe, expect, it, vi } from "vitest";

const post = vi.fn();
vi.mock("../api", async (orig) => {
  const real = await orig<typeof import("../api")>();
  return { ...real, api: { ...real.api, post: (...args: unknown[]) => post(...args) } };
});

const { ApiError } = await import("../api");
const q = await import("../offlineQueue");

const body = { member_id: 1, type: "deposit" as const, amount_paisa: 50_000, occurred_on: "2026-07-10", loan_id: null };

describe("offline queue", () => {
  beforeEach(async () => {
    post.mockReset();
    for (const e of await q.pending()) await q.discard(e.key);
  });

  it("sends queued entries with their original Idempotency-Key, then forgets them", async () => {
    await q.enqueue({ key: "k-1", body, memberName: "Rahima", queuedAt: 1 });
    post.mockResolvedValue({ id: 9 });
    expect(await q.syncQueue()).toEqual({ sent: 1, failed: 0 });
    expect(post).toHaveBeenCalledWith("/transactions", body, { headers: { "Idempotency-Key": "k-1" } });
    expect(await q.pending()).toEqual([]);
  });

  it("stops at a network failure and keeps everything for later", async () => {
    await q.enqueue({ key: "a", body, memberName: "A", queuedAt: 1 });
    await q.enqueue({ key: "b", body, memberName: "B", queuedAt: 2 });
    post.mockRejectedValue(new ApiError(0, "offline"));
    expect(await q.syncQueue()).toEqual({ sent: 0, failed: 0 });
    expect(post).toHaveBeenCalledTimes(1);
    expect((await q.pending()).map((e) => e.key)).toEqual(["a", "b"]);
  });

  it("keeps an entry the server refused, with the reason", async () => {
    await q.enqueue({ key: "c", body, memberName: "C", queuedAt: 1 });
    post.mockRejectedValue(new ApiError(422, "At most Tk 100 can be withdrawn"));
    expect(await q.syncQueue()).toEqual({ sent: 0, failed: 1 });
    const [left] = await q.pending();
    expect(left?.lastError).toContain("At most");
  });

  it("tells network failures from refusals", () => {
    expect(q.isOffline(new ApiError(0, "x"))).toBe(true);
    expect(q.isOffline(new ApiError(409, "x"))).toBe(false);
  });
});
