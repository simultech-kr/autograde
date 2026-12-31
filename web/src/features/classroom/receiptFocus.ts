import { submissionClassroomURL } from "../results/downloads.ts";
import type { ClassroomSnapshot, ClassroomStudent } from "../../lib/contracts/classroom.ts";

// A receipt is a one-shot navigation hint. Only the authenticated classroom
// can resolve it to a student. Never take a student key from the link.
export type Receipt = { course: string; assignment: string; id: string };
export type ClassroomFocus = null | "stale" | { student: string | null; receipt?: Receipt };

export function initialFocus(query: URLSearchParams, hash: string): ClassroomFocus {
  if (!hash) return null;
  const course = query.get("course_key") ?? "";
  const assignment = query.get("assignment_id") ?? "";
  const prefix = "#submission=";
  const id = hash.slice(prefix.length);
  if (!hash.startsWith(prefix) || query.size !== 2 || !submissionClassroomURL(course, assignment, id)) return "stale";
  return { student: null, receipt: { course, assignment, id } };
}

export function hasReceipt(student: ClassroomStudent, receipt: Receipt): boolean {
  const { submitted, latest } = student.submission;
  return submitted && latest?.delivery_mode === "bundle" && latest.submission_id === receipt.id;
}

export function snapshotFocus(focus: ClassroomFocus, snapshot: ClassroomSnapshot): ClassroomFocus {
  if (!focus || focus === "stale") return focus;
  const { receipt, student } = focus;
  if (!receipt) return snapshot.students.some(s => s.student_key === student) ? focus : null;
  if (receipt.course !== snapshot.course_key || receipt.assignment !== snapshot.selected_assignment_id ||
      !snapshot.assignments.some(a => a.assignment_id === receipt.assignment && a.delivery_mode === "bundle")) return "stale";
  const matches = snapshot.students.filter(s => hasReceipt(s, receipt));
  if (matches.length !== 1 || !matches[0].student_key) return "stale";
  if (student === null) return { receipt, student: matches[0].student_key };
  // A new receipt, an inactive enrollment or a changed owner invalidates a
  // linked dialog. It cannot re-open on subsequent events or reconnects.
  return matches[0].student_key === student ? focus : "stale";
}
