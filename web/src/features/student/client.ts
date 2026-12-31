import { StudentContractError, courseKey } from "./model.ts";

export class StudentApiError extends Error {
  readonly status: number; readonly code: string;
  readonly retryAt?: number;
  constructor(status: number, code: string, message: string, retryAt?: number) {
    super(message); this.status = status; this.code = code; this.retryAt = retryAt;
  }
}
const officialSubmission = /^\/student\/api\/course\/[a-z0-9][a-z0-9_-]{0,95}\/assignments\/[A-Za-z0-9_-]{1,256}\/submissions$/;
const practiceDraft = /^\/student\/api\/course\/[a-z0-9][a-z0-9_-]{0,95}\/assignments\/[A-Za-z0-9_-]{1,256}\/practice-draft$/;
const report = /^\/student\/api\/course\/[a-z0-9][a-z0-9_-]{0,95}\/assignments\/[A-Za-z0-9_-]{1,256}\/report$/;
const acknowledgeGuidance = /^\/student\/api\/course\/[a-z0-9][a-z0-9_-]{0,95}\/submissions\/bsub_[A-Za-z0-9_-]{1,251}\/guidance\/acknowledge$/;
const ideConnection = /^\/student\/api\/course\/[a-z0-9][a-z0-9_-]{0,95}\/ide-connection$/;
const postOnly = (path: string) => officialSubmission.test(path) || practiceDraft.test(path) ||
  report.test(path) || acknowledgeGuidance.test(path) || ideConnection.test(path);
// Only the canonical order produced by recordsPath. No identity, return URL,
// shadow query keys or credentials are accepted on paged reads.
const recordsRead = /^\/student\/api\/course\/[a-z0-9][a-z0-9_-]{0,95}\/records\?kind=(?:assignments|history(?:&assignment=[A-Za-z0-9_-]{1,256})?)&page=(?:1(?:&version=[a-f0-9]{64})?|(?:[2-9]|[1-9]\d{1,8})&version=[a-f0-9]{64})$/;
export function allowedStudentPath(path: string): boolean {
  if (recordsRead.test(path)) return true;
  if (postOnly(path) || path === "/student/api/privacy/dismiss") return true;
  if (/^\/student\/api\/(bootstrap|home|register|login|renew-google|logout|enroll|withdraw|password|reset|activate|privacy)$/.test(path)) return true;
  const match = /^\/student\/api\/course\/([a-z0-9][a-z0-9_-]{0,95})(\/(?:claims|privacy|materials\/search|(?:submissions|assignments)\/[A-Za-z0-9_-]{1,256}))?$/.exec(path);
  return Boolean(match && courseKey(match[1]));
}
// Gate retries separately from routing. Adding a new endpoint must never make
// a student action (login, consent, claim issuance, etc.) repeat automatically.
const repeatableRead = /^\/student\/api\/(?:bootstrap|home|privacy|course\/[^/]+(?:\/(?:privacy|(?:assignments|submissions)\/[^/]+))?)$/;
const transientCodes = new Set(["temporarily_unavailable", "rate_limited", "busy", "service_unavailable", "request_failed"]);
const requestBudget = 20_000;
// Never let a malformed proxy header disable a class for the entire session.
const maximumCooldown = 120_000;

// Only a failed, repeatable read may resume polling. Never reconnect a write,
// a denied account, a removed assignment or an unrecognised response.
export function courseReadRetryAt(error: unknown): number | null {
  if (!(error instanceof StudentApiError)) return null;
  if (error.status === 0 || error.status === 408 || error.status >= 500 ||
      (error.status === 429 && transientCodes.has(error.code))) return error.retryAt ?? 0;
  return null;
}

function retryDelay(response: Response, attempt: number, minimum = 500, maximum = maximumCooldown): number {
  const value = response.headers.get("Retry-After")?.trim();
  let requested = 0;
  if (value && /^\d+$/.test(value)) requested = Number(value) * 1000;
  else if (value && value.endsWith(" GMT")) {
    const until = Date.parse(value);
    if (Number.isFinite(until)) requested = until - Date.now();
  }
  // Even a shared Retry-After should not wake all the seats at once.
  return Math.min(maximum, Math.max(requested, minimum * 2 ** attempt) + Math.floor(Math.random() * 500));
}

function pause(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    signal.throwIfAborted();
    const cancel = () => { clearTimeout(timer); reject(signal.reason); };
    const timer = setTimeout(() => { signal.removeEventListener("abort", cancel); resolve(); }, ms);
    signal.addEventListener("abort", cancel, { once: true });
  });
}

function unreadableResponse(status: number): never {
  // A proxy timeout or a truncated overload response is not an identity
  // mismatch. Do not turn it into a contract failure that wipes local drafts.
  if (status === 408 || status === 429 || status >= 500)
    throw new StudentApiError(status, "temporarily_unavailable", "서버 응답이 지연되고 있습니다. 잠시 후 다시 시도하세요.");
  throw new StudentContractError();
}

async function readResponse(response: Response): Promise<unknown> {
  if (!response.headers.get("Content-Type")?.toLowerCase().includes("application/json")) {
    void response.body?.cancel().catch(() => {});
    unreadableResponse(response.status);
  }
  const text = await response.text(); if (text.length > 2 * 1024 * 1024) unreadableResponse(response.status);
  let payload: unknown; try { payload = JSON.parse(text); } catch { unreadableResponse(response.status); }
  if (!response.ok) {
    const value = payload as { error?: { code?: unknown; message?: unknown } };
    const code = typeof value?.error?.code === "string" && /^[a-z0-9_]{1,80}$/.test(value.error.code) ? value.error.code : "request_failed";
    const message = typeof value?.error?.message === "string" && value.error.message.length <= 1000 ? value.error.message : "요청을 처리하지 못했습니다. 다시 확인해 주세요.";
    throw new StudentApiError(response.status, code, message);
  }
  return payload;
}

export async function studentRequest(path: string, fields?: Record<string, string>, signal?: AbortSignal, fetcher: typeof fetch = fetch): Promise<unknown> {
  if (!allowedStudentPath(path) || (postOnly(path) && !fields)) throw new StudentContractError();
  if (fields !== undefined && recordsRead.test(path)) throw new StudentContractError();
  const canRetry = fields === undefined && (repeatableRead.test(path) || recordsRead.test(path));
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
        if ((practiceDraft.test(path) || ideConnection.test(path)) && response.status !== 200) throw new StudentContractError();
        if (officialSubmission.test(path) && response.status !== (fields?.action === "lookup" || fields?.action === "restore" ? 200 : 202))
          throw new StudentContractError();
        timeout.signal.throwIfAborted();
        return payload;
      } catch (error) {
        if (!(error instanceof StudentApiError)) throw error;
        // A password is a single attempt. Keep the cooldown in the login form,
        // never replay the POST. Older servers report authentication capacity
        // as 503 invalid_request. Only an account limit can last 15 minutes.
        if (fields && path === "/student/api/login" && [429, 503].includes(error.status) &&
            (transientCodes.has(error.code) || (error.status === 503 &&
              ["student_auth_busy", "storage_busy", "invalid_request"].includes(error.code)))) {
          const maximum = error.status === 429 && error.code === "rate_limited" ? 900_000 : maximumCooldown;
          throw new StudentApiError(error.status, error.code, error.message, Date.now() + retryDelay(response, attempt, 2000, maximum));
        }
        // Draft writes are conditional. Surface an explicit rate limit to the
        // editor, which owns consent, version and focus. Never replay a POST here.
        if (practiceDraft.test(path) && response.status === 429 && transientCodes.has(error.code)) {
          throw new StudentApiError(error.status, error.code, error.message, Date.now() + retryDelay(response, attempt, 2000));
        }
        const retry = canRetry && [429, 503].includes(response.status) && transientCodes.has(error.code);
        // For a write, pass the cooldown to the manual receipt lookup only.
        // A submission quota is a definite rejection, not an ambiguous receipt.
        const pending = officialSubmission.test(path) && fields?.action !== "restore" &&
          (response.status === 408 || response.status >= 500 ||
            (response.status === 429 && error.code !== "submission_limit_exceeded"));
        if (!retry && !pending && !(canRetry && courseReadRetryAt(error) !== null && response.headers.has("Retry-After"))) throw error;
        const delay = retryDelay(response, attempt);
        if (!retry || attempt >= 2 || delay >= deadline - Date.now()) {
          // A new GET from the polling loop must respect the same Retry-After
          // even when it falls outside this request's remaining retry budget.
          throw new StudentApiError(error.status, error.code, error.message, Date.now() + delay);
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
