// Match the instructor download routes. Reject unsafe segments instead
// of turning untrusted IDs into a different route with encoding or traversal.
const assignmentID = /^[A-Za-z0-9_-]+$/;
const submissionID = /^bsub_[A-Za-z0-9_-]+$/;
const courseID = /^[a-z0-9_-]{1,96}$/;
const matchesWhole = (pattern: RegExp, value: string) => pattern.exec(value)?.[0] === value;

export function submissionDownloadURL(course: string, submission: string | null): string | null {
  if (!matchesWhole(courseID, course) || !submission || !matchesWhole(submissionID, submission)) return null;
  return `/courses/${course}/instructor/submissions/${submission}/download.zip`;
}

function assignmentPath(course: string, assignment: string): string | null {
  if (!matchesWhole(courseID, course) || !matchesWhole(assignmentID, assignment)) return null;
  return `/courses/${course}/instructor/assignments/${assignment}`;
}

export function assignmentDownloadsURL(course: string, assignment: string): string | null {
  const path = assignmentPath(course, assignment);
  return path && `${path}/downloads`;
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
