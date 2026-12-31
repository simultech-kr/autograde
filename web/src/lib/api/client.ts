import { ContractError, parseBootstrap, parseProgress, parseResults } from "../contracts/instructor.ts";
import { caseCount, caseFilterValue, caseSelection, type ResultsQuery } from "../../features/results/query.ts";

const PREFIX = "/instructor/api/v1";
export class ApiError extends Error {
  readonly status: number;
  readonly code: string;
  readonly requestId: string;
  constructor(status: number, code: string, message: string, requestId = "") {
    super(message); this.status = status; this.code = code; this.requestId = requestId;
  }
}
export function terminalError(error: unknown): boolean {
  return error instanceof ApiError && ([401, 403, 404].includes(error.status) || error.code === "next_ui_disabled");
}
async function read<T>(url: string, parse: (v: unknown) => T, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, {
    method: "GET", credentials: "same-origin", cache: "no-store", redirect: "error",
    headers: { Accept: "application/json" }, signal,
  });
  let body: unknown;
  try { body = await response.json(); } catch {
    throw new ApiError(response.status, "invalid_response", "서버의 응답을 확인하지 못했습니다. 연결 주소와 서버 상태를 확인해 주세요.");
  }
  if (!response.ok) {
    const b = body && typeof body === "object" ? body as Record<string, unknown> : {};
    const e = b.error && typeof b.error === "object" ? b.error as Record<string, unknown> : {};
    throw new ApiError(response.status, typeof e.code === "string" ? e.code : "request_failed",
      typeof e.message === "string" ? e.message : "요청을 처리하지 못했습니다.", typeof b.request_id === "string" ? b.request_id : "");
  }
  return parse(body);
}
export function bootstrap(signal: AbortSignal) { return read(`${PREFIX}/bootstrap`, parseBootstrap, signal); }
export function resultsURL(course: string, query: ResultsQuery, version?: string, activity = false): string {
  const p = new URLSearchParams({ status: query.status, sort: query.sort, page: String(query.page), page_size: "20" });
  if (query.assignment) p.set("assignment_id", query.assignment);
  if (caseFilterValue(query.assignment, query.caseFilter)) p.set("case_filter", query.caseFilter);
  if (query.student) p.set("student", query.student);
  if (version) p.set("version", version);
  if (activity) p.set("activity", "1");
  return `${PREFIX}/courses/${encodeURIComponent(course)}/results?${p}`;
}
export function progress(course: string, assignment: string, signal: AbortSignal, waitingForGuidance = false, activity = false) {
  const params = new URLSearchParams({ progress_only: "1" });
  if (waitingForGuidance) params.set("status", "guidance_pending");
  if (assignment) params.set("assignment_id", assignment);
  if (activity) params.set("activity", "1");
  return read(`${PREFIX}/courses/${encodeURIComponent(course)}/results?${params}`, body => {
    const snapshot = parseProgress(body);
    if (snapshot.course_key !== course || snapshot.grading_progress.assignment_id !== assignment) throw new ContractError();
    return snapshot;
  }, signal);
}
export function results(course: string, query: ResultsQuery, signal: AbortSignal, version?: string, activity = false) {
  return read(resultsURL(course, query, version, activity), body => {
    const data = parseResults(body);
    if (data.course_key !== course || data.page !== query.page ||
        (version !== undefined && data.version !== version) ||
        (data.grading_progress && data.grading_progress.assignment_id !== query.assignment)) throw new ContractError();
    if (query.status === "guidance_pending" && (data.rows.length > data.total ||
        data.rows.some(row => !row.assignment_ready || !row.submission_id || row.state !== "published" ||
          row.instructor_guidance?.acknowledged_at !== null || (query.assignment && row.assignment_id !== query.assignment)))) {
      throw new ContractError();
    }
    // A missing aggregate after a re-submission must not turn a case drill-down
    // into an unfiltered list of students.
    if (query.caseFilter) {
      const selected = caseSelection(query.caseFilter);
      if (!selected || !query.assignment) throw new ContractError();
      const item = data.case_insights?.cases.find(entry => entry.index === selected.index);
      const maximum = selected.kind === "precheck" ? data.case_insights?.precheck_failed ?? 0 : caseCount(item, selected.kind);
      if (data.summary.scope !== "assignment" || data.total > maximum || data.rows.length > data.total ||
          data.rows.some(row => row.assignment_id !== query.assignment || row.state !== "published" || !row.submission_id ||
            (selected.comparison && row.submission_count < 2))) {
        throw new ContractError();
      }
    }
    return data;
  }, signal);
}
export function entryURL(course = "", assignment = "", caseFilter = "") {
  const p = new URLSearchParams({ screen: "results" });
  if (course) p.set("course_key", course);
  if (course && /^[A-Za-z0-9_.~-]{1,128}$/.test(assignment)) {
    p.set("assignment_id", assignment);
    if (caseFilterValue(assignment, caseFilter)) p.set("case_filter", caseFilter);
  }
  return `${PREFIX}/entry?${p}`;
}
