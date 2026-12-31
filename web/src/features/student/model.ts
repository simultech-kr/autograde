import {portalTime} from "../../lib/portalTime.ts";
import {courseTerm, sectionLabel} from "../../lib/courseLabel.ts";
import {parseMaterialCatalog, type MaterialCatalog} from "./workbench.ts";

export type Course = {
  course_key: string; code: string; name: string; year?: number | string; semester?: number | string;
  section: string; term?: string; status: "available" | "pending" | "matched" | "suspended";
  request_status: "pending" | "matched" | null; enrolled: boolean; eligible: boolean; can_withdraw: boolean;
};
export type Bootstrap = {
  authenticated: boolean; csrf: string; expires_at: string | null; server_time?: string;
  navigation_scope?: string; google_login_enabled?: boolean; google_renewal?: {request_id:string; expires_at:string}; renewal_receipt?: string; google_classroom_enabled?: boolean;
  student: { student_key: string; verified: boolean; login_provider?: "google" } | null; courses: Course[]; api_base_url: string; message?: string;
};
export type PracticeDraftInfo = {version: string; saved_at: string};
export type Assignment = {
  result_policy?: "immediate" | "score_only" | "after_deadline" | "manual"; max_score?: number;
  report_enabled?: boolean; web_submission_revision?: string; web_restore_available?: boolean;
  practice_draft?: PracticeDraftInfo | null;
  environment_package?: "python-3.12"; practice_zip?: boolean; title_context?: string; has_submission?: boolean;
  assignment_id: string; assignment_key: string; title: string; opens_at: string | null; due_at: string | null; accepted_at: string | null;
};
export type GuidanceSummary = {revision: number; updated_at: string; acknowledged_at: string | null};
export type Receipt = {
  submission_id: string; assignment_id: string; title: string; title_context?: string; assignment_key: string; received_at: string;
  state: string; code_version: string; score: number | null; max_score: number | null; published_at: string | null; version: number;
  feedback_policy?: "score_only" | "details_allowed";
  publication_wait?: "manual" | "after_deadline";
  instructor_guidance?: GuidanceSummary;
  previous_guidance_pending?: {count:number; submission_id:string; revision:number};
  grading_interrupted?: boolean;
  previous_best_id?: string | null; previous_best_score?: number | null; previous_best_max_score?: number | null; previous_best_at?: string | null;
};
export type CourseData = {
  assignment_scope?: string | null;
  reservedOpensAt?: string;
  student_key: string;
  gradebook?: Gradebook | null;
  materials?: MaterialCatalog;
  course: Pick<Course, "course_key" | "name" | "code" | "section" | "year" | "semester" | "term">;
  overview: { assignments: Assignment[]; latest: Receipt[]; history: Receipt[]; history_truncated: boolean; latest_truncated: boolean; assignments_truncated: boolean; limit: number };
  links: { assignments: string; materials?: string; exam_papers?: string }; csrf: string; server_time: string; api_base_url: string;
};
export type Gradebook = {
  publication_id: string; title: string; published_at: string; version: number;
  items: {key: string; label: string; value: number | string | null}[];
};
export type Claim = { code: string; expires_at: string; api_url: string; assignment_id: string; title: string };
export type LearningHome = {
  student_key: string; server_time: string; courses_truncated: boolean;
  courses: {course_key: string; overview: Pick<CourseData["overview"], "assignments" | "latest" | "assignments_truncated" | "latest_truncated" | "limit">}[];
};
export class StudentContractError extends Error {
  constructor() { super("서버 응답을 확인할 수 없습니다. 화면을 다시 열고, 반복되면 교수자에게 문의하세요."); }
}
const object = (value: unknown): Record<string, unknown> => {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new StudentContractError();
  return value as Record<string, unknown>;
};
const str = (value: unknown, maximum = 1000): string => {
  if (typeof value !== "string" || value.length > maximum || /[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(value)) throw new StudentContractError();
  return value;
};
const bool = (value: unknown): boolean => { if (typeof value !== "boolean") throw new StudentContractError(); return value; };
const nullableString = (value: unknown) => value === null || value === undefined ? null : str(value);
const numeric = (value: unknown): number | null => {
  if (value === null || value === undefined) return null;
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) throw new StudentContractError();
  return value;
};
const list = (value: unknown): unknown[] => { if (!Array.isArray(value) || value.length > 10000) throw new StudentContractError(); return value; };
const date = (value: unknown): string => { const result = str(value, 80); if (!Number.isFinite(Date.parse(result))) throw new StudentContractError(); return result; };
const dateOrNull = (value: unknown) => value === null || value === undefined ? null : date(value);
export function courseKey(value: unknown): string {
  const key = str(value, 96);
  if (!/^[a-z0-9][a-z0-9_-]*$/.test(key)) throw new StudentContractError();
  return key;
}
export function apiAddress(value: unknown): string {
  const raw = str(value, 512); let url: URL;
  try { url = new URL(raw); } catch { throw new StudentContractError(); }
  if (!["http:", "https:"].includes(url.protocol) || url.username || url.password || url.search || url.hash || url.pathname !== "/") throw new StudentContractError();
  return url.origin;
}
export function coursePath(key: string): string { return `/student/api/course/${courseKey(key)}`; }
export type StudentView = "home" | "catalog" | "course" | "scores" | "materials" | "account" | "privacy";
export function studentAddress(view: StudentView, key = "", assignment: string | null = null) {
  const params = new URLSearchParams();
  if (key) params.set("course_key", key);
  if (view !== "home" && view !== "course") params.set("view", view);
  if (assignment !== null) params.set("assignment", assignment);
  return "/app/student" + (params.size ? "?" + params.toString() : "");
}
export function courseLink(key: string, value: unknown, suffix: string): string {
  const path = str(value, 256);
  if (path !== `/courses/${courseKey(key)}/${suffix}`) throw new StudentContractError();
  return path;
}
export function unwrap(value: unknown): unknown {
  const envelope = object(value);
  if (envelope.ok !== true || !Object.hasOwn(envelope, "result")) throw new StudentContractError();
  return envelope.result;
}
export function parseBootstrap(value: unknown): Bootstrap {
  const body = object(unwrap(value)); const authenticated = bool(body.authenticated);
  const rawStudent = body.student === null ? null : object(body.student);
  const student = rawStudent ? { student_key: str(rawStudent.student_key, 20), verified: bool(rawStudent.verified),
    ...(rawStudent.login_provider === "google" ? {login_provider: "google" as const} : {}) } : null;
  if (student && !/^\d{4,20}$/.test(student.student_key) || authenticated !== Boolean(student)) throw new StudentContractError();
  const expires_at = dateOrNull(body.expires_at);
  if (authenticated && !expires_at || !authenticated && expires_at) throw new StudentContractError();
  const seen = new Set<string>();
  const courses = list(body.courses).map(value => {
    const item = object(value), key = courseKey(item.course_key), status = str(item.status);
    if (seen.has(key) || !["available", "pending", "matched", "suspended"].includes(status)) throw new StudentContractError();
    seen.add(key);
    const request_status = nullableString(item.request_status);
    if (request_status !== null && !["pending", "matched"].includes(request_status)) throw new StudentContractError();
    return { course_key: key, name: str(item.name ?? "", 255), code: str(item.code ?? key, 96), section: str(item.section ?? "", 100),
      term: str(item.term ?? "", 100), year: scalar(item.year), semester: scalar(item.semester), status: status as Course["status"],
      request_status: request_status as Course["request_status"], enrolled: bool(item.enrolled), eligible: bool(item.eligible), can_withdraw: bool(item.can_withdraw) };
  });
  const renewal = body.google_renewal && student?.login_provider === "google" ? object(body.google_renewal) : null;
  return { authenticated, csrf: str(body.csrf, 256), expires_at, server_time: body.server_time === undefined ? undefined : date(body.server_time), student, courses, api_base_url: apiAddress(body.api_base_url),
    ...(student?.login_provider === "google" && typeof body.renewal_receipt === "string" && /^[a-f0-9]{32}$/.test(body.renewal_receipt)
      ? {renewal_receipt:body.renewal_receipt} : {}),
    ...(body.google_login_enabled === true ? {google_login_enabled:true,
      ...(renewal && typeof renewal.request_id === "string" && /^[a-f0-9]{32}$/.test(renewal.request_id)
        ? {google_renewal:{request_id:renewal.request_id, expires_at:date(renewal.expires_at)}} : {}),
      google_classroom_enabled:body.google_classroom_enabled === true} : {}),
    navigation_scope: authenticated && typeof body.navigation_scope === "string" && /^[0-9a-f]{64}$/.test(body.navigation_scope) ? body.navigation_scope : undefined,
    message: body.message === undefined ? undefined : str(body.message, 1000) };
}
function scalar(value: unknown): number | string | undefined {
  if (value === null || value === undefined) return undefined;
  if (typeof value === "number" && Number.isFinite(value)) return value;
  return str(value, 100);
}
function identifier(value: unknown): string { const result = str(value, 256); if (!/^[A-Za-z0-9_-]+$/.test(result)) throw new StudentContractError(); return result; }
export function guidanceSummary(value: unknown): GuidanceSummary {
  const item = object(value);
  if (!Number.isSafeInteger(item.revision) || Number(item.revision) < 1) throw new StudentContractError();
  const updated_at = date(item.updated_at);
  const acknowledged_at = item.acknowledged_at === null ? null : date(item.acknowledged_at);
  if (acknowledged_at && Date.parse(acknowledged_at) < Date.parse(updated_at)) throw new StudentContractError();
  return {revision:Number(item.revision), updated_at, acknowledged_at};
}

function receipt(value: unknown): Receipt {
  const item = object(value), version = numeric(item.version);
  if (version === null || !Number.isSafeInteger(version) || version < 1) throw new StudentContractError();
  const policy = item.feedback_policy;
  if (policy != null && policy !== "score_only" && policy !== "details_allowed") throw new StudentContractError();
  const row: Receipt = { submission_id: identifier(item.submission_id), assignment_id: identifier(item.assignment_id), title: str(item.title), assignment_key: str(item.assignment_key),
    ...(item.title_context ? {title_context: str(item.title_context, 512)} : {}),
    feedback_policy: policy ?? undefined,
    ...(item.state === "graded" && (item.publication_wait === "manual" || item.publication_wait === "after_deadline")
      ? {publication_wait: item.publication_wait} : {}),
    ...(item.state === "infra_failed" && item.grading_interrupted === true ? {grading_interrupted: true} : {}),
    received_at: date(item.received_at), state: str(item.state, 80), code_version: str(item.code_version, 128), score: numeric(item.score), max_score: numeric(item.max_score),
    published_at: dateOrNull(item.published_at), version, previous_best_id: nullableString(item.previous_best_id), previous_best_score: numeric(item.previous_best_score),
    previous_best_max_score: numeric(item.previous_best_max_score), previous_best_at: dateOrNull(item.previous_best_at) };
  if (item.instructor_guidance != null && policy === "details_allowed" && submissionState(row).scored) {
    // Never put private message bodies in overview or home state.
    row.instructor_guidance = guidanceSummary(item.instructor_guidance);
  }
  if (item.previous_guidance_pending != null && policy !== "score_only") {
    const previous = object(item.previous_guidance_pending);
    const id = identifier(previous.submission_id);
    if (!/^bsub_[A-Za-z0-9_-]+$/.test(id) || id === row.submission_id ||
        !Number.isSafeInteger(previous.revision) || Number(previous.revision) < 1 ||
        !Number.isSafeInteger(previous.count) || Number(previous.count) < 1 || Number(previous.count) >= version) {
      throw new StudentContractError();
    }
    row.previous_guidance_pending = {count:Number(previous.count), submission_id:id, revision:Number(previous.revision)};
  }
  return row;
}

export function pendingGuidance(row?: Receipt): number {
  if (!row || row.feedback_policy === "score_only") return 0;
  return (row.instructor_guidance?.acknowledged_at === null ? 1 : 0) + (row.previous_guidance_pending?.count ?? 0);
}
// No solution text in course projections. A missing/malformed capability
// disables server drafts; only an explicit null means "allowed, no copy".
export function practiceDraftInfo(value: unknown): PracticeDraftInfo | null | undefined {
  if (value === null) return null;
  if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
  const {version, saved_at} = value as Record<string,unknown>;
  if (Object.keys(value).length !== 2 || typeof version !== "string" || !/^[a-f0-9]{32}$/.test(version) ||
      typeof saved_at !== "string" || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z$/.test(saved_at) ||
      !Number.isFinite(Date.parse(saved_at))) return undefined;
  return {version, saved_at};
}
function assignment(value: unknown): Assignment {
  const item = object(value);
  const policy = item.result_policy;
  const saved = policy === "immediate" && item.practice_zip === true ? practiceDraftInfo(item.practice_draft) : undefined;
  return {assignment_id: identifier(item.assignment_id), assignment_key: str(item.assignment_key), title: str(item.title),
    ...(item.report_enabled === true ? {report_enabled:true} : {}),
    ...(item.environment_package === "python-3.12" ? {
      environment_package: "python-3.12",
      ...(policy === "immediate" || policy === "score_only" || policy === "after_deadline" || policy === "manual"
        ? {result_policy:policy} : {}),
      ...(typeof item.max_score === "number" && Number.isFinite(item.max_score) && item.max_score > 0
        ? {max_score:item.max_score} : {}),
    } : {}),
    ...(item.environment_package === "python-3.12" && typeof item.web_submission_revision === "string" && /^[0-9a-f]{64}$/.test(item.web_submission_revision)
      ? {web_submission_revision:item.web_submission_revision,
         ...(saved !== undefined ? {practice_draft:saved} : {}),
         ...(item.web_restore_available === true && item.practice_zip === true ? {web_restore_available:true} : {})} : {}),
    ...(item.practice_zip === undefined ? {} : {practice_zip: bool(item.practice_zip)}),
    ...(item.has_submission === undefined ? {} : {has_submission: bool(item.has_submission)}),
    ...(item.title_context ? {title_context: str(item.title_context, 512)} : {}), opens_at: dateOrNull(item.opens_at), due_at: dateOrNull(item.due_at), accepted_at: dateOrNull(item.accepted_at)};
}
// The advertised release terms never determine whether an individual grade or
// its feedback can be displayed. That decision belongs to the published receipt.
export function gradingNotice(task: Assignment): string {
  // Test weights allow up to eight decimals. Suppress summation noise without
  // mutating the numeric value used in the assignment and submission records.
  const maximum = task.max_score?.toLocaleString("ko-KR", {maximumFractionDigits:8});
  const prefix = maximum ? maximum + "점 만점 · " : "";
  switch (task.result_policy) {
    case "immediate": return prefix + "채점이 끝나면 점수와 피드백을 볼 수 있습니다.";
    case "score_only": return prefix + "채점이 끝나면 점수만 공개됩니다.";
    case "after_deadline":
      return prefix + "마감 후 채점이 완료된 답안의 점수와 피드백이 공개됩니다. 마감이 연장되면 공개도 늦어집니다.";
    case "manual": return prefix + "교수자가 공개하면 결과를 확인할 수 있습니다.";
    default: return prefix + "결과 공개 방식은 교수자에게 확인하세요.";
  }
}
function latestByAssignment(overview: Record<string,unknown>) {
  const assignments = list(overview.assignments).map(assignment), latest = list(overview.latest).map(receipt);
  // Never let map insertion order decide which of two conflicting attempts is current.
  if (new Set(assignments.map(row => row.assignment_id)).size !== assignments.length ||
      new Set(latest.map(row => row.assignment_id)).size !== latest.length ||
      new Set(latest.map(row => row.submission_id)).size !== latest.length) throw new StudentContractError();
  return {assignments, latest};
}
export type RecordQuery = {kind:"assignments" | "history"; page:number; version?:string; assignment?:string};
export type RecordPage = RecordQuery & {
  version:string; total:number; server_time:string; assignments:Assignment[]; latest:Receipt[]; history:Receipt[];
};
export const recordPageSize = 20;
const recordVersion = /^[a-f0-9]{64}$/;

export function recordsPath(key:string, query:RecordQuery) {
  if (!["history", "assignments"].includes(query.kind) || !Number.isSafeInteger(query.page) || query.page < 1 ||
      query.page > 999999999 || (query.page > 1 && !query.version) ||
      (query.version !== undefined && !recordVersion.test(query.version)) ||
      (query.assignment !== undefined && query.kind !== "history")) throw new StudentContractError();
  const params = new URLSearchParams({kind:query.kind});
  if (query.assignment !== undefined) params.set("assignment", identifier(query.assignment));
  params.set("page", String(query.page));
  if (query.version) params.set("version", query.version);
  return coursePath(key) + "/records?" + params;
}

export function parseRecordPage(value:unknown, data:CourseData, query:RecordQuery): RecordPage {
  const body = object(unwrap(value));
  const key = data.course.course_key;
  recordsPath(key,query);
  const version = str(body.version,64), total = numeric(body.total);
  if (body.schema_version !== 1 || body.student_key !== data.student_key || body.course_key !== key ||
      !data.csrf || body.csrf !== data.csrf || body.kind !== query.kind || body.page !== query.page ||
      body.assignment_id !== (query.assignment ?? null) || body.page_size !== recordPageSize ||
      !recordVersion.test(version) || (query.version && query.version !== version) ||
      total === null || !Number.isSafeInteger(total) || query.page > Math.max(1,Math.ceil(total/recordPageSize)))
    throw new StudentContractError();
  const count = Math.min(recordPageSize, total - (query.page-1)*recordPageSize);
  if (list(body.history).length !== (query.kind === "history" ? count : 0) ||
      list(body.assignments).length !== (query.kind === "assignments" ? count : 0) ||
      list(body.latest).length > list(body.assignments).length) throw new StudentContractError();
  const {assignments,latest} = latestByAssignment(body);
  const history = list(body.history).map(receipt);
  const tasks = new Map(assignments.map(a => [a.assignment_id,a]));
  const submitted = new Set(latest.map(r => r.assignment_id));
  if (assignments.some(a => a.has_submission !== submitted.has(a.assignment_id)) ||
      latest.some(r => tasks.get(r.assignment_id)?.assignment_key !== r.assignment_key) ||
      new Set(history.map(r=>r.submission_id)).size !== history.length ||
      history.some(r => query.assignment !== undefined && query.assignment !== r.assignment_id))
    throw new StudentContractError();
  return {...query,version,total,assignments,latest,history,server_time:date(body.server_time)};
}

/** Valid feed, but a known section was not enrolled in our last bootstrap. */
export class EnrollmentRecheck extends StudentContractError {
  readonly keys: string[];
  constructor(keys: string[]) { super(); this.keys = keys; }
}

export function verifyEnrollmentRefresh(previous: Bootstrap, next: Bootstrap, required: string[] = []) {
  if (!previous.authenticated || !previous.student || !next.authenticated || !next.student ||
      next.student.student_key !== previous.student.student_key || !next.csrf || next.csrf !== previous.csrf ||
      next.navigation_scope !== previous.navigation_scope || next.student.login_provider !== previous.student.login_provider ||
      !next.server_time || remainingSeconds(next.expires_at, Date.parse(next.server_time)) <= 0 ||
      remainingSeconds(previous.expires_at, Date.parse(next.server_time)) <= 0 ||
      next.courses.some(course => course.enrolled && (!next.student?.verified || course.status !== "matched")) ||
      required.some(key => !next.student?.verified ||
        !next.courses.some(course => course.course_key === key && course.enrolled && course.status === "matched")))
    throw new StudentContractError();
}

export function parseLearningHome(value: unknown, expectedStudent: string, allowedCourses: string[], knownCourses: string[] = []): LearningHome {
  const body = object(unwrap(value)), seen = new Set<string>();
  if (body.student_key !== expectedStudent || body.schema_version !== 1) throw new StudentContractError();
  const items = list(body.courses);
  if (items.length > 20) throw new StudentContractError();
  const additions: string[] = [];
  const home = {student_key: str(body.student_key, 20), server_time: date(body.server_time), courses_truncated: bool(body.courses_truncated), courses: items.map(value => {
    const item = object(value), key = courseKey(item.course_key), overview = object(item.overview);
    if (seen.has(key)) throw new StudentContractError();
    if (!allowedCourses.includes(key)) {
      if (!knownCourses.includes(key)) throw new StudentContractError();
      additions.push(key);
    }
    seen.add(key);
    const {assignments, latest} = latestByAssignment(overview);
    if (assignments.length > 100 || latest.length > 100) throw new StudentContractError();
    return {course_key:key, overview:{assignments, latest, assignments_truncated:bool(overview.assignments_truncated), latest_truncated:bool(overview.latest_truncated), limit:numeric(overview.limit) ?? 100}};
  })};
  // Validate the *whole* response first. A duplicate or malformed row must
  // never be interpreted as a change in membership.
  if (additions.length) throw new EnrollmentRecheck(additions);
  return home;
}
export function parseCourse(value: unknown, expected: string, expectedStudent: string, expectedAssignment: string | null = null): CourseData {
  const body = object(unwrap(value)), raw = object(body.course), key = courseKey(raw.course_key);
  if (key !== courseKey(expected) || body.student_key !== expectedStudent) throw new StudentContractError();
  const overview = object(body.overview), links = object(body.links);
  if ((body.assignment_scope ?? null) !== expectedAssignment) throw new StudentContractError();
  if (expectedAssignment !== null && (body.gradebook != null || body.materials != null ||
      ["assignments", "latest", "history"].some(field => !Array.isArray(overview[field]) ||
        overview[field].some((row: unknown) => object(row).assignment_id !== expectedAssignment)))) throw new StudentContractError();
  const {assignments, latest} = latestByAssignment(overview);
  const history = list(overview.history).map(receipt);
  const opening = overview.reserved_opens_at === undefined ? undefined : date(overview.reserved_opens_at);
  // Never mix a pre-opening notice and learner records, including on stale links.
  if (opening !== undefined && (!expectedAssignment || assignments.length || latest.length || history.length ||
      overview.assignments_truncated || overview.latest_truncated || overview.history_truncated ||
      !/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?Z$/.test(opening))) throw new StudentContractError();
  // Anchors identify one receipt, and a version is unique within its assignment.
  if (new Set(history.map(row => row.submission_id)).size !== history.length ||
      new Set(history.map(row => row.assignment_id + ":" + row.version)).size !== history.length) throw new StudentContractError();
  return { assignment_scope: expectedAssignment, ...(opening ? {reservedOpensAt:opening} : {}),
    student_key: str(body.student_key, 20), gradebook: parseGradebook(body.gradebook), materials: body.materials == null ? undefined : parseMaterialCatalog(body.materials, key), course: { course_key: key, name: str(raw.name ?? ""), code: str(raw.code ?? key), section: str(raw.section ?? ""), year: scalar(raw.year), semester: scalar(raw.semester), term: str(raw.term ?? "") },
    overview: { assignments, latest, history, history_truncated: bool(overview.history_truncated), latest_truncated: bool(overview.latest_truncated), assignments_truncated: bool(overview.assignments_truncated), limit: numeric(overview.limit) ?? 100 },
    links: { assignments: courseLink(key, links.assignments, "assignments"), ...(links.materials ? { materials: courseLink(key, links.materials, "materials") } : {}), ...(links.exam_papers ? { exam_papers: courseLink(key, links.exam_papers, "exam-papers") } : {}) },
    csrf: str(body.csrf, 256), server_time: date(body.server_time), api_base_url: apiAddress(body.api_base_url) };
}
export function parseGradebook(value: unknown): Gradebook | null {
  if (value === undefined || value === null) return null;
  const item = object(value), seen = new Set<string>();
  if (!Number.isSafeInteger(item.version) || Number(item.version) < 1 || !Array.isArray(item.items) || !item.items.length || item.items.length > 100) throw new StudentContractError();
  return {publication_id: identifier(item.publication_id), title: str(item.title, 200), published_at: date(item.published_at), version: Number(item.version), items: item.items.map(raw => {
    const cell = object(raw), key = identifier(cell.key), label = str(cell.label, 200);
    if (!label.trim() || seen.has(key)) throw new StudentContractError();
    seen.add(key);
    const value = cell.value;
    if (value !== null && typeof value !== "string" && (typeof value !== "number" || !Number.isFinite(value))) throw new StudentContractError();
    return {key, label, value: typeof value === "string" ? str(value, 4000) : value as number | null};
  })};
}
export function parseClaim(value: unknown, expectedAssignment: string, expectedStudent: string): Claim {
  const body = object(unwrap(value)), item = object(body.claim), assignment_id = identifier(item.assignment_id);
  if (assignment_id !== expectedAssignment || body.student_key !== expectedStudent) throw new StudentContractError();
  return { code: str(item.code, 128), expires_at: date(item.expires_at), api_url: apiAddress(item.api_url), assignment_id, title: str(item.title) };
}
export const stages = ["제출 접수", "채점 대기", "채점 중", "채점 완료 · 공개 대기", "결과 공개"];
export function submissionState(row?: Pick<Receipt, "state" | "score" | "max_score" | "published_at" | "grading_interrupted" | "publication_wait">) {
  const unscored = { scored: false, tone: "info", stage: -1 };
  if (!row) return { ...unscored, label: "공식 제출 전", hint: "IDE에서 실습을 작성하고 공식 제출하세요." };
  if (row.state === "infra_failed" && row.grading_interrupted) return { ...unscored, tone: "error", label: "채점 중단 · 접수 유지",
    hint: "답안은 접수됐으며 0점으로 처리되지 않았습니다. 채점은 자동으로 재개되지 않습니다. 교수자에게 접수번호를 알려 같은 답안의 채점을 다시 시작할 수 있는지 문의하세요. 이후 ‘상태 새로고침’을 눌러 확인하세요." };
  const failed: Record<string, string> = { rejected: "제출 확인 필요", infra_failed: "서버 처리 오류", assessment_failed: "채점 설정 확인 필요", failed: "처리 오류" };
  if (failed[row.state]) return { ...unscored, tone: "error", label: failed[row.state], hint: "접수번호와 함께 교수자에게 확인을 요청하세요. 이전 점수는 이번 제출의 결과가 아닙니다." };
  const stage = ["received", "accepted"].includes(row.state) ? 0 : row.state === "queued" ? 1 : row.state === "running" ? 2 : -1;
  if (stage >= 0) {
    const detail = ["서버가 답안을 받아 채점을 준비하고 있습니다.", "채점 순서를 기다리고 있습니다.", "서버에서 답안을 채점하고 있습니다."][stage];
    return { ...unscored, stage, label: stages[stage], hint: detail + " 같은 답안을 다시 제출할 필요는 없습니다." };
  }
  if (row.state === "graded" || row.state === "result_pending") {
    const detail = row.publication_wait === "manual" ? "교수자가 공개하면 결과를 볼 수 있습니다." :
      row.publication_wait === "after_deadline" ? "과제 마감 후 결과가 공개됩니다. 마감이 연장되면 공개도 늦어집니다." :
      "결과가 공개되면 이 화면에서 확인할 수 있습니다.";
    return { ...unscored, stage: 3, label: stages[3], hint: detail + " 다시 제출할 필요는 없습니다." };
  }
  if (row.state === "published" && row.published_at && validScore(row.score, row.max_score)) return { scored: true, tone: row.score! < row.max_score! ? "warning" : "success", stage: 4,
    label: "결과 공개", hint: "IDE의 채점 결과에서 평가 항목과 수정 안내를 확인하세요." };
  return { ...unscored, label: "결과 확인 대기", hint: "공개된 채점 결과를 기다리고 있습니다. 점수가 확정되기 전에는 이전 결과로 대체하지 않습니다." };
}
export function validScore(score: number | null | undefined, maximum: number | null | undefined): boolean {
  return typeof score === "number" && Number.isFinite(score) && typeof maximum === "number" && Number.isFinite(maximum) && score >= 0 && maximum > 0 && score <= maximum;
}
export function scoreText(score: number | null | undefined, maximum: number | null | undefined): string {
  return validScore(score, maximum) ? `${score!.toLocaleString("ko-KR", { maximumFractionDigits: 20 })} / ${maximum!.toLocaleString("ko-KR", { maximumFractionDigits: 20 })}점` : "—";
}
export const timeText = portalTime;
export function courseMeta(course: Partial<Course>): string {
  return [courseTerm(course), sectionLabel(course.section)].filter(Boolean).join(" · ") || "학기·분반 정보 미등록";
}

// This is guidance only. Course access always requires the server's enrolled
// result. A roster hint alone must never open an assignment or disclose access.
export function enrollmentGuide(course: Course, verified: boolean, google = false) {
  if (course.enrolled && verified) return {step: "open", label: "수강 중",
    hint: "과제·자료와 공식 제출 현황을 확인하세요."};
  if (course.status === "suspended") return {step: "review", label: "수강 상태 확인 필요",
    hint: "이 수업을 아직 이용할 수 없습니다. 교수자에게 이 분반의 수강 중지 여부를 확인해 주세요."};
  if (google) return {step: "review", label: "수업 연결 확인 필요",
    hint: "교수자에게 등록된 Google 계정인지 확인하고 연결 상태를 다시 확인하세요."};
  if (course.status === "available" && !course.enrolled) return {step: "apply", label: "신청 가능",
    hint: "수업명과 분반을 확인한 뒤 신청하세요."};
  if (course.status === "pending" && !course.enrolled) {
    if (!course.eligible) return {step: "roster", label: "명단 확인 대기",
      hint: "이 분반 교수자에게 수강 명단에 학번이 있는지 확인을 요청하세요. 명단 반영 후 상태를 다시 확인하세요."};
    if (!verified) return {step: "activate", label: "계정 활성화 대기",
      hint: "교수자에게 본인 확인을 받고 개인별로 전달받은 활성화 코드를 입력하세요."};
  }
  return {step: "review", label: "연결 상태 확인 필요",
    hint: "이 수업을 아직 이용할 수 없습니다. 교수자에게 이 분반의 수강 상태 확인을 요청하세요."};
}

export function remainingSeconds(expires: string | null, now: number): number { return expires ? Math.max(0, Math.ceil((Date.parse(expires) - now) / 1000)) : 0; }
export class RequestVersion { private version = 0; next() { return ++this.version; } current(version: number) { return this.version === version; } }
