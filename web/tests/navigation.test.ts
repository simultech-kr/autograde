import test from "node:test";
import assert from "node:assert/strict";
import { assignmentResultsURL, courseNavigation, courseNavigationGroups, hasAccountPage, selectedCourse, selectionIssue, studentResultsURL } from "../src/features/navigation.ts";
import { parseBootstrap } from "../src/lib/contracts/instructor.ts";
import { sampleBootstrap } from "./fixtures.ts";

const course = sampleBootstrap.courses[0];

test("ambiguous instructor links do not fall back to the first course or an unfiltered list", () => {
  const issue = (query: string) => selectionIssue([course], new URLSearchParams(query), "classroom");
  const base = "course_key=come2201";
  assert.equal(issue(""), null);
  assert.equal(issue(base), null);
  assert.equal(issue(base + "&assignment_id=week_01-2"), null);
  const old = base + "&assignment_id=lab.1%3A2";
  assert.equal(issue(old), "assignment");
  assert.equal(selectionIssue([course], new URLSearchParams(old), "results"), null);
  for (const query of ["course_key=", "assignment_id=week1", "course_key=unknown", base + "&" + base])
    assert.equal(issue(query), "course");
  for (const task of ["", "week1&assignment_id=week2", "a%2Fb", "a%0A", "x".repeat(129)])
    assert.equal(issue(base + "&assignment_id=" + task), "assignment");
});

test("same-course assignment context follows only advertised results and classroom destinations", () => {
  const base = "/courses/come2201/instructor";
  const context = { course_key: course.course_key, assignment_id: "week_04-v2" };
  const room = { id: "classroom", label: "실습 교실", href: base + "/classroom" };
  const results = { id: "results", label: "결과", href: "/app?course_key=come2201" };
  const links = (items: typeof room[]) => ({ ...course, navigation: [{label: "수업", items}] });
  const scoped = links([room, results]);
  const fromResults = courseNavigationGroups(scoped, "results", true, undefined, context)[0].items;
  assert.deepEqual(fromResults.map(l => l.href), ["/app/classroom?course_key=come2201&assignment_id=week_04-v2", results.href]);
  for (const href of [results.href, base + "/submissions"]) {
    const next = courseNavigationGroups(links([room, {...results, href}]), "classroom", false, undefined, context);
    assert.equal(next[0].items[1].href, href + (href.includes("?") ? "&" : "?") + "assignment_id=week_04-v2");
  }
  for (const invalid of [{ ...context, course_key: "other" }, { ...context, assignment_id: "x&student=y" },
    { ...context, assignment_id: "x\n" }, { ...context, assignment_id: "x".repeat(129) }]) {
    assert.deepEqual(courseNavigationGroups(scoped, "results", true, undefined, invalid), courseNavigationGroups(scoped, "results", true));
  }
  const tasks = [{ label: "수업", items: [{ ...room, href: "/instructor?task=classroom" }] }];
  const other = courseNavigationGroups(links([results]), "results", true, tasks, context)[0].items[0];
  assert.equal(other.otherCourse, true);
  assert.equal(other.href, tasks[0].items[0].href);
  assert.deepEqual(courseNavigationGroups(course, "results", true, undefined, context), courseNavigationGroups(course, "results", true));
  const archived = { ...scoped, status: "archived" as const };
  assert.deepEqual(courseNavigationGroups(archived, "classroom", false, undefined, context), courseNavigationGroups(archived, "classroom"));
});

test("account actions depend on the authenticated menu, including for personal Basic users", () => {
  const group = (href: string) => [{label: "계정", items: [{id:"account", label:"내 계정", href}]}];
  assert.equal(hasAccountPage(undefined), false);
  assert.equal(hasAccountPage([]), false);
  assert.equal(hasAccountPage(group("/instructor/accounts")), false);
  assert.equal(hasAccountPage(group("/instructor/account")), true);
});

test("classroom recovery preserves the configured course results route and no other context", () => {
  const results = (href: string, key = "lab_01") => assignmentResultsURL({
    ...course, navigation: [{ label: "과제", items: [{ id: "results", label: "조회", href }] }]
  }, key);
  const next = `/app?course_key=${course.course_key}`;
  const legacy = `/courses/${course.course_key}/instructor/submissions`;
  assert.equal(results(next), next + "&assignment_id=lab_01");
  assert.equal(results(legacy), legacy + "?assignment_id=lab_01");
  assert.equal(results(next + "&student=1"), null);
  assert.equal(results("/app?course_key=unrelated"), null);
  assert.equal(results(legacy, "lab_01&student=1"), null);
  assert.equal(assignmentResultsURL(undefined, "lab_01"), null);
});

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
  assert.equal(links.length, 8);
  assert.deepEqual(links.filter(link => link.current).map(link => link.id), ["results"]);
  const base = `/courses/${scoped.course_key}/instructor`;
  assert.equal(links.find(link => link.id === "home")?.href, base);
  assert.equal(links.find(link => link.id === "assignments")?.href, `${base}/assignments`);
  assert.equal(links.find(link => link.id === "students")?.href, `${base}/students`);
  assert.equal(links.find(link => link.id === "registrations")?.href, `${base}/registrations`);
  assert.equal(links.find(link => link.id === "environments")?.href, `${base}/environments`);
  assert.equal(links.find(link => link.id === "settings")?.href, `${base}/settings`);
  assert.equal(links.find(link => link.id === "gradebook"), undefined);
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

test("fixed task order keeps unavailable tasks in the chooser without guessing a course link", () => {
  const tasks = [{label: "과제·평가", items: [
    {id: "assignments", label: "과제 관리", href: "/instructor?task=assignments"},
    {id: "reports", label: "실습 보고서", href: "/instructor?task=reports"},
    {id: "results", label: "제출·채점 현황", href: "/instructor?task=results"}
  ]}];
  const payload = {...sampleBootstrap, task_navigation: tasks};
  const {task_navigation: parsed} = parseBootstrap(payload);
  const before = courseNavigationGroups(undefined, "results", true, parsed)[0].items;
  assert.equal(before.some(item => item.current), false);
  assert.deepEqual(before.map(item => item.href), tasks[0].items.map(item => item.href));
  const after = courseNavigationGroups(course, "results", true, parsed)[0].items;
  assert.deepEqual(after.map(item => item.id), before.map(item => item.id));
  assert.equal(after[0].href, `/courses/${course.course_key}/instructor/assignments`);
  assert.equal(after[1].href, "/instructor?task=reports");
  assert.equal(after[1].otherCourse, true);
  assert.deepEqual(after.filter(item => item.current).map(item => item.id), ["results"]);
  for (const [id, href] of [
    ["results", "/instructor?task=home"], ["reports", "/instructor?task=reports&course_key=secret"],
    ["reports", "//invalid.test"], ["admin", "/instructor?task=admin"],
  ]) {
    assert.throws(() => parseBootstrap({...payload, task_navigation: [{label: "수업", items: [{id, label:"과제", href}]}]}));
  }
});
