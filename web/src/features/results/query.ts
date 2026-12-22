import {portalTime} from "../../lib/portalTime.ts";

export const statuses = ["all", "submitted", "unsubmitted", "pending", "completed", "awaiting_publication", "published", "attention"] as const;
export type Status = typeof statuses[number];
export const sorts = ["recent", "student", "assignment"] as const;
export type Sort = typeof sorts[number];
export type ResultsQuery = { assignment: string; caseFilter: string; student: string; status: Status; sort: Sort; page: number };
export const defaultQuery: ResultsQuery = { assignment: "", caseFilter: "", student: "", status: "all", sort: "recent", page: 1 };
export const statusNames: Record<Status, string> = {
  all: "전체 상태", submitted: "제출함", unsubmitted: "미제출", pending: "접수·채점 중", completed: "채점 완료 전체",
  awaiting_publication: "채점 완료 · 공개 대기", published: "결과 공개", attention: "확인 필요",
};
export const caseLabels = {
  failed: "실패", blocked: "미검사", resolved: "실패 → 통과", repeated: "연속 실패", regressed: "통과 → 실패",
};
export function caseSelection(value: string) {
  if (value === "precheck") return { kind: "precheck" as const, index: null, label: "실행 전 점검 실패", comparison: false };
  const match = /^([a-z]+):([1-9]|[1-4][0-9]|50)$/.exec(value);
  if (!match || !Object.hasOwn(caseLabels, match[1])) return null;
  const kind = match[1] as keyof typeof caseLabels;
  return { kind, index: Number(match[2]), label: caseLabels[kind], comparison: kind !== "failed" && kind !== "blocked" };
}
export function caseFilterValue(assignment: string, value: string) {
  return assignment && caseSelection(value) ? value : "";
}
export function parseQuery(params: URLSearchParams): ResultsQuery {
  const status = params.get("status"); const sort = params.get("sort");
  const page = Number(params.get("page") || "1");
  const assignment = (params.get("assignment_id") || "").slice(0, 200);
  return { assignment, caseFilter: caseFilterValue(assignment, params.get("case_filter") || ""),
    student: (params.get("student") || "").slice(0, 100),
    status: statuses.includes(status as Status) ? status as Status : "all",
    sort: sorts.includes(sort as Sort) ? sort as Sort : "recent",
    page: Number.isSafeInteger(page) && page > 0 && page <= 1000000 ? page : 1 };
}
export function pageURL(course: string, q: ResultsQuery) {
  const p = new URLSearchParams(); if (course) p.set("course_key", course);
  if (q.assignment) p.set("assignment_id", q.assignment);
  if (caseFilterValue(q.assignment, q.caseFilter)) p.set("case_filter", q.caseFilter);
  if (q.student) p.set("student", q.student);
  if (q.status !== "all") p.set("status", q.status);
  if (q.sort !== "recent") p.set("sort", q.sort);
  if (q.page > 1) p.set("page", String(q.page));
  return `/app${p.size ? `?${p}` : ""}`;
}
export function filterKey(q: ResultsQuery) { return JSON.stringify([q.assignment, q.caseFilter, q.student, q.status, q.sort]); }
export function pollDelay(failures: number, random = Math.random()) {
  return Math.min(60000, 5000 * 2 ** Math.min(failures, 4)) + Math.floor(Math.max(0, Math.min(1, random)) * 500);
}
export function formatTime(value: string | null) {
  return portalTime(value, "second");
}
