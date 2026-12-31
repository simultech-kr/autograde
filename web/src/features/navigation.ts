import type { Course, NavigationGroup } from "../lib/contracts/instructor.ts";

export type InstructorSection = "results" | "classroom";
export type AssignmentContext = { course_key: string; assignment_id: string };
export type NavigationItem = { id: string; label: string; href: string; current: boolean; otherCourse?: boolean };
export type NavigationSection = { label: string; items: NavigationItem[] };

export function hasAccountPage(groups?: NavigationGroup[]): boolean {
  return groups?.some(group => group.items.some(item =>
    item.id === "account" && item.href === "/instructor/account")) ?? false;
}

function validCourseKey(value: string): boolean {
  return value.length > 0 && value.length <= 96 && !/[^a-z0-9_-]/.test(value);
}

function validAssignment(value: string): boolean {
  return value.length > 0 && value.length <= 128 && !/[^A-Za-z0-9_-]/.test(value);
}

// Opening a portal without parameters is intentional. Ambiguous deep links
// must never silently select the first class or a different assignment.
export function selectionIssue(courses: readonly Course[], params: URLSearchParams, section: InstructorSection): "course" | "assignment" | null {
  const keys = params.getAll("course_key"), tasks = params.getAll("assignment_id");
  if ((keys.length || tasks.length) && (keys.length !== 1 || !selectedCourse(courses, keys[0]))) return "course";
  // Results can include imported release identifiers outside the narrower
  // classroom API alphabet. Do not forward those identifiers to the room.
  if (tasks.length && (tasks.length !== 1 || !tasks[0] || tasks[0].length > 128 ||
      (section === "classroom" ? !validAssignment(tasks[0]) : /[^A-Za-z0-9._:~-]/.test(tasks[0])))) return "assignment";
  return null;
}

// URL parameters alone never select a course in the portal shell. Only a
// course in the current authenticated bootstrap may supply navigation context.
export function selectedCourse(courses: readonly Course[] | undefined, key: string): Course | undefined {
  return validCourseKey(key) ? courses?.find(course => course.course_key === key) : undefined;
}

// Keep the course's configured results screen. Do not forward receipt, student
// or arbitrary return parameters from the original tab.
export function assignmentResultsURL(course: Course | undefined, assignment: string): string | null {
  if (!course || !validCourseKey(course.course_key) || !validAssignment(assignment)) return null;
  const href = course.navigation?.flatMap(group => group.items).find(item => item.id === "results")?.href;
  if (href === `/app?course_key=${course.course_key}`) return `${href}&assignment_id=${assignment}`;
  if (href === `/courses/${course.course_key}/instructor/submissions`) return `${href}?assignment_id=${assignment}`;
  return null;
}

// Only a matching entry from the authenticated menu enables cross-assignment review.
export function studentResultsURL(course: Course | undefined): string | null {
  if (!course || course.status === "archived" || !validCourseKey(course.course_key)) return null;
  const path = `/courses/${course.course_key}/instructor/semester-results`;
  const permitted = course.navigation?.some(group => group.items.some(item =>
    item.id === "semester-results" && item.href === path));
  return permitted ? `${path}?view=students` : null;
}

export function courseNavigation(
  course: Course | undefined,
  section: InstructorSection | undefined,
  resultsEnabled = false,
): NavigationItem[] {
  if (!course || !validCourseKey(course.course_key)) return [];
  const base = `/courses/${course.course_key}/instructor`;
  const query = `?${new URLSearchParams({ course_key: course.course_key })}`;
  if (course.navigation) return course.navigation.flatMap(group => group.items.map(item => ({
    ...item, current: item.id === section,
    href: item.id === "results" && resultsEnabled ? `/app${query}` : item.id === "classroom" ? `/app/classroom${query}` : item.href,
  })));
  return [
    { id: "home", label: "수업 개요", href: base, current: false },
    { id: "assignments", label: "과제 관리", href: `${base}/assignments`, current: false },
    { id: "students", label: "수강생 관리", href: `${base}/students`, current: false },
    { id: "registrations", label: "명단·본인 확인", href: `${base}/registrations`, current: false },
    { id: "environments", label: "실습 환경", href: `${base}/environments`, current: false },
    // Classroom may be enabled while Next results are disabled. The Python
    // results page remains the authorized fallback in that configuration.
    { id: "results", label: "제출·채점 현황", href: resultsEnabled ? `/app${query}` : `${base}/submissions`, current: section === "results" },
    // Only the server's course navigation can grant gradebook visibility.
    { id: "classroom", label: "실습 교실", href: `/app/classroom${query}`, current: section === "classroom" },
    { id: "settings", label: "수업 설정", href: `${base}/settings`, current: false },
  ];
}

export function courseNavigationGroups(course: Course | undefined, section: InstructorSection | undefined, resultsEnabled = false,
                                       tasks?: NavigationGroup[], assignment?: AssignmentContext): NavigationSection[] {
  const links = courseNavigation(course, section, resultsEnabled);
  // Only a confirmed selection can follow a direct link within the same class.
  // Leave the global chooser, other classes and unrelated tasks untouched.
  if (course?.navigation && course.status === "active" && assignment?.course_key === course.course_key) {
    const id = assignment.assignment_id;
    const results = links.find(link => link.id === "results");
    const classroom = links.find(link => link.id === "classroom");
    if (section === "classroom" && results) results.href = assignmentResultsURL(course, id) ?? results.href;
    if (section === "results" && classroom && validAssignment(id))
      classroom.href += `&assignment_id=${id}`;
  }
  if (tasks) {
    // Stable order across courses. A task available only elsewhere must go
    // through the server chooser, never a guessed current-course endpoint.
    const direct = new Map(links.map(link => [link.id, link]));
    return tasks.map(group => ({label: group.label, items: group.items.map(item =>
      direct.get(item.id) ?? {...item, current: false, otherCourse: !!course})})).filter(group => group.items.length);
  }
  if (course?.navigation) return course.navigation.map(group => ({ label: group.label,
    items: group.items.map(item => links.find(link => link.id === item.id)).filter((item): item is NavigationItem => !!item),
  })).filter(group => group.items.length > 0);
  // Compatibility with a server awaiting deployment. Optional modules are not
  // guessed; the authenticated navigation contract is authoritative when present.
  return [
    { label: "수업", ids: ["home", "classroom"] },
    { label: "과제·평가", ids: ["assignments", "results", "gradebook"] },
    { label: "수강생", ids: ["students", "registrations"] },
    { label: "설정", ids: ["environments", "settings"] },
  ].map(group => ({ label: group.label, items: group.ids.map(id => links.find(link => link.id === id)).filter((item): item is NavigationItem => !!item) }))
    .filter(group => group.items.length > 0);
}
