import test from "node:test";
import assert from "node:assert/strict";
import { ContractError, parseBootstrap, parseResults } from "../src/lib/contracts/instructor.ts";
import { sampleBootstrap, sampleResults } from "./fixtures.ts";

test("bootstrap accepts only current version and explicit server capabilities", () => {
  assert.deepEqual(parseBootstrap(sampleBootstrap), sampleBootstrap);
  assert.throws(() => parseBootstrap({ ...sampleBootstrap, contract_version: "2" }), ContractError);
  assert.throws(() => parseBootstrap({ ...sampleBootstrap, courses: [sampleBootstrap.courses[0], sampleBootstrap.courses[0]] }), ContractError);
});

test("instructor role caption is optional and text only", () => {
  const principal = { ...sampleBootstrap.principal, caption: "실습 담당 · 조교 · 조회 전용" };
  assert.deepEqual(parseBootstrap({ ...sampleBootstrap, principal }).principal, principal);
  assert.throws(() => parseBootstrap({ ...sampleBootstrap, principal: { ...principal, caption: {} } }), ContractError);
});

test("navigation contract rejects cross-course, remote, duplicate and action destinations", () => {
  const item = { id: "materials", label: "학생별 자료 배포", href: "/courses/come2201/instructor/materials" };
  const payload = (items: object[]) => ({ ...sampleBootstrap, courses: [{ ...sampleBootstrap.courses[0], navigation: [{ label: "학습자료", items }] }] });
  assert.equal(parseBootstrap(payload([item])).courses[0].navigation?.[0].items[0].href, item.href);
  for (const href of ["https://evil.test/", "/courses/other/instructor/materials", "/courses/come2201/instructor/materials/../settings", "/courses/come2201/instructor/status", "//evil.test/"]) {
    assert.throws(() => parseBootstrap(payload([{ ...item, href }])), ContractError);
  }
  assert.throws(() => parseBootstrap(payload([item, item])), ContractError);
  assert.throws(() => parseBootstrap({ ...sampleBootstrap, portal_navigation: [{ label: "계정", items: [{ ...item, href: "/instructor/logout" }] }] }), ContractError);
});
test("latest zero is retained independently of previous best 100 and pending null", () => {
  const r = parseResults(sampleResults);
  assert.equal(r.rows[0].score, 0); assert.equal(r.rows[0].previous_best?.score, 100);
  assert.equal(r.rows[1].score, null); assert.equal(r.rows[3].submission_id, null);
});

test("case insights project only published counts and evaluation text for one assignment", () => {
  const entry = { index: 1, evaluation: "올림 계산", failed: 1, passed: 1, blocked: 1 };
  const insights = { total: 3, perfect: 1, improved: 1, cases: [{ ...entry, index: 2 }, entry] };
  const payload = { ...sampleResults, summary: { ...sampleResults.summary, scope: "assignment" } };
  const parse = (patch: object) => parseResults({ ...payload, case_insights: { ...insights, ...patch } });
  assert.equal(parseResults(payload).case_insights, undefined);
  const precheck = { precheck_language: "python", precheck_failed: 1 };
  assert.deepEqual(parse(precheck).case_insights, { ...insights, ...precheck });
  for (const bad of [{ precheck_failed: 1 }, { precheck_language: "c" },
    { ...precheck, precheck_failed: 2 }, { ...precheck, precheck_language: "raw feedback" },
    { ...precheck, precheck_failed: 0 }, { ...precheck, precheck_failed: -1 }]) {
    assert.throws(() => parse(bad), ContractError);
  }
  assert.deepEqual(parse({ cases: insights.cases.map(item => ({ ...item, privateInput: "secret", student_id: "private" })) }).case_insights, insights);
  assert.throws(() => parseResults({ ...sampleResults, case_insights: insights }), ContractError);
  for (const invalid of [
    { cases: [] }, { cases: [entry, entry] }, { cases: [{ ...entry, index: 2 }] },
    { cases: [{ ...entry, failed: 2 }] }, { cases: [{ ...entry, failed: -1, passed: 3 }] },
    { cases: [{ ...entry, evaluation: null }] }, { cases: Array.from({ length: 51 }, (_, i) => ({ ...entry, index: i + 1 })) },
    { improved: 2 }, { perfect: 4 }, { total: 5, cases: [{ ...entry, failed: 3 }] },
  ]) assert.throws(() => parse(invalid), ContractError);
});

test("Python failure reasons strictly partition the failed group without exposing raw feedback", () => {
  const failure_reasons = { mismatch: 1, runtime: 0, timeout: 1, overflow: 0, unknown: 1 };
  const entry = { index: 1, evaluation: "반복문", failed: 3, passed: 0, blocked: 1 };
  const parse = (reasons: unknown, patch = {}, summary = {}) => parseResults({ ...sampleResults,
    summary: { ...sampleResults.summary, scope: "assignment" }, case_insights: { total: 4, perfect: 0, improved: 0,
      cases: [{ ...entry, failure_reasons: reasons, ...patch }], ...summary } }).case_insights!.cases[0];
  assert.deepEqual(parse(undefined), entry);
  assert.deepEqual(parse(failure_reasons), { ...entry, failure_reasons });
  for (const invalid of [null, {}, "failure", { ...failure_reasons, unknown: undefined },
    { ...failure_reasons, extra: "private" }, { ...failure_reasons, runtime: -1, mismatch: 2 },
    { ...failure_reasons, mismatch: .5, runtime: .5 }, { ...failure_reasons, timeout: "1" },
    { ...failure_reasons, runtime: 1 }, { ...failure_reasons, unknown: 0 }]) {
    assert.throws(() => parse(invalid), ContractError);
  }
  assert.throws(() => parse({ mismatch: 0, runtime: 0, timeout: 0, overflow: 0, unknown: 0 },
    { failed: 0, passed: 3 }), ContractError);
  assert.throws(() => parse(failure_reasons, {}, { precheck_language: "cpp", precheck_failed: 1 }), ContractError);
});

test("test comparisons require complete, feasible latest and previous outcome pairs for every case", () => {
  const original = { index: 1, evaluation: "올림 계산", failed: 1, passed: 2, blocked: 1 };
  const entry = { ...original, compared: 3, resolved: 1, repeated: 1, regressed: 0 };
  const parse = (...cases: object[]) => parseResults({ ...sampleResults,
    summary: { ...sampleResults.summary, scope: "assignment" }, case_insights: { total: 4, perfect: 1, improved: 1, cases },
  }).case_insights!.cases;
  const zero = { ...original, index: 2, compared: 0, resolved: 0, repeated: 0, regressed: 0 };
  assert.deepEqual(parse(original), [original]);
  assert.deepEqual(parse({ ...entry, student_key: "secret", prior_input: "private" }, zero), [entry, zero]);
  assert.throws(() => parse(entry, { ...original, index: 2 }), ContractError);
  assert.throws(() => parse(original, zero), ContractError);
  assert.throws(() => parse({ ...original, compared: 0 }), ContractError);
  for (const invalid of [
    { compared: null }, { compared: 4 }, { compared: 1 }, { compared: 2.5 }, { regressed: -1 }, { repeated: "1" },
    { resolved: 3 }, { compared: 3, repeated: 0 }, { compared: 3, regressed: 1 }, { compared: 0, resolved: 0 },
  ]) assert.throws(() => parse({ ...entry, ...invalid }), ContractError);
});

test("new portal navigation accepts only the authenticated course and fixed student entry", () => {
  const payload = (href: string) => ({ ...sampleBootstrap, courses: [{ ...sampleBootstrap.courses[0],
    navigation: [{ label: "과제·평가", items: [{id: "results", label: "제출·채점 현황", href}] }] }],
    portal_navigation: [{label: "다른 포털", items: [{id: "student", label: "학생 포털", href: "/app/student"}]}] });
  assert.equal(parseBootstrap(payload("/app?course_key=come2201")).courses[0].navigation?.[0].items[0].href, "/app?course_key=come2201");
  for (const href of ["/app?course_key=other", "/app?course_key=come2201&next=https://evil.test", "//evil.test/app"]) {
    assert.throws(() => parseBootstrap(payload(href)), ContractError);
  }
});
test("malformed score, maximum, timestamp, version, and duplicate rows are rejected", () => {
  const check = (patch: object) => assert.throws(() => parseResults({ ...sampleResults, rows: [{ ...sampleResults.rows[0], ...patch }] }), ContractError);
  check({ score: "0" }); check({ score: Infinity }); check({ score: -1 }); check({ max_score: null });
  check({ score: 101 }); check({ max_score: 0 }); check({ received_at: "invalid" });
  check({ previous_best: { ...sampleResults.rows[0].previous_best, score: 101 } });
  assert.throws(() => parseResults({ ...sampleResults, version: "old" }), ContractError);
  assert.throws(() => parseResults({ ...sampleResults, rows: [sampleResults.rows[0], sampleResults.rows[0]] }), ContractError);
});
test("cross-assignment result links use an optional positive integer and never parse a supplied URL", () => {
  const parse = (patch: object) => parseResults({ ...sampleResults, rows: [{ ...sampleResults.rows[0], ...patch }] }).rows[0];
  assert.equal(parse({}).semester_student_id, undefined);
  assert.equal(parse({ semester_student_id: 123 }).semester_student_id, 123);
  for (const id of [null, false, 0, -1, 0.3, Number.MAX_SAFE_INTEGER + 1, "123", "//other.test", "1&scope=all"]) {
    assert.throws(() => parse({ semester_student_id: id }), ContractError);
  }
});
test("only scoped existing instructor detail links are accepted", () => {
  for (const detail_url of ["https://evil.example/", "//evil.example/", "/courses/other/instructor/submissions", "/courses/come2201/instructor/../login", "/courses/come2201/instructor/%2e%2e/login", "/courses/come2201/instructor/\\evil"]) {
    assert.throws(() => parseResults({ ...sampleResults, rows: [{ ...sampleResults.rows[0], detail_url }] }), ContractError);
  }
  const result = parseResults({ ...sampleResults, rows: [{ ...sampleResults.rows[0], detail_url: "/courses/come2201/instructor/students/SAMPLE-001/submissions?assignment_id=observer" }] });
  assert.match(result.rows[0].detail_url!, /^\/courses\/come2201\/instructor\//);
});

test("screen sharing is enabled only on explicitly marked courses", () => {
  const course = sampleBootstrap.courses[0];
  const payload = {...sampleBootstrap, courses: [course, {...course, course_key: "other", navigation: undefined, screen_share: true}]};
  assert.deepEqual(parseBootstrap(payload).courses.map(c => c.screen_share === true), [false, true]);
  assert.throws(() => parseBootstrap({...payload, courses: [{...course, screen_share:"yes"}]}), ContractError);
});

test("results keep feedback status only and require explicit write access and safe receipt metadata", () => {
  const entry = { ...sampleResults.rows[0], state: "published", submission_id: "bsub_current",
    detail_url: "/courses/come2201/instructor/submissions/bsub_current" };
  const parse = (patch: object) => parseResults({ ...sampleResults, rows: [{ ...entry, ...patch }] }).rows[0];
  const status = { revision: 2, updated_at: "2026-10-10T04:52:00Z", acknowledged_at: null };
  assert.deepEqual(parse({ instructor_guidance: { ...status, message: "private", actor: "private" } }).instructor_guidance, status);
  const checked = { ...status, acknowledged_at: "2026-10-10T04:55:00Z" };
  assert.deepEqual(parse({ instructor_guidance: checked }).instructor_guidance, checked);
  assert.equal(parse({ can_write_guidance: true }).can_write_guidance, true);
  assert.equal(parse({ can_write_guidance: false }).can_write_guidance, undefined);
  assert.equal(parse({}).instructor_guidance, undefined);
  for (const invalid of [null, 1, "true", {}]) {
    assert.throws(() => parse({ can_write_guidance: invalid }), ContractError);
  }
  for (const invalid of [{ revision: 0 }, { revision: 1.2 }, { revision: Number.MAX_SAFE_INTEGER + 1 },
    { updated_at: "yesterday" }, { acknowledged_at: undefined }, { acknowledged_at: "now" }]) {
    assert.throws(() => parse({ instructor_guidance: { ...status, ...invalid } }), ContractError);
  }
  for (const detail_url of ["https://example.org", "/courses/other/instructor/submissions/bsub_current",
    "/courses/come2201/instructor/submissions/%2E%2E/logout"]) {
    assert.throws(() => parse({ detail_url, instructor_guidance: status }), ContractError);
  }
});
