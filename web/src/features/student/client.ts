import { StudentContractError, courseKey } from "./model.ts";

export class StudentApiError extends Error {
  readonly status: number; readonly code: string;
  readonly retryAt?: number;
  constructor(status: number, code: string, message: string, retryAt?: number) {
    super(message); this.status = status; this.code = code; this.retryAt = retryAt;
  }
}
const officialSubmission = /^\/student\/api\/course\/[a-z0-9][a-z0-9_-]{0,95}\/assignments\/[A-Za-z0-9_-]{1,256}\/submissions$/;
const report = /^\/student\/api\/course\/[a-z0-9][a-z0-9_-]{0,95}\/assignments\/[A-Za-z0-9_-]{1,256}\/report$/;
export function allowedStudentPath(path: string): boolean {
  if (officialSubmission.test(path) || report.test(path) || path === "/student/api/privacy/dismiss") return true;
  if (/^\/student\/api\/(bootstrap|home|register|login|logout|enroll|withdraw|password|reset|activate|privacy)$/.test(path)) return true;
  const match = /^\/student\/api\/course\/([a-z0-9][a-z0-9_-]{0,95})(\/(?:claims|privacy|materials\/search|(?:submissions|assignments)\/[A-Za-z0-9_-]{1,256}))?$/.exec(path);
  return Boolean(match && courseKey(match[1]));
}
// Gate retries separately from routing. Adding a new endpoint must never make
// a student action (login, consent, claim issuance, etc.) repeat automatically.
const repeatableRead = /^\/student\/api\/(?:bootstrap|home|privacy|course\/[^/]+(?:\/(?:privacy|(?:assignments|submissions)\/[^/]+))?)$/;
const transientCodes = new Set(["temporarily_unavailable", "rate_limited", "busy", "service_unavailable", "request_failed"]);
const requestBudget = 20_000;

// Only a failed, repeatable read may resume polling. Never reconnect a write,
// a denied account, a removed assignment or an unrecognised response.
export function courseReadRetryAt(error: unknown): number | null {
  if (!(error instanceof StudentApiError)) return null;
  if (error.status === 0 || error.status === 408 || error.status >= 500 ||
      (error.status === 429 && transientCodes.has(error.code))) return error.retryAt ?? 0;
  return null;
}

function retryDelay(response: Response, attempt: number): number {
  const value = response.headers.get("Retry-After")?.trim();
  if (value && /^\d+$/.test(value)) return Number(value) * 1000;
  if (value && value.endsWith(" GMT")) {
    const until = Date.parse(value);
    if (Number.isFinite(until)) return Math.max(0, until - Date.now());
  }
  // Spread cold classroom starts when Nginx sends a bare 429.
  return 500 * 2 ** attempt + Math.floor(Math.random() * 500);
}

function pause(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    signal.throwIfAborted();
    const cancel = () => { clearTimeout(timer); reject(signal.reason); };
    const timer = setTimeout(() => { signal.removeEventListener("abort", cancel); resolve(); }, ms);
    signal.addEventListener("abort", cancel, { once: true });
  });
}

async function readResponse(response: Response): Promise<unknown> {
  if (!response.headers.get("Content-Type")?.toLowerCase().includes("application/json")) {
    void response.body?.cancel().catch(() => {});
    if (response.status >= 500 || response.status === 429)
      throw new StudentApiError(response.status, "temporarily_unavailable", "서버 응답이 지연되고 있습니다. 잠시 후 다시 시도하세요.");
    throw new StudentContractError();
  }
  const text = await response.text(); if (text.length > 2 * 1024 * 1024) throw new StudentContractError();
  let payload: unknown; try { payload = JSON.parse(text); } catch { throw new StudentContractError(); }
  if (!response.ok) {
    const value = payload as { error?: { code?: unknown; message?: unknown } };
    const code = typeof value?.error?.code === "string" && /^[a-z0-9_]{1,80}$/.test(value.error.code) ? value.error.code : "request_failed";
    const message = typeof value?.error?.message === "string" && value.error.message.length <= 1000 ? value.error.message : "요청을 처리하지 못했습니다. 다시 확인해 주세요.";
    throw new StudentApiError(response.status, code, message);
  }
  return payload;
}

export async function studentRequest(path: string, fields?: Record<string, string>, signal?: AbortSignal, fetcher: typeof fetch = fetch): Promise<unknown> {
  if (!allowedStudentPath(path) || ((officialSubmission.test(path) || report.test(path)) && !fields)) throw new StudentContractError();
  const canRetry = fields === undefined && repeatableRead.test(path);
  const deadline = Date.now() + requestBudget;
  const timeout = new AbortController(), timer = setTimeout(() => timeout.abort(), requestBudget);
  const abort = () => timeout.abort(signal?.reason); signal?.addEventListener("abort", abort, { once: true });
  if (signal?.aborted) abort();
  try {
    for (let attempt = 0; ; attempt++) {
      if (Date.now() >= deadline) timeout.abort();
      timeout.signal.throwIfAborted();
      // Reserve part of the same 20s budget for a single fresh connection
      // when opening the portal stalls before receiving response headers.
      // Never repeat a POST, credential failure or a cancelled navigation.
      const initial = canRetry && path === "/student/api/bootstrap" && attempt === 0 &&
        typeof AbortSignal.any === "function" ? new AbortController() : null;
      const stalled = initial ? setTimeout(() => initial.abort(), 8000 + Math.floor(Math.random() * 1000)) : undefined;
      let response: Response;
      try {
        response = await fetcher(path, { method: fields ? "POST" : "GET", mode: "same-origin", credentials: "same-origin", cache: "no-store", redirect: "error",
          signal: initial ? AbortSignal.any([initial.signal, timeout.signal]) : timeout.signal,
          headers: { Accept: "application/json", ...(fields ? { "Content-Type": "application/x-www-form-urlencoded;charset=UTF-8" } : {}) },
          ...(fields ? { body: new URLSearchParams(fields).toString() } : {}) });
      } catch (error) {
        if (initial?.signal.aborted && !timeout.signal.aborted && Date.now() < deadline) continue;
        throw error;
      } finally {
        clearTimeout(stalled);
      }
      try {
        const payload = await readResponse(response);
        if (officialSubmission.test(path) && response.status !== (fields?.action === "lookup" ? 200 : 202))
          throw new StudentContractError();
        timeout.signal.throwIfAborted();
        return payload;
      } catch (error) {
        if (!canRetry || ![429, 503].includes(response.status) ||
            !(error instanceof StudentApiError) || !transientCodes.has(error.code)) throw error;
        const delay = retryDelay(response, attempt);
        if (attempt >= 2 || delay >= deadline - Date.now()) {
          // A new GET from the polling loop must respect the same Retry-After
          // even when it falls outside this request's remaining retry budget.
          throw new StudentApiError(error.status, error.code, error.message,
            Number.isFinite(delay) ? Date.now() + delay : undefined);
        }
        await pause(delay, timeout.signal);
      }
    }
  } catch (error) {
    if (signal?.aborted) throw error;
    if (error instanceof StudentApiError || error instanceof StudentContractError) throw error;
    throw new StudentApiError(0, timeout.signal.aborted ? "request_timeout" : "network_error", timeout.signal.aborted ? "서버 응답이 지연되고 있습니다. 잠시 후 다시 확인하세요." : "서버에 연결하지 못했습니다. 인터넷 연결을 확인하고 다시 시도하세요.");
  } finally { clearTimeout(timer); signal?.removeEventListener("abort", abort); }
}
