import {submissionState, timeText, type Assignment, type CourseData, type Receipt} from "./model.ts";

export type ScoreRow = {title_context?:string; assignment_id: string; title: string; assignment_key: string; due_at?:string|null; receipt?: Receipt; missingIsUnknown: boolean; assignment?: Assignment};

/** Bound fast reads by server receipt time, including after a reload. */
export const activeGradingSeconds = 120;
export function scoreRefreshSeconds(now: number, row?: Receipt, receivedAt = row?.received_at) {
  if (!receivedAt) return 15;
  const age = now - Date.parse(receivedAt);
  if (!(age >= 0 && age < activeGradingSeconds * 1000)) return 15;
  // Do not extend the speculative window before the exact receipt appears.
  if (!row) return age < 60_000 ? 3 : 15;
  if (row.publication_wait) return 15;
  // Only active grader slots need one-second reads. Keep queued seats
  // on the existing three-second course timer across minute one.
  if (row.state === "running") return 1;
  if (["received", "accepted", "queued", "graded"].includes(row.state)) return 3;
  return row.state === "published" && !submissionState(row).scored ? 3 : 15;
}

/** A receipt alone proves a past submission, not a currently accessible assignment. */
export function scoreFollowUp(assignment: Assignment | undefined, receipt: Receipt, now: number) {
  if (!submissionState(receipt).scored) return null;
  if (receipt.score === receipt.max_score) return "complete";
  if (!assignment || assignment.assignment_id !== receipt.assignment_id || !Number.isFinite(now)) return "unavailable";
  if (assignment.due_at && Date.parse(assignment.due_at) <= now) return "closed";
  return assignmentOpen(assignment, now) ? "retry" : "unavailable";
}

/** A partial history may omit either reference. Never substitute a nearby result or an equal score. */
export function previousBest(row: Receipt, history: Receipt[]) {
  if (!row.previous_best_id || row.previous_best_id === row.submission_id) return;
  return history.find(prior => prior.submission_id === row.previous_best_id && prior.assignment_id === row.assignment_id &&
    prior.version < row.version && submissionState(prior).scored && prior.score === row.previous_best_score &&
    prior.max_score === row.previous_best_max_score &&
    (!row.previous_best_at || Date.parse(row.previous_best_at) === Date.parse(prior.received_at)));
}

/** Only the latest row carries the server's best. Rebuild it for an older receipt
 * only if every preceding version is present. Version order is the SQL order
 * of (received_at, receipt_order), including ties at the same instant. */
export function historicalComparison(row: Receipt, history: Receipt[]): Receipt | undefined {
  const earlier = history.filter(item => item.assignment_id === row.assignment_id && item.version < row.version)
    .sort((a, b) => a.version - b.version);
  if (earlier.length !== row.version - 1 ||
      earlier.some((item, index) => item.version !== index + 1 || item.submission_id === row.submission_id)) return;
  let best: Receipt | undefined;
  for (const item of earlier) {
    if (submissionState(item).scored && (!best || item.score! >= best.score!)) best = item;
  }
  return {...row, previous_best_id: best?.submission_id, previous_best_score: best?.score,
    previous_best_max_score: best?.max_score, previous_best_at: best?.received_at};
}

export function beforeHistoryWindow(overview: CourseData["overview"], receipt: Pick<Receipt, "assignment_id" | "received_at">) {
  const received = Date.parse(receipt.received_at);
  return overview.history_truncated && overview.history.length > 0 && overview.history.every(
    entry => entry.assignment_id === receipt.assignment_id && received < Date.parse(entry.received_at));
}

export function scoreChange(row: Receipt, history: Receipt[]) {
  if (row.version <= 1 || !submissionState(row).scored) return;
  const prior = history.find(item => item.assignment_id === row.assignment_id && item.version === row.version - 1);
  if (!prior || prior.submission_id === row.submission_id || !submissionState(prior).scored || prior.max_score !== row.max_score) return;
  // Report no more decimal places than the published operands (e.g. 7.2 − 7.1).
  const places = (value: number) => value.toLocaleString("ko-KR", {maximumFractionDigits: 20}).split(".")[1]?.length ?? 0;
  const precision = Math.max(places(row.score!), places(prior.score!));
  const delta = Number((row.score! - prior.score!).toFixed(precision));
  if (delta === 0 && row.score !== prior.score) return;
  return {version: prior.version, delta};
}

/** Only a later version of the same assignment can supersede the followed receipt. */
export function newerSubmission(data: CourseData, attempt?: Receipt | null) {
  if (!attempt || data.assignment_scope !== attempt.assignment_id) return;
  return data.overview.latest.find(item => item.assignment_id === attempt.assignment_id &&
    item.submission_id !== attempt.submission_id && item.version > attempt.version);
}

/** The server orders receipts by microsecond and insertion order. Date.parse loses both tie breakers. */
export function scoreRows(overview: CourseData["overview"]): ScoreRow[] {
  const remaining = new Map(overview.assignments.map(task => [task.assignment_id, task]));
  const rows: ScoreRow[] = overview.latest.map(receipt => {
    const assignment = remaining.get(receipt.assignment_id);
    remaining.delete(receipt.assignment_id);
    const {title, title_context, assignment_id, assignment_key} = assignment ?? receipt;
    return {assignment, title, title_context, assignment_id, assignment_key, due_at:assignment?.due_at,
      receipt, missingIsUnknown:false};
  });
  // Keep the server's deadline order for assignments outside the receipt window.
  for (const assignment of remaining.values()) {
    const {title, title_context, assignment_id, assignment_key, due_at} = assignment;
    rows.push({assignment, title, title_context, assignment_id, assignment_key, due_at,
      missingIsUnknown:assignment.has_submission ?? overview.latest_truncated});
  }
  return rows;
}

export function assignmentOpen(assignment: Assignment, now: number) {
  return Number.isFinite(now) && (!assignment.opens_at || Date.parse(assignment.opens_at) <= now) &&
    (!assignment.due_at || now < Date.parse(assignment.due_at));
}

// Only the authenticated course projection carries these grants. Python
// availability alone says nothing about either ZIP access or web submission.
export function submissionChannel(assignment?: Assignment) {
  if (assignment?.environment_package !== "python-3.12") return "ide";
  if (assignment.web_submission_revision) return assignment.practice_zip ? "browser" : "file";
  return assignment.practice_zip ? "zip" : "ide";
}

export function canStartAssignment(row: ScoreRow, now: number, stale = false) {
  return !stale && !row.receipt && !row.missingIsUnknown && row.assignment?.assignment_id === row.assignment_id &&
    !row.assignment.has_submission && assignmentOpen(row.assignment, now);
}

export function scoreRowState(row: ScoreRow, now = Date.now(), stale = false) {
  if (row.receipt) return submissionState(row.receipt);
  if (stale) return {scored:false,tone:"info",stage:-1,label:"최신 상태 확인 필요",
    hint:"상태를 새로고침해 제출 기록과 과제 일정을 확인하세요."};
  if (row.missingIsUnknown) return {scored: false, tone: "info", stage: -1, label: "제출 기록 추가 확인 필요",
    hint: "조회한 목록에 이 과제의 최신 접수 내역이 없습니다. 과제별 제출 기록을 확인하세요."};
  if (row.due_at && Date.parse(row.due_at) <= now)
    return {scored:false,tone:"warning",stage:-1,label:"미제출 · 마감됨",hint:"제출 마감이 지났습니다. 추가 제출이 필요한 경우 교수자에게 문의하세요."};
  if (row.assignment?.opens_at && Date.parse(row.assignment.opens_at) > now)
    return {scored:false,tone:"info",stage:-1,label:"공개 예정",hint:`${timeText(row.assignment.opens_at)} KST부터 실습을 시작할 수 있습니다.`};
  if (!canStartAssignment(row, now))
    return {scored:false,tone:"info",stage:-1,label:"과제 상태 확인 필요",hint:"상태를 새로고침해 과제와 제출 기록을 확인하세요."};
  const state = submissionState();
  switch (submissionChannel(row.assignment)) {
    case "browser": return {...state, hint:"‘브라우저에서 실습’으로 코드를 작성하고 예제를 실행한 뒤 공식 제출하세요. 예제 실행만으로는 점수가 등록되지 않습니다."};
    case "file": return {...state, hint:"‘웹에서 공식 제출’로 .py 파일을 제출하거나 IDE에서 공식 제출하세요."};
    case "zip": return {...state, hint:"연습 ZIP으로 실습할 수 있습니다. 저장한 main.py를 과제 폴더에 옮겨 IDE에서 공식 제출하세요."};
    case "ide": return state;
  }
}

export function visibleCourseAssignments(overview: CourseData["overview"], filter: string, now: number, submittingId: string | null = null, stale = false, pinned: readonly string[] = []) {
  const latest = new Map(overview.latest.map(receipt => [receipt.assignment_id, receipt]));
  return overview.assignments.map(assignment => {
    const receipt = latest.get(assignment.assignment_id);
    const missingIsUnknown = !receipt && (assignment.has_submission ?? overview.latest_truncated);
    const state = scoreRowState({...assignment, assignment, receipt, missingIsUnknown}, now, stale);
    return {assignment, receipt, state, missingIsUnknown};
  }).filter(({assignment, receipt, state, missingIsUnknown}) => {
    // A deadline tick or grade change must not abort a pending submission
    // or destroy an open report. Only pin rows in the current projection.
    if (assignment.assignment_id === submittingId || pinned.includes(assignment.assignment_id)) return true;
    switch (filter) {
      case "open": return !receipt && !missingIsUnknown && assignmentOpen(assignment, now);
      case "pending": return state.stage >= 0 && state.stage <= 2;
      case "awaiting_publication": return state.stage === 3;
      case "attention": return state.tone === "warning" || state.tone === "error";
      case "completed": return state.scored;
      default: return true;
    }
  });
}
// A reservation is a hint for the next read. Only a new course response can
// enable the assignment. Allow for second-precision server timestamps.
export function reservationDelay(opensAt: string, serverTime: string): number {
  return Math.min(15_000, Math.max(1_000, Date.parse(opensAt) - Date.parse(serverTime) + 200));
}

export function remainingOpeningTime(seconds: number): string {
  if (seconds <= 0) return "시작 확인 중";
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor(seconds / 3600) % 24;
  const minutes = Math.floor(seconds / 60) % 60;
  if (days) return hours ? `${days}일 ${hours}시간 남음` : `${days}일 남음`;
  if (hours) return minutes ? `${hours}시간 ${minutes}분 남음` : `${hours}시간 남음`;
  const rest = seconds % 60;
  return (minutes ? `${minutes}분 ` : "") + `${rest}초 남음`;
}
