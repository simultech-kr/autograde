import {submissionState, type CourseData, type Receipt} from "./model.ts";

export type ScoreRow = {title_context?:string; assignment_id: string; title: string; assignment_key: string; due_at?:string|null; receipt?: Receipt; missingIsUnknown: boolean};

/** Bound to the already authenticated course projection; no student selector. */
export function scoreRows(overview: CourseData["overview"]): ScoreRow[] {
  const latest = new Map(overview.latest.map(row => [row.assignment_id, row]));
  const rows: ScoreRow[] = overview.assignments.map(assignment => ({
    title_context: assignment.title_context, assignment_id: assignment.assignment_id, title: assignment.title, assignment_key: assignment.assignment_key, due_at:assignment.due_at,
    receipt: latest.get(assignment.assignment_id), missingIsUnknown: !latest.has(assignment.assignment_id) && (assignment.has_submission ?? overview.latest_truncated),
  }));
  const seen = new Set(rows.map(row => row.assignment_id));
  for (const receipt of overview.latest) if (!seen.has(receipt.assignment_id)) {
    rows.push({assignment_id: receipt.assignment_id, title: receipt.title, assignment_key: receipt.assignment_key, receipt, missingIsUnknown: false});
    seen.add(receipt.assignment_id);
  }
  return rows;
}

export function scoreRowState(row: ScoreRow, now = Date.now()) {
  return row.missingIsUnknown ? {scored: false, tone: "info", stage: -1, label: "제출 기록 추가 확인 필요",
    hint: "조회 범위를 초과하여 제출 여부를 확정할 수 없습니다. IDE에서 해당 과제의 제출 이력을 확인하세요."} : !row.receipt && row.due_at && Date.parse(row.due_at) <= now
    ? {scored:false,tone:"warning",stage:-1,label:"미제출 · 마감됨",hint:"제출 마감이 지났습니다. 추가 제출이 필요한 경우 교수자에게 문의하세요."} : submissionState(row.receipt);
}

export function visibleCourseAssignments(overview: CourseData["overview"], filter: string, now: number) {
  const latest = new Map(overview.latest.map(receipt => [receipt.assignment_id, receipt]));
  return overview.assignments.map(assignment => {
    const receipt = latest.get(assignment.assignment_id);
    const missingIsUnknown = !receipt && (assignment.has_submission ?? overview.latest_truncated);
    const state = scoreRowState({...assignment, receipt, missingIsUnknown}, now);
    return {assignment, receipt, state, missingIsUnknown};
  }).filter(({assignment, receipt, state, missingIsUnknown}) => {
    switch (filter) {
      case "open": return !receipt && !missingIsUnknown && (!assignment.due_at || Date.parse(assignment.due_at) > now);
      case "pending": return state.stage >= 0 && state.stage <= 2;
      case "awaiting_publication": return state.stage === 3;
      case "attention": return state.tone === "warning" || state.tone === "error";
      case "completed": return state.scored;
      default: return true;
    }
  });
}
