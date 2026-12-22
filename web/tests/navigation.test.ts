import test from "node:test";
import assert from "node:assert/strict";
import { courseNavigation, courseNavigationGroups, selectedCourse, studentResultsURL } from "../src/features/navigation.ts";
import { parseBootstrap } from "../src/lib/contracts/instructor.ts";
import { sampleBootstrap } from "./fixtures.ts";

const course = sampleBootstrap.courses[0];

test("report catalog stays scoped and is shared by the results and classroom menus", () => {
  const href = `/courses/${course.course_key}/instructor/reports`;
  const payload = (target:string) => ({...sampleBootstrap, courses: [{...course, navigation: [
    {label: "과제·평가", items: [{id:"reports", label:"실습 보고서", href:target}]}
  ]}]});
  const scoped = parseBootstrap(payload(href)).courses[0];
  for (const section of ["results", "classroom"] as const) {
    assert.deepEqual(courseNavigationGroups(scoped, section, true)[0].items,
      [{id:"reports", label:"실습 보고서", href, current:false}]);
    assert.ok(!courseNavigation(course, section, true).some(item => item.id === "reports"));
  }
  assert.throws(() => parseBootstrap(payload("/courses/other/instructor/reports")));
  assert.throws(() => parseBootstrap(payload(href + "/123")));
});

test("semester results stay in the authorized course and require the advertised menu", () => {
  const href = `/courses/${course.course_key}/instructor/semester-results`;
  const item = { id: "semester-results", label: "학기 과제 정산", href };
  const payload = (target: string) => ({ ...sampleBootstrap, courses: [{...course, navigation: [
    {label: "과제·평가", items: [{...item, href: target}]}
  ]}] });
  const allowed = parseBootstrap(payload(href)).courses[0];
  const groups = courseNavigationGroups(allowed, "results", true);
  assert.deepEqual(groups[0].items[0], {...item, current: false});
  assert.equal(studentResultsURL(allowed), href + "?view=students");
  assert.equal(studentResultsURL(undefined), null);
  assert.equal(studentResultsURL(course), null);
  assert.equal(studentResultsURL({ ...allowed, status: "archived" }), null);
  assert.equal(studentResultsURL({ ...allowed, course_key: "other" }), null);
  assert.equal(studentResultsURL(parseBootstrap(payload("/courses/come2201/instructor/assignments")).courses[0]), null);
  assert.throws(() => parseBootstrap(payload("/courses/other/instructor/semester-results")));
  assert.equal(courseNavigation(course, "results").some(link => link.id === item.id), false);
});

test("course navigation requires a selected course from the current authenticated list", () => {
  assert.equal(selectedCourse(undefined, course.course_key), undefined);
  assert.equal(selectedCourse([], course.course_key), undefined);
  assert.equal(selectedCourse([course], "another-course"), undefined);
  assert.equal(selectedCourse([course], course.course_key), course);
  assert.deepEqual(courseNavigation(selectedCourse([], course.course_key), "results", true), []);
});

test("invalid course segments cannot construct portal links even if repeated in a response", () => {
  for (const key of ["", ".", "..", "../other", "//remote.test", "https://remote.test", "a/b", "a\\b", "a%2fb", "a?course_key=b", "a#b", "a\n", "a\r", "a\0", "a".repeat(97)]) {
    const value = { ...course, course_key: key };
    assert.equal(selectedCourse([value], key), undefined, key);
    assert.deepEqual(courseNavigation(value, "results", true), [], key);
  }
});

test("every course link keeps the selected scope and current result page is identified once", () => {
  const scoped = { ...course, course_key: "come2201-2026_02" };
  const links = courseNavigation(scoped, "results", true);
  assert.equal(links.length, 9);
  assert.deepEqual(links.filter(link => link.current).map(link => link.id), ["results"]);
  const base = `/courses/${scoped.course_key}/instructor`;
  assert.equal(links.find(link => link.id === "home")?.href, base);
  assert.equal(links.find(link => link.id === "assignments")?.href, `${base}/assignments`);
  assert.equal(links.find(link => link.id === "students")?.href, `${base}/students`);
  assert.equal(links.find(link => link.id === "registrations")?.href, `${base}/registrations`);
  assert.equal(links.find(link => link.id === "environments")?.href, `${base}/environments`);
  assert.equal(links.find(link => link.id === "settings")?.href, `${base}/settings`);
  assert.equal(links.find(link => link.id === "gradebook")?.href, `${base}/gradebook`);
  assert.equal(links.find(link => link.id === "results")?.href, `/app?course_key=${scoped.course_key}`);
  assert.equal(links.find(link => link.id === "classroom")?.href, `/app/classroom?course_key=${scoped.course_key}`);
  assert.ok(!links.some(link => ["content", "materials", "extensions", "rubrics"].includes(link.id)));
});

test("classroom keeps an existing Python results fallback when Next results are not enabled", () => {
  const links = courseNavigation(course, "classroom");
  assert.deepEqual(links.filter(link => link.current).map(link => link.id), ["classroom"]);
  assert.equal(links.find(link => link.id === "results")?.href, `/courses/${course.course_key}/instructor/submissions`);
});

test("server navigation retains optional modules, order, labels and capability omissions", () => {
  const scoped = { ...course, navigation: [
    { label: "수업", items: [{ id: "home", label: "수업 개요", href: `/courses/${course.course_key}/instructor` }] },
    { label: "학습자료", items: [{ id: "materials", label: "학생별 자료 배포", href: `/courses/${course.course_key}/instructor/materials` }] },
  ] };
  const groups = courseNavigationGroups(scoped, "classroom");
  assert.deepEqual(groups.map(group => group.label), ["수업", "학습자료"]);
  assert.deepEqual(groups.flatMap(group => group.items.map(item => item.id)), ["home", "materials"]);
  assert.equal(groups[1].items[0].href, `/courses/${course.course_key}/instructor/materials`);
  assert.deepEqual(courseNavigation({ ...scoped, navigation: [] }, "results"), []);
});


test("course options identify older courses even without term or section data", async () => {
  const {courseLocationLabels} = await import("../src/lib/courseLabel.ts");
  const legacy = {...course, section: "", code: "cs", name: "공통 실습"};
  const rows = [{...legacy, course_key: "legacy-a"}, {...legacy, course_key: "legacy-b"}, {...legacy, code: "it", course_key: "third"}];
  assert.deepEqual([...courseLocationLabels(rows).values()], ["공통 실습 · cs · legacy-a", "공통 실습 · cs · legacy-b", "공통 실습 · it"]);
});
