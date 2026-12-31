import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";
import type { ResultRow } from "../src/lib/contracts/instructor.ts";
import { assignmentDownloadsURL, caseBatchGuidanceURL, caseTeachingURL, guidanceFollowupURL, precheckTeachingURL, submissionClassroomURL, submissionDownloadURL } from "../src/features/results/downloads.ts";
import { assignmentLabel, assignmentLabels, assignmentTitle } from "../src/features/results/assignmentLabels.ts";
import { defaultQuery, reviewSuffix } from "../src/features/results/query.ts";
import { sampleBootstrap, sampleResults } from "./fixtures.ts";

// Node's native TypeScript runner does not transform JSX or CSS modules. Load
// only these repository presentation modules in memory; no app, network,
// browser globals, generated files, or new test dependency is needed.
const sourceRoot = fileURLToPath(new URL("../src/", import.meta.url));
const allowed = ["features/results/ResultsView.tsx", "components/InstructorUI.tsx", "components/PortalLocation.tsx", "lib/courseLabel.ts", "lib/portalTime.ts", "features/results/query.ts", "features/results/downloads.ts", "features/navigation.ts", "features/results/assignmentLabels.ts"]
  .concat("components/MaintenanceNotice.tsx").map(file => resolve(sourceRoot, file));
const require = createRequire(import.meta.url);
const cache = new Map<string, { exports: unknown }>();
function load(file: string): unknown {
  assert.ok(allowed.includes(file), `Unexpected presentation dependency: ${file}`);
  if (cache.has(file)) return cache.get(file)!.exports;
  const module = { exports: {} };
  cache.set(file, module);
  const compiled = ts.transpileModule(readFileSync(file, "utf8"), {
    fileName: file,
    compilerOptions: { jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true },
  }).outputText;
  const localRequire = (name: string): unknown => {
    if (name.endsWith(".module.css")) return { __esModule: true, default: new Proxy({}, { get: (_target, key) => String(key) }) };
    if (name.startsWith(".")) {
      const target = allowed.find(candidate => candidate === resolve(dirname(file), name) || candidate === resolve(dirname(file), `${name}.ts`) || candidate === resolve(dirname(file), `${name}.tsx`));
      assert.ok(target, `Unexpected local dependency: ${name}`);
      return load(target);
    }
    assert.ok(name === "react/jsx-runtime" || name === "react");
    return require(name);
  };
  new Function("require", "module", "exports", compiled)(localRequire, module, module.exports);
  return module.exports;
}
const { AssignmentDownloadsLink, ResultsTable, ResultsOverview, SummaryCards, resultPresentation, refreshPresentation } = load(allowed[0]) as typeof import("../src/features/results/ResultsView");
const { AppShell, PageHeading } = load(allowed[1]) as typeof import("../src/components/InstructorUI");
const row = (patch: Partial<ResultRow> = {}): ResultRow => ({ ...sampleResults.rows[0], ...patch });
const render = (value: ResultRow) => renderToStaticMarkup(createElement(ResultsTable, { rows: [value] }));
const renderCourse = (value: ResultRow, courseKey = sampleResults.course_key) =>
  renderToStaticMarkup(createElement(ResultsTable, { rows: [value], courseKey }));

test("review and feedback retain only the same course list filters and displayed receipt", () => {
  const detail = "/courses/come2201/instructor/submissions/bsub_current";
  const published = row({ assignment_id: "observer", assignment_ready: true, state: "published",
    score: 70, max_score: 100, submission_id: "bsub_current", detail_url: detail, can_write_guidance: true });
  const query = { ...defaultQuery, assignment: "observer", caseFilter: "failed:3", status: "published" as const,
    sort: "assignment" as const, page: 8 };
  const renderRow = (student: string, courseKey = "come2201") => renderToStaticMarkup(createElement(ResultsTable, {
    rows: [published], courseKey, caseIndex: 3, query: { ...query, student },
  })).replaceAll("&amp;", "&");
  const target = detail + "?assignment_id=observer&case_filter=failed%3A3&status=published&sort=assignment";
  for (const student of ["", "private student code"]) {
    const html = renderRow(student);
    for (const anchor of ["#review-case-3", "#submission-guidance"]) {
      assert.ok(html.includes('href="' + target + (student ? "" : "&page=8") + anchor + '"'));
    }
    assert.ok(html.includes('href="' + detail + '/download.zip"'));
    assert.doesNotMatch(html, /student=|private/);
  }
  assert.ok(!renderRow("", "other").includes(detail));
  for (const malformed of [detail + "?student=private", detail + "/guidance", detail + "_another"]) {
    const html = renderToStaticMarkup(createElement(ResultsTable, {
      rows: [{ ...published, detail_url: malformed }], courseKey: "come2201", query,
    }));
    assert.doesNotMatch(html, /이력·코드 확인|#submission-guidance|student=private/);
    assert.ok(html.includes('href="' + detail + '/download.zip"'));
  }
  assert.equal(reviewSuffix(query, "other-assignment"), "");
  assert.equal(reviewSuffix({ ...query, assignment: "../ab" }, "../ab"), "");
  assert.equal(reviewSuffix({ ...defaultQuery, caseFilter: "failed:51", page: 1000001 }, "observer"), "");
});
const cell = (html: string, testId: string) => {
  const match = html.match(new RegExp(`data-testid="${testId}"[^>]*>([\\s\\S]*?)</td>`));
  assert.ok(match, `Missing ${testId} cell`);
  return match[1];
};

test("public portal shell exposes audience entries without any course or student context", () => {
  const html = renderToStaticMarkup(createElement(AppShell, { children: createElement("h1", null, "제출·채점 현황") }));
  assert.match(html, /href="\/instructor"/);
  assert.match(html, /교수자 포털/);
  assert.match(html, /href="\/"[^>]*>포털 홈/);
  assert.match(html, /href="\/app\/student"[^>]*>학생 포털/);
  assert.doesNotMatch(html, /course-navigation|\/courses\/|course_key=|csrf|SAMPLE-001|로그아웃/);
  assert.match(html, /<main id="main" tabindex="-1"/);
});

test("portal shell marks the current screen and escapes selected-course labels", () => {
  const html = renderToStaticMarkup(createElement(AppShell, {
    children: "내용", section: "results", resultsEnabled: true,
    course: { ...sampleBootstrap.courses[0], name: '<img src=x onerror="alert(1)">', section: "01" },
  }));
  assert.match(html, /data-testid="course-navigation"/);
  assert.match(html, /aria-label="수업 메뉴"/);
  assert.equal((html.match(/<a[^>]*aria-current="page"/g) || []).length, 1);
  assert.match(html, /href="\/app\?course_key=come2201" aria-current="page"/);
  assert.match(html, /href="\/app\/classroom\?course_key=come2201"/);
  assert.match(html, /&lt;img src=x onerror=&quot;alert\(1\)&quot;&gt;/);
  assert.doesNotMatch(html, /<img|기존 관리 화면/);
});

test("account and portal navigation remain reachable with no selected course", () => {
  const html = renderToStaticMarkup(createElement(AppShell, {
    children: "수업을 선택하세요", portalNavigation: [{ label: "계정", items: [
      { id: "account", label: "내 계정·로그아웃", href: "/instructor/account" },
    ] }],
  }));
  assert.match(html, /data-testid="portal-navigation"/);
  assert.match(html, /href="\/instructor\/account"/);
  assert.match(html, /data-parent-link="true" href="\/instructor"/);
  assert.doesNotMatch(html, /\/courses\//);
});

test("compact shell keeps an explicit parent, current location and readable course section", () => {
  const html = renderToStaticMarkup(createElement(AppShell, {
    children: createElement(PageHeading, { title: "제출·채점 현황", description: "최신 제출 확인" }),
    course: sampleBootstrap.courses[0], section: "results", resultsEnabled: true,
  }));
  assert.match(html, /class="locationRow"[\s\S]*data-parent-link="true"[\s\S]*aria-label="현재 위치"/);
  assert.match(html, /aria-current="page"[^>]*>[\s\S]*class="currentMarker" aria-hidden="true">현재/);
  assert.doesNotMatch(html, /분반분반|class="eyebrow"/);
  assert.equal((html.match(/<h1>/g) || []).length, 1);
});

test("closed overview keeps actionable totals visible and detailed count definitions available", () => {
  const html = renderToStaticMarkup(createElement(ResultsOverview, {
    summary: sampleResults.summary, assignmentLabel: "선택한 과제",
  }));
  assert.match(html, /^<details class="summary" data-testid="results-summary"><summary>/);
  const summary = html.split("</summary>")[0];
  assert.match(summary, /수업·분반 전체/);
  assert.match(summary, /제출 학생 <strong>3명<\/strong>/);
  assert.match(summary, /접수·채점 중 <strong>1건<\/strong>/);
  assert.match(summary, /확인 필요 <strong>2건<\/strong>/);
  assert.match(html, /상태·학생 검색은 집계 제외/);
  assert.match(html, /완료와 중복 가능/);
});

test("summary separates student headcount from five latest-state metrics and explains overlapping totals", () => {
  const html = renderToStaticMarkup(createElement(SummaryCards, { summary: sampleResults.summary }));
  assert.equal((html.match(/class="metric"/g) || []).length, 5);
  assert.match(html, /제출한 학생/);
  assert.match(html, /3<small>명/);
  assert.match(html, /수강생 4명 중 · 중복 제외/);
  assert.match(html, /접수·채점 중/);
  assert.match(html, /아직 점수가 확정되지 않은 제출/);
  assert.match(html, /완료와 중복 가능/);
  assert.match(html, /만점 미달 포함/);
});

test("zero and partial scores remain current results, not a successful full-score badge or previous best", () => {
  for (const score of [0, 45]) {
    // The presentation stays safe even if a server omits the attention flag.
    const value = row({ score, attention: false });
    const html = render(value);
    assert.equal(resultPresentation(value).tone, "warning");
    assert.match(html, /data-tone="warning"/);
    assert.match(html, /채점 완료 · 공개 대기 · 보완 필요/);
    assert.match(cell(html, "current-score"), new RegExp(`<strong>${score}</strong>`));
    assert.doesNotMatch(cell(html, "current-score"), /<strong>100<\/strong>/);
    assert.match(cell(html, "previous-best"), /<strong>100<\/strong>/);
    assert.match(html, /최신 제출 점수/);
    assert.match(html, /현재 제출 제외/);
  }
});

test("full score is successful only for completed grades without another attention flag", () => {
  for (const state of ["graded", "published"]) {
    const value = row({ state, score: 100, attention: false });
    assert.equal(resultPresentation(value).tone, "success");
    assert.match(cell(render(value), "current-score"), /만점/);
    assert.equal(resultPresentation({ ...value, attention: true }).tone, "warning");
  }
});

test("fractional marks retain their precision rather than becoming a rounded zero", () => {
  const html = render(row({ score: 0.0001, max_score: 0.1234, previous_best: null }));
  assert.match(cell(html, "current-score"), /<strong>0\.0001<\/strong>/);
  assert.match(cell(html, "current-score"), /0\.1234점/);
});

test("pending stages do not display a current or stale grade, while previous best stays separate", () => {
  for (const state of ["received", "accepted", "queued", "running"]) {
    const value = row({ state, score: 75, max_score: 100, status_label: "채점 대기" });
    const html = render(value);
    assert.equal(resultPresentation(value).tone, "info");
    assert.equal(resultPresentation(value).scored, false);
    assert.match(cell(html, "current-score"), /점수 미확정/);
    assert.doesNotMatch(cell(html, "current-score"), /<strong>/);
    assert.match(cell(html, "previous-best"), /<strong>100<\/strong>/);
  }
});

test("processing failures are errors rather than a zero score or partial-score warning", () => {
  for (const state of ["rejected", "infra_failed", "assessment_failed", "failed"]) {
    const value = row({ state, score: null, max_score: null, status_label: "처리 오류" });
    const html = render(value);
    assert.equal(resultPresentation(value).tone, "error");
    assert.match(html, /data-tone="error"/);
    assert.match(cell(html, "current-score"), /오류 · 이력 확인/);
    assert.doesNotMatch(cell(html, "current-score"), /<strong>0<\/strong>/);
  }
});

test("unknown, unsubmitted, and incomplete grades never imply a confirmed score", () => {
  assert.deepEqual(resultPresentation(row({ submission_id: null })), { tone: "neutral", label: "미제출", scored: false, note: "제출 없음" });
  for (const value of [row({ state: "unexpected", score: 100 }), row({ score: null, max_score: null })]) {
    assert.equal(resultPresentation(value).tone, "warning");
    assert.equal(resultPresentation(value).scored, false);
    assert.match(cell(render(value), "current-score"), /결과 확인 필요/);
  }
});

test("row context, time semantics, mobile labels and scoped review link stay available", () => {
  const value = row({ detail_url: "/courses/come2201/instructor/submissions/sample-submission-2" });
  const html = render(value);
  assert.match(html, /1행 = 학생 1명 × 과제 1개/);
  assert.match(html, /role="rowheader" data-label="학생"/);
  assert.match(html, /data-label="최신 제출 점수"/);
  assert.match(html, /data-label="이전 최고점 \(현재 제출 제외\)"/);
  assert.match(html, /dateTime="2026-10-10T04:48:00Z"/i);
  assert.match(html, /href="\/courses\/come2201\/instructor\/submissions\/sample-submission-2"/);
  assert.match(html, /이력·코드 확인/);
  assert.match(html, /누적 제출 2회/);
});

test("classroom follow-up opens a new tab for the exact displayed receipt without student identifiers", () => {
  const value = row({ submission_id: "bsub_displayed-2", assignment_id: "lab_1", student_key: "PRIVATE" });
  const url = submissionClassroomURL("come2201", value.assignment_id, value.submission_id);
  assert.equal(url, "/app/classroom?course_key=come2201&assignment_id=lab_1#submission=bsub_displayed-2");
  const html = renderCourse(value, "come2201");
  assert.ok(html.includes('href="' + url.replace("&", "&amp;") + '" target="_blank" rel="noopener noreferrer"'));
  assert.match(html, /실습 교실에서 확인/);
  for (const invalid of ["", "x#y", "x?y", "x\ny", "x%26", "x&y", "x/", "..", "x".repeat(129)]) {
    assert.equal(submissionClassroomURL(invalid, "lab", "bsub_a"), null);
    assert.equal(submissionClassroomURL("come2201", invalid, "bsub_a"), null);
    assert.equal(submissionClassroomURL("come2201", "lab", "bsub_" + invalid), null);
  }
  for (const entry of [row({ ...value, assignment_ready: false }), row({ ...value, state: "unsubmitted" }),
    row({ ...value, submission_id: null }), row({ ...value, submission_id: "sub_git" })]) {
    assert.doesNotMatch(renderCourse(entry), /submission-classroom/);
  }
  assert.doesNotMatch(render(value), /submission-classroom/);
});

test("a case anchor targets only the displayed receipt detail and leaves the ZIP path unchanged", () => {
  const detail = "/courses/come2201/instructor/submissions/bsub_displayed-2";
  const value = row({ submission_id: "bsub_displayed-2", detail_url: detail });
  const renderCase = (caseIndex: number | null, entry = value) =>
    renderToStaticMarkup(createElement(ResultsTable, { rows: [entry], courseKey: "come2201", caseIndex }));
  for (const index of [1, 50]) {
    const html = renderCase(index);
    assert.ok(html.includes(`href="${detail}#review-case-${index}"`));
    assert.ok(html.includes(`href="${detail}/download.zip"`));
    assert.doesNotMatch(html, /<a[^>]*\sdownload(?:=|\s|>)/);
  }
  for (const index of [null, -1, 0, 2.5, 51, Number.NaN]) {
    assert.ok(renderCase(index).includes(`href="${detail}"`));
  }
  assert.doesNotMatch(renderCase(3, row({ detail_url: null })), /#review-case-/);
});

test("submission downloads target the displayed receipt, independently of history, previous best or grade state", () => {
  for (const state of ["received", "queued", "failed", "published"]) {
    const value = row({ state, submission_id: "bsub_displayed-2", detail_url: "/courses/come2201/instructor/students/SAMPLE-001/submissions?assignment_id=observer" });
    const html = renderCourse(value);
    assert.match(html, /href="\/courses\/come2201\/instructor\/submissions\/bsub_displayed-2\/download\.zip"/);
    // The server attaches successful ZIPs. A 503 must open the recovery page.
    assert.doesNotMatch(html, /<a[^>]*\sdownload(?:=|\s|>)/);
    assert.match(html, /제출 ZIP 받기/);
    assert.match(html, /SAMPLE-001, Observer · Decorator 패턴 구현, 현재 표시된 제출/);
    assert.doesNotMatch(html, /sample-submission-1\/download|latest\/download/);
    assert.match(html, /이력·코드 확인/);
  }
  assert.match(renderCourse(row({ submission_id: "bsub_displayed-2", detail_url: null })), /data-testid="submission-download"/);
  assert.doesNotMatch(renderCourse(row({ submission_id: null })), /data-testid="submission-download"/);
  assert.doesNotMatch(render(row()), /data-testid="submission-download"/); // Synthetic preview.
});

test("download routes reject cross-course paths, traversal, encoded separators and IDs outside the instructor routes", () => {
  for (const course of ["", "../other", "come2201/instructor/other", "//example.test", "come2201%2fother", "come2201\n", "c".repeat(97)]) {
    assert.equal(submissionDownloadURL(course, "bsub_2"), null);
    assert.equal(assignmentDownloadsURL(course, "basn_1"), null);
    assert.equal(guidanceFollowupURL(course, "basn_1"), null);
    assert.equal(caseTeachingURL(course, "basn_1", 1), null);
    assert.equal(caseBatchGuidanceURL(course, "basn_1", "failed:1"), null);
    assert.equal(precheckTeachingURL(course, "basn_1"), null);
    assert.doesNotMatch(renderCourse(row(), course), /data-testid="submission-download"/);
  }
  for (const id of ["", ".", "..", "../other", "x/y", "x\\y", "x%2fother", "x%252fother", "x?next=other", "x#other", "https://example.test", "x\n", "x\r", "x\0", "bsub_A2._~-"]) {
    assert.equal(submissionDownloadURL("come2201", id), null);
    assert.equal(assignmentDownloadsURL("come2201", id), null);
    assert.equal(guidanceFollowupURL("come2201", id), null);
    assert.equal(caseTeachingURL("come2201", id, 1), null);
    assert.equal(caseBatchGuidanceURL("come2201", id, "precheck"), null);
    assert.equal(precheckTeachingURL("come2201", id), null);
    assert.doesNotMatch(renderCourse(row({ submission_id: id })), /data-testid="submission-download"/);
  }
  for (const id of ["sample-submission-2", "bsub_"]) assert.equal(submissionDownloadURL("come2201", id), null);
  assert.equal(submissionDownloadURL("course_01-a", "bsub_A2_-"), "/courses/course_01-a/instructor/submissions/bsub_A2_-/download.zip");
});

test("follow-up links carry just one bounded assignment identifier", () => {
  assert.equal(guidanceFollowupURL("course_01-a", "basn_C2_-"),
    "/courses/course_01-a/instructor/submissions/guidance-followup?assignment_id=basn_C2_-");
  assert.equal(guidanceFollowupURL("come2201", "a".repeat(129)), null);
  assert.equal(guidanceFollowupURL("come2201", "basn_1&student=other"), null);
});

test("batch guidance routes encode only a supported unresolved cohort", () => {
  const path = "/courses/course_01-a/instructor/submissions/guidance-batch?assignment_id=basn_C2_-&case_filter=";
  assert.equal(caseBatchGuidanceURL("course_01-a", "basn_C2_-", "regressed:50"), path + "regressed%3A50");
  assert.equal(caseBatchGuidanceURL("course_01-a", "basn_C2_-", "precheck"), path + "precheck");
  assert.equal(caseBatchGuidanceURL("come2201", "a".repeat(129), "precheck"), null);
  for (const filter of ["", "resolved:1", "failed:0", "blocked:51", "failed:01", "repeated:1&student=abc", "precheck:1", "other:1",
    "mismatch:1", "runtime:1", "timeout:1", "overflow:1", "unknown:1"]) {
    assert.equal(caseBatchGuidanceURL("come2201", "basn_1", filter), null, filter);
  }
});

test("teaching routes allow only the selected course, assignment and a bounded test index", () => {
  for (const index of [-1, 0, 1.1, 51, Infinity, NaN]) {
    assert.equal(caseTeachingURL("come2201", "basn_1", index), null);
  }
  assert.equal(caseTeachingURL("course_01-a", "basn_C2_-", 50),
    "/courses/course_01-a/instructor/assignments/basn_C2_-/teach/50");
  assert.equal(precheckTeachingURL("course_01-a", "basn_C2_-"),
    "/courses/course_01-a/instructor/assignments/basn_C2_-/teach/precheck");
});

test("a known selected assignment has one scoped navigation link, including before any submission", () => {
  const assignment = { ...sampleResults.assignments[0], submitted: 0 };
  const html = renderToStaticMarkup(createElement(AssignmentDownloadsLink, { courseKey: "come2201", assignment }));
  assert.match(html, /href="\/courses\/come2201\/instructor\/assignments\/observer\/downloads"/);
  assert.match(html, /등록 파일·제출물 다운로드/);
  assert.match(html, /Observer · Decorator 패턴 구현/);
  assert.doesNotMatch(html, / download=/);
  assert.equal(renderToStaticMarkup(createElement(AssignmentDownloadsLink, { courseKey: "come2201" })), "");
  assert.equal(renderToStaticMarkup(createElement(AssignmentDownloadsLink, { courseKey: "come2201", assignment: { ...assignment, assignment_id: "../other" } })), "");
});

test("untrusted row text remains escaped and empty filtered results remain explicit", () => {
  const html = render(row({ student_name: "<script>name</script>", title: "<img src=x>" }));
  assert.doesNotMatch(html, /<script>|<img/);
  assert.match(html, /&lt;script&gt;/);
  const empty = renderToStaticMarkup(createElement(ResultsTable, { rows: [] }));
  assert.match(empty, /표시할 결과가 없습니다/);
  assert.doesNotMatch(empty, /<table/);
});

test("assignment titles replace internal keys and remain available to screen readers", () => {
  const value = row({ title: "Week10Practicum", assignment_key: "draft_internal", release_id: "revision_internal", detail_url: "/courses/come2201/instructor/submissions/bsub_current", submission_id: "bsub_current" });
  const html = renderCourse(value);
  assert.match(html, /<strong class="assignmentTitle">Week10Practicum<\/strong>/);
  assert.match(html, /<details class="assignmentTechnical"><summary>과제 기술 정보<\/summary>/);
  assert.match(html, /과제 키<\/dt><dd>draft_internal/);
  assert.match(html, /릴리스 ID<\/dt><dd>revision_internal/);
  const collapsed = html.replace(/<details\b[^>]*>[\s\S]*?<\/details>/g, "");
  assert.doesNotMatch(collapsed, /draft_internal|revision_internal/);
  assert.match(collapsed, /SAMPLE-001, Week10Practicum, 현재 표시된 제출/);
  assert.match(collapsed, /bsub_current\/download.zip/);
  assert.match(render(row({ assignment_ready: false })), /비공개 · 제출 이력만/);
  assert.equal(assignmentTitle({ title: "  " }), "제목 없는 과제");
});

test("course numbers precede names even for a single visible assignment and identical deadlines", () => {
  const deadline = "마감 2035-04-03 13:50 KST";
  const tasks = ["과제 37", "과제 03", "과제 125", "Git 31"].map((prefix, i) => ({
    assignment_id: "draft_" + i, title: "자료구조", title_context: prefix + " · " + deadline,
  }));
  const labels = assignmentLabels(tasks);
  for (const [index, prefix] of ["과제 37", "과제 03", "과제 125", "Git 31"].entries()) {
    const item = tasks[index], heading = prefix + " · 자료구조", label = heading + " · " + deadline;
    assert.deepEqual(assignmentLabel(item), {heading, detail: deadline, label});
    assert.equal(labels.get(item.assignment_id), label);
    assert.equal(assignmentLabels([item]).get(item.assignment_id), label);
  }
  assert.deepEqual(assignmentLabels([...tasks].reverse()), labels);
  assert.equal(assignmentLabel({...tasks[0], title_context: "과제 37 · 마감일 미설정"}).label, "과제 37 · 자료구조 · 마감일 미설정");
});

test("legacy course keys never appear in visible or accessible labels", () => {
  const tasks = ["draft_internal", "basn_other"].map(assignment_id => ({
    assignment_id, title: "자료구조", title_context: "마감일 미설정 · 과제 구분 " + assignment_id,
  }));
  const labels = assignmentLabels(tasks);
  assert.equal(new Set(labels.values()).size, 2);
  for (const item of tasks) {
    const {label} = assignmentLabel(item);
    assert.equal(labels.get(item.assignment_id), label);
    assert.match(label, /^구분 [0-9A-Z]{7} · 자료구조 · 마감일 미설정$/);
    assert.doesNotMatch(label, /과제 구분|draft_internal|basn_other/);
  }
});

test("duplicate titles use distinct human labels stable across result order and pagination", () => {
  const assignments = [
    { assignment_id: "basn_second", title: "Week10Practicum" },
    { assignment_id: "basn_first", title: "Week10Practicum" },
  ];
  const labels = assignmentLabels(assignments);
  assert.equal(labels.get("basn_first"), "동명 과제 1 · Week10Practicum");
  assert.equal(labels.get("basn_second"), "동명 과제 2 · Week10Practicum");
  assert.deepEqual(assignmentLabels([...assignments].reverse()), labels);
  assert.deepEqual(assignmentLabels([...assignments, assignments[0]]), labels);
  // The first assignment has no student row on this page; labels still agree
  // with the selector's complete assignment list.
  const html = renderToStaticMarkup(createElement(ResultsTable, {
    rows: [row({ assignment_id: "basn_second", title: "Week10Practicum" })], assignments,
  }));
  assert.match(html, /<strong class="assignmentTitle">동명 과제 2 · Week10Practicum<\/strong>/);
  assert.equal(assignmentLabels([{ assignment_id: "empty", title: "" }]).get("empty"), "제목 없는 과제");
});

const fresh = { changed: false, paused: false, automatic: true, failed: false, loading: false, lastSuccess: "2026-10-10T04:50:00Z" };
test("refresh labels describe polling mode, not an unverified persistent connection", () => {
  assert.deepEqual(refreshPresentation(fresh), { tone: "info", label: "자동 확인 켜짐" });
  assert.deepEqual(refreshPresentation({ ...fresh, lastSuccess: "", loading: true }), { tone: "info", label: "첫 결과 확인 중" });
  assert.equal(refreshPresentation({ ...fresh, lastSuccess: "" }).label, "서버 응답 확인 대기");
  assert.equal(refreshPresentation({ ...fresh, paused: true }).label, "자동 확인 일시 정지");
  assert.equal(refreshPresentation({ ...fresh, automatic: false }).label, "수동 확인 모드");
});

test("stale results and failures stay visible even with manual mode or paused polling", () => {
  assert.deepEqual(refreshPresentation({ ...fresh, failed: true, automatic: false }), { tone: "error", label: "조회 실패 · 마지막 확인 결과 표시" });
  assert.equal(refreshPresentation({ ...fresh, failed: true, paused: true }).tone, "error");
  assert.equal(refreshPresentation({ ...fresh, failed: true, lastSuccess: "" }).label, "조회 실패 · 결과 확인 필요");
  assert.deepEqual(refreshPresentation({ ...fresh, changed: true }), { tone: "warning", label: "새 결과 반영 필요" });
});

test("the instructor location keeps the chosen section visible in compact navigation", () => {
  const html = renderToStaticMarkup(createElement(AppShell, {
    children: "자료", course: {...sampleBootstrap.courses[0], name: "설계 실습", section: "01분반", year: 2027, semester: "winter"}, section: "results",
  }));
  assert.match(html, /aria-label="현재 위치"[\s\S]*>설계 실습 · 2027학년도 겨울학기 · 01분반 · [^<]+<\/a>/);
  assert.doesNotMatch(html, /분반분반/);
});

test("shared assignment option labels prefer the course's deadline context, including a filtered page", () => {
  const items = [
    {assignment_id: "lab1", title: "자료구조", title_context: "마감 2035-04-02 13:00 KST"},
    {assignment_id: "lab2", title: "자료구조", title_context: "마감 2035-04-03 13:00 KST"},
  ];
  assert.equal(assignmentLabels(items).get("lab2"), "자료구조 · 마감 2035-04-03 13:00 KST");
  const html = renderToStaticMarkup(createElement(ResultsTable, {rows:[row({assignment_id:"lab2",title:"자료구조"})],assignments:items}));
  assert.match(html, /<strong class="assignmentTitle">자료구조 · 마감 2035-04-03 13:00 KST/);
});

test("review links show the displayed receipt’s feedback status without changing score, case or ZIP links", () => {
  const detail = "/courses/come2201/instructor/submissions/bsub_displayed-2";
  const published = row({ state: "published", submission_id: "bsub_displayed-2", detail_url: detail });
  const pending = { revision: 2, updated_at: "2026-10-10T04:52:00Z", acknowledged_at: null };
  const acknowledged = { ...pending, acknowledged_at: "2026-10-10T04:55:31Z" };
  const renderOne = (patch: Partial<ResultRow>) => renderToStaticMarkup(createElement(ResultsTable,
    { rows: [row({ ...published, ...patch })], courseKey: "come2201", caseIndex: 3 }));
  const baseline = renderOne({});
  assert.doesNotMatch(baseline, /submission-guidance|피드백 작성/);
  const draft = renderOne({ can_write_guidance: true });
  assert.match(draft, /피드백 작성/);
  const waiting = renderOne({ can_write_guidance: true, instructor_guidance: pending });
  assert.match(waiting, /피드백 확인 대기/);
  assert.doesNotMatch(waiting, /피드백 작성|학생 확인/);
  const seen = renderOne({ instructor_guidance: acknowledged });
  assert.match(seen, /피드백 · 학생 확인/);
  assert.match(seen, /<time dateTime="2026-10-10T04:55:31Z">[^<]*13:55:31<\/time>/i);
  assert.doesNotMatch(seen, /피드백 확인 대기|피드백 작성/);
  for (const html of [draft, waiting, seen]) {
    assert.equal(html.split('href="' + detail + '#submission-guidance"').length, 2);
    assert.ok(html.includes('href="' + detail + '#review-case-3"'));
    assert.ok(html.includes('href="' + detail + '/download.zip"'));
    assert.ok(html.includes(published.student_key + ", " + published.title + ", 현재 표시된 제출"));
    for (const id of ["current-score", "previous-best"]) assert.equal(cell(html, id), cell(baseline, id));
  }
});

test("feedback does not target a previous, unpublished, unavailable, inconsistent or synthetic receipt", () => {
  const published = row({ state: "published", submission_id: "bsub_current",
    detail_url: "/courses/come2201/instructor/submissions/bsub_current", can_write_guidance: true,
    instructor_guidance: { revision: 2, updated_at: "2026-10-10T04:52:00Z", acknowledged_at: null } });
  for (const patch of [{ assignment_ready: false }, { state: "queued" }, { state: "graded" },
    { score: null, max_score: null }, { submission_id: null }, { submission_id: "bsub_other" },
    { detail_url: null }, { detail_url: published.detail_url + "#other" },
    { submission_id: "bsub_../bad", detail_url: "/courses/come2201/instructor/submissions/bsub_../bad" }]) {
    assert.doesNotMatch(renderCourse(row({ ...published, ...patch })), /submission-guidance|피드백 확인 대기/);
  }
  assert.doesNotMatch(renderCourse(published, "other"), /submission-guidance/);
  assert.doesNotMatch(render(published), /submission-guidance/);
});
