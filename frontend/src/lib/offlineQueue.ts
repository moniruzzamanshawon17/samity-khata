/*
 * Offline queue for the collector's screen.
 *
 * Village coverage is patchy on collection day. When a deposit or repayment
 * can't reach the server (no network), it is kept here, in IndexedDB on the
 * phone, and sent when the connection comes back.
 *
 * Every entry carries the Idempotency-Key it was first tried with, so if the
 * first attempt did reach the server and only the answer was lost, sending it
 * again returns the same transaction instead of recording the money twice.
 */
import { ApiError, api } from "./api";
import type { Transaction, TransactionInput } from "./types";

export interface QueuedEntry {
  key: string; // Idempotency-Key, also the IndexedDB key
  body: TransactionInput;
  memberName: string;
  queuedAt: number;
  lastError?: string;
}

const DB = "samity-khata";
const STORE = "pending-transactions";
const listeners = new Set<() => void>();

function open(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB, 1);
    req.onupgradeneeded = () => req.result.createObjectStore(STORE, { keyPath: "key" });
    req.onsuccess = () => resolve(req.result);
    req.onerror = () => reject(req.error);
  });
}

async function tx<T>(mode: IDBTransactionMode, run: (store: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open();
  return new Promise<T>((resolve, reject) => {
    const t = db.transaction(STORE, mode);
    const req = run(t.objectStore(STORE));
    t.oncomplete = () => {
      db.close();
      resolve(req.result);
    };
    t.onerror = () => {
      db.close();
      reject(t.error);
    };
  });
}

function changed() {
  for (const fn of listeners) fn();
}

/** Re-render when the queue changes. Returns an unsubscribe function. */
export function onQueueChange(fn: () => void): () => void {
  listeners.add(fn);
  return () => listeners.delete(fn);
}

export async function pending(): Promise<QueuedEntry[]> {
  const all = await tx<QueuedEntry[]>("readonly", (s) => s.getAll() as IDBRequest<QueuedEntry[]>);
  return all.sort((a, b) => a.queuedAt - b.queuedAt);
}

export async function enqueue(entry: QueuedEntry): Promise<void> {
  await tx("readwrite", (s) => s.put(entry));
  changed();
}

async function remove(key: string): Promise<void> {
  await tx("readwrite", (s) => s.delete(key));
  changed();
}

/** A network failure (worth retrying later), as opposed to the server saying no. */
export function isOffline(e: unknown): boolean {
  return e instanceof ApiError && e.status === 0;
}

let syncing: Promise<{ sent: number; failed: number }> | null = null;

/**
 * Send everything queued, oldest first. Stops at the first network failure
 * (still offline). An entry the server refuses (e.g. the bylaw limit changed)
 * stays queued with its error so the collector can see and delete it.
 */
export function syncQueue(): Promise<{ sent: number; failed: number }> {
  syncing ??= (async () => {
    let sent = 0;
    let failed = 0;
    try {
      for (const entry of await pending()) {
        try {
          await api.post<Transaction>("/transactions", entry.body, { headers: { "Idempotency-Key": entry.key } });
          await remove(entry.key);
          sent++;
        } catch (e) {
          if (isOffline(e)) break;
          failed++;
          await enqueue({ ...entry, lastError: e instanceof Error ? e.message : String(e) });
        }
      }
    } finally {
      syncing = null;
    }
    return { sent, failed };
  })();
  return syncing;
}

export async function discard(key: string): Promise<void> {
  await remove(key);
}

/** Start syncing whenever the browser comes back online (call once at startup). */
let autoSyncStarted = false;
export function startAutoSync() {
  if (autoSyncStarted || typeof window === "undefined" || !("indexedDB" in window)) return;
  autoSyncStarted = true;
  window.addEventListener("online", () => void syncQueue());
  if (navigator.onLine) void syncQueue().catch(() => {});
}
