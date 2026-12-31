// The server supplies a non-authorizing, per-login history scope. Neither
// messages nor lock names ever contain an account, token, draft or receipt.
function key(scope: string) {
  return "autograde:student:" + scope;
}

export function markWork(scope?: string): (() => void) | undefined {
  if (!scope) return;
  let release: () => void;
  const held = new Promise<void>(resolve => {release = resolve;});
  // Shared markers coexist and expire with their documents, including when
  // a tab crashes. Never take an exclusive lock or wait for another tab.
  try {
    if (!window.navigator.locks) return;
    void window.navigator.locks.request(key(scope), {mode: "shared"}, () => held).catch(() => {});
  } catch {
    return;
  }
  return () => release();
}

export async function otherWork(scope: string, local: boolean): Promise<boolean | "unknown"> {
  try {
    const locks = window.navigator.locks;
    if (!locks?.query) return "unknown";
    const {held} = await locks.query();
    if (!held) return "unknown";
    const count = held.filter(lock => lock.name === key(scope)).length;
    return local && !count ? "unknown" : count > (local ? 1 : 0);
  } catch {
    return "unknown";
  }
}

export function onSignOut(scope: string, onEnded: () => void) {
  try {
    const channel = new window.BroadcastChannel(key(scope));
    channel.onmessage = event => {
      if (event.data === "ended") onEnded();
    };
    return () => channel.close();
  } catch {
    // Focus and visibility checks still revalidate against the server.
    return;
  }
}

export function announceSignOut(scope?: string) {
  if (!scope) return;
  try {
    const channel = new window.BroadcastChannel(key(scope));
    channel.postMessage("ended");
    channel.close();
  } catch {
    // Do not change a confirmed server logout into a failed logout.
  }
}

// This only clears a stale display. No authority, user, code or review
// travels through the channel. Revocation itself is always server-side.
export function onDisconnect(scope: string, course: string, clear: () => void) {
  try {
    const channel = new window.BroadcastChannel(key(scope) + ":ide:" + course);
    channel.onmessage = event => { if (event.data === "disconnected") clear(); };
    return () => channel.close();
  } catch {
    return;
  }
}

export function announceDisconnect(scope: string | undefined, course: string) {
  if (!scope) return;
  try {
    const channel = new window.BroadcastChannel(key(scope) + ":ide:" + course);
    channel.postMessage("disconnected");
    channel.close();
  } catch {
    // A disabled channel cannot undo a successful server revocation.
  }
}

const scopeFormat = /^[a-f0-9]{64}$/;
const probeLimit = 4096;

// Limit decoded bytes even when a proxy compresses the response or omits its length.
async function probeBody(response: Response, signal: AbortSignal): Promise<unknown> {
  const length = response.headers.get("content-length");
  if (signal.aborted || response.redirected || ![200, 401].includes(response.status) ||
      response.headers.get("content-type")?.split(";")[0].trim().toLowerCase() !== "application/json" ||
      (length !== null && (!/^\d+$/.test(length) || Number(length) > probeLimit))) {
    void response.body?.cancel().catch(() => {});
    return null;
  }
  const reader = response.body?.getReader();
  if (!reader) return null;
  const cancel = () => { void reader.cancel().catch(() => {}); };
  signal.addEventListener("abort", cancel, {once: true});
  try {
    const bytes = new Uint8Array(probeLimit);
    let used = 0;
    for (;;) {
      const {done, value} = await reader.read();
      if (signal.aborted) return null;
      if (done) break;
      if (value.byteLength > probeLimit - used) { cancel(); return null; }
      bytes.set(value, used);
      used += value.byteLength;
    }
    return JSON.parse(new TextDecoder("utf-8", {fatal: true}).decode(bytes.subarray(0, used)));
  } finally {
    signal.removeEventListener("abort", cancel);
    reader.releaseLock();
  }
}

function object(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

// This endpoint never issues a cookie or renews a login. A proxy or network
// failure must hide the screen without being mistaken for an account change.
export async function checkStudentSeat(scope: string, signal: AbortSignal, fetcher: typeof fetch = fetch):
    Promise<"current" | "ended" | "unavailable"> {
  if (signal.aborted || typeof scope !== "string" || !scopeFormat.test(scope)) return "unavailable";
  try {
    const started = performance.now();
    const response = await fetcher("/student/api/session", {
      method: "GET", mode: "same-origin", credentials: "same-origin", cache: "no-store",
      redirect: "error", headers: {Accept: "application/json"}, signal,
    });
    const data = await probeBody(response, signal);
    if (signal.aborted || !object(data) || Object.keys(data).length !== 2) return "unavailable";
    if (response.status === 401) {
      const error = data.error;
      return data.ok === false && object(error) && error.code === "login_required" &&
        Object.keys(error).every(k => k === "code" || k === "message" && typeof error.message === "string")
        ? "ended" : "unavailable";
    }
    if (data.ok !== true || !object(data.result) || Object.keys(data.result).length !== 2) return "unavailable";
    const {navigation_scope: current, expires_in: seconds} = data.result;
    if (typeof current !== "string" || !scopeFormat.test(current) || typeof seconds !== "number" ||
        !Number.isInteger(seconds) || seconds < 1 || seconds > 600) return "unavailable";
    if (current !== scope) return "ended";
    return performance.now() - started < seconds * 1000 ? "current" : "unavailable";
  } catch {
    return "unavailable";
  }
}
