import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import test from "node:test";
import { JSDOM } from "jsdom";
import { createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import ts from "typescript";
import type { Bootstrap } from "../src/lib/contracts/instructor.ts";
import { sampleBootstrap } from "./fixtures.ts";

// The Node test runner loads TypeScript directly, but not TSX or CSS Modules.
const require = createRequire(import.meta.url);
function component(name: "InstructorUI" | "PortalLocation" | "MaintenanceNotice") {
  const file = new URL(`../src/components/${name}.tsx`, import.meta.url);
  const js = ts.transpileModule(readFileSync(file, "utf8"), { compilerOptions: {
    jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022, esModuleInterop: true,
  } }).outputText;
  const exports = {};
  new Function("exports", "require", js)(exports, (path: string): unknown => {
    if (path.endsWith(".css")) return { __esModule: true, default: new Proxy({}, { get: (_, key) => key }) };
    if (path === "./PortalLocation.tsx") return component("PortalLocation");
    if (path === "./MaintenanceNotice") return component("MaintenanceNotice");
    if (path === "../features/navigation") return require("../src/features/navigation.ts");
    if (path === "../lib/courseLabel.ts") return require("../src/lib/courseLabel.ts");
    assert.ok(path === "react" || path === "react/jsx-runtime");
    return require(path);
  });
  return exports;
}
const { AppShell } = component("InstructorUI") as typeof import("../src/components/InstructorUI");
const teacher: Bootstrap = {
  ...sampleBootstrap,
  portal_navigation: [{ label: "포털", items: [
    { id: "portal", label: "담당 수업", href: "/instructor" },
    { id: "admin", label: "교과목·분반 관리", href: "/instructor/admin" },
    { id: "account", label: "내 계정·로그아웃", href: "/instructor/account" },
  ] }],
};

function shell(identity: Bootstrap | null, section: "results" | "classroom" = "results") {
  // Keep the previous selection in props to exercise restoration/revocation.
  const course = teacher.courses[0];
  const html = renderToStaticMarkup(createElement(AppShell, {
    identity, course, section, portalNavigation: teacher.portal_navigation,
    courseLabel: "이전 분반", courseLabels: new Map([[course.course_key, "이전 분반"]]),
    onCourseChange: () => {}, assignmentContext: { course_key: course.course_key, assignment_id: "old-lab" },
    resultsEnabled: true, children: "본문",
  }));
  return JSDOM.fragment(html);
}

test("both dashboards expose the same named course groups and active task as instructor pages", () => {
  for (const section of ["results", "classroom"] as const) {
    const caption = "실습 담당 · 조교 · 조회 전용";
    const page = shell({ ...teacher, principal: { ...teacher.principal, caption } }, section);
    assert.equal(page.querySelector(".instructor-brand small")?.textContent, caption);
    assert.equal(shell(teacher, section).querySelector(".instructor-brand small")?.textContent,
      teacher.principal.display_name);
    const rails = page.querySelectorAll('nav.portal-navigation[aria-label="수업 메뉴"]');
    assert.equal(rails.length, 1);
    const groups = rails[0].querySelectorAll(':scope > [role="group"]');
    assert.deepEqual(Array.from(groups, group => {
      const heading = group.querySelector("h2.portal-nav-label");
      assert.ok(heading?.id);
      assert.equal(group.getAttribute("aria-labelledby"), heading.id);
      assert.equal(page.getElementById(heading.id), heading);
      assert.ok(group.querySelector('a[data-task]'));
      return heading.textContent;
    }), ["수업", "과제·평가", "수강생", "설정"]);
    assert.deepEqual(Array.from(rails[0].querySelectorAll('[aria-current="page"]'),
      link => link.getAttribute("data-task")), [section]);
  }
});

test("only a bound personal session offers direct logout, in the same place on both dashboards", () => {
  for (const section of ["results", "classroom"] as const) {
    const active = shell({...teacher, session_scope: "a".repeat(64), session_remaining_seconds: 1800}, section);
    const form = active.querySelector('details.ag-utility form[action="/instructor/logout"][method="post"]');
    assert.ok(form?.querySelector('button[type=submit][data-faculty-logout]'));
    assert.equal(form?.querySelector('input[name=csrf]')?.getAttribute('value'), teacher.csrf);
    assert.equal(active.querySelector('a[href="/instructor/logout"]'), null);
    assert.equal(shell(teacher, section).querySelector('[data-faculty-logout]'), null);
  }
});

test("both dashboards reserve the same tracks without exposing controls while authentication is unknown", () => {
  for (const section of ["results", "classroom"] as const) {
    const signed = shell(teacher, section);
    assert.ok(signed.querySelector('[data-testid="course-navigation"] [aria-current="page"]'));
    assert.ok(signed.querySelector('a[href="/instructor/admin"]'));
    assert.ok(signed.querySelector('form.course-switch select'));
    const empty = shell(null, section);
    for (const view of [signed, empty]) {
      assert.ok(view.querySelector('[data-navigation-visible="true"] > .courseBar + main'));
      assert.ok(view.querySelector('header .course-switch + details.ag-utility'));
      assert.ok(view.querySelector('.instructor-brand small'));
    }
    assert.equal(empty.querySelector('select, [data-task], form, .courseBar a, .courseBar [tabindex]'), null);
    assert.ok(empty.querySelector('.menuSlot[aria-hidden="true"]'));
    assert.ok(empty.querySelector('.switchSlot[aria-hidden="true"]'));
    assert.doesNotMatch(empty.textContent ?? "", /시안 교수자|이전 분반|계정·로그아웃|분반 관리/);
    for (const link of empty.querySelectorAll("a")) {
      assert.ok(["/", "/instructor", "/app/student"].includes(link.getAttribute("href")!));
    }
  }
});

test("a new role cannot inherit old account, course or assignment links, even when the course key is reused", () => {
  for (const courses of [[], [{ ...teacher.courses[0], name: "새 분반" }]]) {
    const view = shell({ ...sampleBootstrap, courses,
      principal: { id: "new-profile", display_name: "Autograde 교수자 포털", mode: "personal" } });
    assert.equal(view.querySelector(".instructor-brand")?.textContent?.match(/Autograde 교수자 포털/g)?.length, 1);
    assert.doesNotMatch(view.textContent ?? "", /이전 분반|계정·로그아웃|분반 관리/);
    assert.equal(view.querySelector('a[href*="old-lab"], a[href="/instructor/admin"], a[href="/instructor/account"]'), null);
    assert.equal(!!view.querySelector("a[data-task]"), courses.length > 0);
    if (courses.length) assert.match(view.querySelector("select")!.textContent!, /새 분반/);
  }
});
