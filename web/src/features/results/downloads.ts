import { caseSelection, isFailureReason } from "./query.ts";

// Match the instructor download routes. Reject unsafe segments instead
// of turning untrusted IDs into a different route with encoding or traversal.
const assignmentID = /^[A-Za-z0-9_-]+$/;
const submissionID = /^bsub_[A-Za-z0-9_-]+$/;
const courseID = /^[a-z0-9_-]{1,96}$/;
const matchesWhole = (pattern: RegExp, value: string) => pattern.exec(value)?.[0] === value;

export function interruptedSubmissionsURL(course: string): string | null {
  return matchesWhole(courseID, course) ? `/courses/${course}/instructor/submissions/interrupted` : null;
}

export function submissionDownloadURL(course: string, submission: string | null): string | null {
  if (!matchesWhole(courseID, course) || !submission || !matchesWhole(submissionID, submission)) return null;
  return `/courses/${course}/instructor/submissions/${submission}/download.zip`;
}

// The fragment is consumed once by the classroom tab. The destination checks
// access and matches its current receipt before opening any student record.
export function submissionClassroomURL(course: string, assignment: string, submission: string | null): string | null {
  if (!matchesWhole(courseID, course) || !matchesWhole(assignmentID, assignment) || assignment.length > 128 ||
      !submission || submission.length > 128 || !matchesWhole(submissionID, submission)) return null;
  return `/app/classroom?course_key=${course}&assignment_id=${assignment}#submission=${submission}`;
}

function assignmentPath(course: string, assignment: string): string | null {
  if (!matchesWhole(courseID, course) || !matchesWhole(assignmentID, assignment)) return null;
  return `/courses/${course}/instructor/assignments/${assignment}`;
}

export function assignmentDownloadsURL(course: string, assignment: string): string | null {
  const path = assignmentPath(course, assignment);
  return path && `${path}/downloads`;
}

// Follow-up is an assignment-wide read. Never forward the search or a student identifier.
export function guidanceFollowupURL(course: string, assignment: string): string | null {
  if (assignment.length > 128 || !assignmentPath(course, assignment)) return null;
  const params = new URLSearchParams({ assignment_id: assignment });
  return `/courses/${course}/instructor/submissions/guidance-followup?${params}`;
}

// The projected view must never carry a student search, filter, or other dashboard state.
export function caseTeachingURL(course: string, assignment: string, index: number): string | null {
  if (!Number.isSafeInteger(index) || index < 1 || index > 50) return null;
  const path = assignmentPath(course, assignment);
  return path && `${path}/teach/${index}`;
}

export function precheckTeachingURL(course: string, assignment: string): string | null {
  const path = assignmentPath(course, assignment);
  return path && `${path}/teach/precheck`;
}

// The review page re-evaluates the whole assignment. Never pass a roster,
// a student search, a dashboard snapshot or a return destination to it.
export function caseBatchGuidanceURL(course: string, assignment: string, filter: string): string | null {
  const selection = caseSelection(filter);
  if (!selection || selection.kind === "resolved" || isFailureReason(selection.kind) ||
      assignment.length > 128 || !assignmentPath(course, assignment)) return null;
  const params = new URLSearchParams({ assignment_id: assignment, case_filter: filter });
  return `/courses/${course}/instructor/submissions/guidance-batch?${params}`;
}
