export type NavigationGroup = { label: string; items: { id: string; label: string; href: string }[] };
export type Course = { course_key: string; name: string; code: string; section: string; year?: number; semester?: string; status: string; screen_share?: boolean; navigation?: NavigationGroup[] };
export type Metadata = { contract_version: "1"; request_id: string; server_time: string };
export type Bootstrap = Metadata & {
  principal: { id: string; display_name: string; mode: "shared" | "personal"; caption?: string };
  courses: Course[];
  csrf: string;
  session_scope?: string;
  session_remaining_seconds?: number;
  capabilities: string[];
  portal_navigation?: NavigationGroup[];
  task_navigation?: NavigationGroup[];
};
export type PreviousBest = { submission_id: string; received_at: string; score: number; max_score: number };
export type ResultRow = {
  row_key: string; student_key: string; student_name: string;
  semester_student_id?: number;
  assignment_id: string; assignment_key: string; release_id: string; title: string;
  assignment_ready: boolean; submission_id: string | null; received_at: string | null;
  state: string; status_label: string; score: number | null; max_score: number | null;
  previous_best: PreviousBest | null; submission_count: number;
  detail_url: string | null; attention: boolean;
  interrupted?: true;
  can_write_guidance?: true;
  instructor_guidance?: { revision: number; updated_at: string; acknowledged_at: string | null };
};
export type Assignment = {
  assignment_id: string; assignment_key: string; release_id: string; title: string;
  title_context?: string; ready: boolean; followup_unavailable?: boolean; students: number; submitted: number; unsubmitted: number | null;
};
export type Summary = {
  scope: "course" | "assignment"; active_students: number; submitted_students: number;
  submitted: number; unsubmitted: number; pending: number; completed: number;
  attention: number; submission_attempts: number;
};
export type FailureReason = "mismatch" | "runtime" | "timeout" | "overflow" | "unknown";
export type CaseInsightsData = {
  total: number; perfect: number; improved: number;
  precheck_failed?: number; precheck_language?: "python" | "c" | "cpp";
  cases: {
    index: number; evaluation: string; failed: number; passed: number; blocked: number;
    failure_reasons?: Record<FailureReason, number>;
    compared?: number; resolved?: number; repeated?: number; regressed?: number;
  }[];
};
export type GradingPhase = {
  count: number; oldest_seconds: number | null; delayed: number; unknown: number;
};
export type GradingActivity = {
  waiting: GradingPhase; running: GradingPhase; unconfirmed: number; finished_last_120s: number;
};
export type GradingProgress = {
  assignment_id: string; submitted: number; waiting: number; running: number;
  completed: number; awaiting_publication: number; oldest_pending_at: string | null;
  activity?: GradingActivity;
  interrupted?: { latest: number; earlier: number };
};
export type ProgressSnapshot = Metadata & {
  course_key: string; version: string; guidance_version?: string; grading_progress: GradingProgress;
};
export type Results = Metadata & {
  course_key: string; version: string; guidance_version?: string; page: number; page_size: number; total: number;
  summary: Summary; assignments: Assignment[]; rows: ResultRow[];
  case_insights?: CaseInsightsData;
  grading_progress?: GradingProgress;
};

export class ContractError extends Error {
  constructor() { super("서버 응답 형식이 일치하지 않습니다. 서버와 웹의 배포 버전을 확인해 주세요."); }
}
type ObjectValue = Record<string, unknown>;
function object(value: unknown): ObjectValue {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new ContractError();
  return value as ObjectValue;
}
function str(value: unknown): string { if (typeof value !== "string") throw new ContractError(); return value; }
function bool(value: unknown): boolean { if (typeof value !== "boolean") throw new ContractError(); return value; }
function number(value: unknown): number {
  if (typeof value !== "number" || !Number.isFinite(value) || value < 0) throw new ContractError();
  return value;
}
function count(value: unknown): number { const n = number(value); if (!Number.isSafeInteger(n)) throw new ContractError(); return n; }
function nullable<T>(value: unknown, parse: (v: unknown) => T): T | null { return value === null ? null : parse(value); }
function array<T>(value: unknown, parse: (v: unknown) => T): T[] {
  if (!Array.isArray(value)) throw new ContractError(); return value.map(parse);
}
function timestamp(value: unknown): string {
  const s = str(value); if (!/^\d{4}-\d\d-\d\dT/.test(s) || !Number.isFinite(Date.parse(s))) throw new ContractError(); return s;
}
export function courseKey(value: unknown): string {
  const s = str(value); if (!/^[a-z0-9_-]+$/.test(s)) throw new ContractError(); return s;
}
function metadata(value: ObjectValue): Metadata {
  if (value.contract_version !== "1") throw new ContractError();
  return { contract_version: "1", request_id: str(value.request_id), server_time: timestamp(value.server_time) };
}
function course(value: unknown): Course {
  const c = object(value);
  const key = courseKey(c.course_key);
  const year = c.year == null ? undefined : count(c.year);
  const semester = c.semester == null ? undefined : str(c.semester);
  if (year !== undefined && (year < 2000 || year > 2200) || semester !== undefined && !["1", "2", "summer", "winter"].includes(semester)) throw new ContractError();
  return { course_key: key, ...(year === undefined ? {} : {year}), ...(semester === undefined ? {} : {semester}), name: str(c.name), code: str(c.code), section: str(c.section), status: str(c.status),
    ...(c.screen_share === undefined ? {} : { screen_share: bool(c.screen_share) }),
    ...(c.navigation === undefined ? {} : { navigation: navigationGroups(c.navigation, key) }) };
}

function navigationGroups(value: unknown, key?: string, chooser = false): NavigationGroup[] {
  const seen = new Set<string>();
  const coursePaths = ["", "classroom", "assignments", "reports", "submissions", "semester-results", "gradebook", "rubrics", "content", "materials", "exam-papers", "students", "registrations", "environments", "extensions", "settings"];
  const allowed = new Set(key ? coursePaths.map(path => `/courses/${key}/instructor${path ? `/${path}` : ""}`)
    : ["/instructor", "/instructor/admin", "/instructor/operations", "/instructor/account", "/instructor/accounts", "/", "/student", "/app/student"]);
  if (key) allowed.add(`/app?${new URLSearchParams({course_key: key})}`);
  return array(value, entry => {
    const group = object(entry);
    return { label: str(group.label), items: array(group.items, entry => {
      const item = object(entry); const id = str(item.id); const href = str(item.href);
      const permitted = chooser
        ? href === "/instructor?task=" + id && id !== "submissions" &&
          (id === "home" || id === "results" || coursePaths.includes(id))
        : allowed.has(href);
      if (!/^[a-z][a-z-]*$/.test(id) || seen.has(id) || !permitted) throw new ContractError();
      seen.add(id);
      return { id, href, label: str(item.label) };
    }) };
  });
}
export function parseBootstrap(value: unknown): Bootstrap {
  const v = object(value); const p = object(v.principal);
  if (p.mode !== "shared" && p.mode !== "personal") throw new ContractError();
  const courses = array(v.courses, course);
  const scoped = v.session_scope !== undefined || v.session_remaining_seconds !== undefined;
  if (scoped && (p.mode !== "personal" || typeof v.session_scope !== "string" ||
      !/^[a-f0-9]{64}$/.test(v.session_scope) || typeof v.session_remaining_seconds !== "number" ||
      !Number.isSafeInteger(v.session_remaining_seconds) || v.session_remaining_seconds < 1 ||
      v.session_remaining_seconds > 28800)) throw new ContractError();
  if (new Set(courses.map(c => c.course_key)).size !== courses.length) throw new ContractError();
  return { ...metadata(v), principal: { id: str(p.id), display_name: str(p.display_name), mode: p.mode,
    ...(p.caption === undefined ? {} : {caption: str(p.caption)}) },
    csrf: str(v.csrf), courses, capabilities: array(v.capabilities, str),
    ...(scoped && {session_scope: str(v.session_scope), session_remaining_seconds: number(v.session_remaining_seconds)}),
    ...(v.portal_navigation === undefined ? {} : { portal_navigation: navigationGroups(v.portal_navigation) }),
    ...(v.task_navigation === undefined ? {} : { task_navigation: navigationGroups(v.task_navigation, undefined, true) }) };
}
function previousBest(value: unknown): PreviousBest {
  const v = object(value);
  const score = number(v.score); const maxScore = number(v.max_score);
  if (maxScore <= 0 || score > maxScore) throw new ContractError();
  return { submission_id: str(v.submission_id), received_at: timestamp(v.received_at), score, max_score: maxScore };
}
function detailURL(value: unknown, key: string): string | null {
  if (value === null) return null;
  const s = str(value);
  // Only navigate to this course's existing instructor pages, never a remote URL.
  if (!s.startsWith(`/courses/${key}/instructor/`) || /[\\\r\n]/.test(s) || /%2f|%5c|%2e/i.test(s)) throw new ContractError();
  if (s.split("?")[0].split("/").some(segment => segment === ".." || segment === ".")) throw new ContractError();
  return s;
}
function guidanceStatus(value: unknown): NonNullable<ResultRow["instructor_guidance"]> {
  const v = object(value);
  const revision = count(v.revision);
  if (!revision) throw new ContractError();
  // Remarks and author data belong only on the receipt detail page.
  return { revision, updated_at: timestamp(v.updated_at), acknowledged_at: nullable(v.acknowledged_at, timestamp) };
}
function row(value: unknown, key: string): ResultRow {
  const r = object(value);
  if (r.interrupted !== undefined && (!bool(r.interrupted) || r.state !== "infra_failed" || !r.submission_id ||
      r.score !== null || !r.attention)) throw new ContractError();
  const semesterStudentId = r.semester_student_id === undefined ? undefined : count(r.semester_student_id);
  if (semesterStudentId === 0) throw new ContractError();
  const score = nullable(r.score, number); const maxScore = nullable(r.max_score, number);
  if ((score === null) !== (maxScore === null)) throw new ContractError();
  if (score !== null && maxScore !== null && (maxScore <= 0 || score > maxScore)) throw new ContractError();
  return {
    row_key: str(r.row_key), student_key: str(r.student_key), student_name: str(r.student_name),
    ...(semesterStudentId === undefined ? {} : { semester_student_id: semesterStudentId }),
    assignment_id: str(r.assignment_id), assignment_key: str(r.assignment_key), release_id: str(r.release_id), title: str(r.title),
    assignment_ready: bool(r.assignment_ready), submission_id: nullable(r.submission_id, str), received_at: nullable(r.received_at, timestamp),
    state: str(r.state), status_label: str(r.status_label), score, max_score: maxScore,
    previous_best: nullable(r.previous_best, previousBest), submission_count: count(r.submission_count),
    detail_url: detailURL(r.detail_url, key), attention: bool(r.attention),
    ...(r.interrupted === true && { interrupted: true as const }),
    ...(r.can_write_guidance !== undefined && bool(r.can_write_guidance) && { can_write_guidance: true }),
    ...(r.instructor_guidance !== undefined && { instructor_guidance: guidanceStatus(r.instructor_guidance) }),
  };
}
function assignment(value: unknown): Assignment {
  const a = object(value);
  return { assignment_id: str(a.assignment_id), assignment_key: str(a.assignment_key), release_id: str(a.release_id),
    title: str(a.title), title_context: a.title_context === undefined ? undefined : str(a.title_context), ready: bool(a.ready),
    ...(a.followup_unavailable === undefined ? {} : { followup_unavailable: bool(a.followup_unavailable) }),
    students: count(a.students), submitted: count(a.submitted), unsubmitted: nullable(a.unsubmitted, count) };
}
function failureReasons(value: unknown, failed: number): Record<FailureReason, number> {
  const source = object(value);
  const counts = {
    mismatch: count(source.mismatch), runtime: count(source.runtime), timeout: count(source.timeout),
    overflow: count(source.overflow), unknown: count(source.unknown),
  };
  // Reasons partition only failures, never blocked tests or entire submissions.
  if (!failed || Object.keys(source).length !== Object.keys(counts).length ||
      Object.values(counts).reduce((sum, n) => sum + n, 0) !== failed) throw new ContractError();
  return counts;
}
function caseInsights(value: unknown, scope: string, enrolled: number): CaseInsightsData {
  const summary = object(value);
  const total = count(summary.total), perfect = count(summary.perfect), improved = count(summary.improved);
  if (scope !== "assignment" || total < 1 || total > enrolled || perfect > total || improved > perfect) throw new ContractError();
  if (!Array.isArray(summary.cases) || summary.cases.length < 1 || summary.cases.length > 50) throw new ContractError();
  const size = summary.cases.length;
  const indices = new Set<number>();
  // Older servers omit the entire comparison. A partial set would present
  // missing evidence as zero and hide learners from the comparison filters.
  const entries = summary.cases.map(object);
  const comparisons = entries.some(entry =>
    ["compared", "resolved", "repeated", "regressed"].some(key => Object.hasOwn(entry, key)));
  const cases = entries.map(entry => {
    const index = count(entry.index), evaluation = str(entry.evaluation);
    const failed = count(entry.failed), passed = count(entry.passed), blocked = count(entry.blocked);
    if (index < 1 || index > size || indices.has(index) || failed + passed + blocked !== total) throw new ContractError();
    indices.add(index);
    const base = { index, evaluation, failed, passed, blocked,
      ...(entry.failure_reasons === undefined ? {} : { failure_reasons: failureReasons(entry.failure_reasons, failed) }) };
    if (!comparisons) return base;
    const compared = count(entry.compared), resolved = count(entry.resolved);
    const repeated = count(entry.repeated), regressed = count(entry.regressed);
    // The fourth transition is pass → pass. Both attempts must have run.
    const stillOrNowFailed = repeated + regressed;
    const nowPassed = compared - stillOrNowFailed;
    if (compared > passed + failed || stillOrNowFailed > failed || nowPassed < resolved || nowPassed > passed) {
      throw new ContractError();
    }
    return { ...base, compared, resolved, repeated, regressed };
  });
  const result: CaseInsightsData = { total, perfect, improved, cases };
  if (summary.precheck_failed !== undefined || summary.precheck_language !== undefined) {
    const failed = count(summary.precheck_failed), language = summary.precheck_language;
    // This is a subset of every blocked count, never another set of test failures.
    if (!failed || failed > total - perfect || cases.some(item => failed > item.blocked)
      || (language !== "python" && language !== "c" && language !== "cpp")) throw new ContractError();
    if (language !== "python" && cases.some(item => item.failure_reasons)) throw new ContractError();
    result.precheck_failed = failed;
    result.precheck_language = language;
  }
  return result;
}
function gradingPhase(input: unknown, latest: number): GradingPhase {
  const p = object(input);
  const total = count(p.count), delayed = count(p.delayed), unknown = count(p.unknown);
  const oldest = nullable(p.oldest_seconds, count);
  if (total < latest || unknown > total || delayed > total - unknown ||
      (oldest === null) !== (total === unknown) || (delayed > 0) !== (oldest !== null && oldest >= 120))
    throw new ContractError();
  return { count: total, delayed, unknown, oldest_seconds: oldest };
}
function gradingActivity(input: unknown, latestWaiting: number, latestRunning: number): GradingActivity {
  const a = object(input);
  const waiting = gradingPhase(a.waiting, latestWaiting), running = gradingPhase(a.running, latestRunning);
  const unconfirmed = count(a.unconfirmed);
  if (unconfirmed > waiting.count || !(waiting.count + running.count)) throw new ContractError();
  return { waiting, running, unconfirmed, finished_last_120s: count(a.finished_last_120s) };
}
function gradingProgress(input: unknown): GradingProgress {
  const p = object(input);
  const submitted = count(p.submitted), waiting = count(p.waiting), running = count(p.running);
  const completed = count(p.completed), awaiting_publication = count(p.awaiting_publication);
  const oldest_pending_at = nullable(p.oldest_pending_at, timestamp);
  if (waiting + running + completed > submitted || awaiting_publication > completed ||
      Boolean(waiting + running) !== Boolean(oldest_pending_at)) throw new ContractError();
  let interrupted;
  if (p.interrupted !== undefined) {
    const i = object(p.interrupted);
    const latest = count(i.latest), earlier = count(i.earlier);
    if (!submitted || !(latest || earlier) || latest > submitted - waiting - running - completed) throw new ContractError();
    interrupted = { latest, earlier };
  }
  return { assignment_id: str(p.assignment_id), submitted, waiting, running, completed, awaiting_publication, oldest_pending_at,
    ...(interrupted && { interrupted }),
    ...(p.activity === undefined ? {} : { activity: gradingActivity(p.activity, waiting, running) }) };
}
function guidanceVersion(value: unknown) {
  if (value === undefined) return {};
  const guidance_version = str(value);
  if (!/^[a-f0-9]{64}$/.test(guidance_version)) throw new ContractError();
  return { guidance_version };
}
export function parseProgress(value: unknown): ProgressSnapshot {
  const v = object(value), version = str(v.version);
  if (!/^[a-f0-9]{64}$/.test(version)) throw new ContractError();
  return { ...metadata(v), version, ...guidanceVersion(v.guidance_version),
    course_key: courseKey(v.course_key), grading_progress: gradingProgress(v.grading_progress) };
}
export function parseResults(value: unknown): Results {
  const v = object(value); const key = courseKey(v.course_key); const s = object(v.summary);
  if (s.scope !== "course" && s.scope !== "assignment") throw new ContractError();
  const version = str(v.version); if (!/^[a-f0-9]{64}$/.test(version)) throw new ContractError();
  const page = count(v.page); const pageSize = count(v.page_size);
  if (page < 1 || pageSize < 1 || pageSize > 100) throw new ContractError();
  const rows = array(v.rows, r => row(r, key));
  if (rows.length > pageSize || new Set(rows.map(r => r.row_key)).size !== rows.length) throw new ContractError();
  const enrolled = count(s.active_students);
  const progress = v.grading_progress === undefined ? undefined : gradingProgress(v.grading_progress);
  if (rows.filter(r => r.interrupted).length > (progress?.interrupted?.latest ?? 0) ||
      (progress?.interrupted && progress.interrupted.earlier > count(s.submission_attempts) - progress.submitted))
    throw new ContractError();
  if (progress && (Boolean(progress.assignment_id) !== (s.scope === "assignment") ||
      progress.submitted !== s.submitted || progress.completed !== s.completed ||
      progress.waiting + progress.running !== s.pending)) throw new ContractError();
  return { ...metadata(v), course_key: key, version, ...guidanceVersion(v.guidance_version), page, page_size: pageSize, total: count(v.total),
    ...(progress && { grading_progress: progress }),
    ...(v.case_insights === undefined ? {} : { case_insights: caseInsights(v.case_insights, s.scope, enrolled) }),
    summary: { scope: s.scope, active_students: enrolled, submitted_students: count(s.submitted_students),
      submitted: count(s.submitted), unsubmitted: count(s.unsubmitted), pending: count(s.pending), completed: count(s.completed),
      attention: count(s.attention), submission_attempts: count(s.submission_attempts) },
    assignments: array(v.assignments, assignment), rows };
}
