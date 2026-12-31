import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";
import { act, createElement } from "react";
import { renderToStaticMarkup } from "react-dom/server";
import { JSDOM } from "jsdom";
import ts from "typescript";

// Exercise the real Next.js boundaries without a running server or an assumed role.
const require = createRequire(import.meta.url);
function load(path: string) {
  const source = readFileSync(new URL("../src/" + path, import.meta.url), "utf8");
  const javascript = ts.transpileModule(source, {compilerOptions: {
    jsx: ts.JsxEmit.ReactJSX, module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022
  }}).outputText;
  const result = {};
  const resolve = (id: string): unknown => {
    if (id === "react/jsx-runtime") return require(id);
    if (id === "./portalRecovery.module.css") return {default: {}};
    if (id === "../components/PortalRecovery") return load("components/PortalRecovery.tsx");
    throw new Error("Unexpected dependency in public recovery view: " + id);
  };
  new Function("exports", "require", javascript)(result, resolve);
  return result;
}

const missing = load("app/not-found.tsx") as typeof import("../src/app/not-found");
const failure = load("app/error.tsx") as typeof import("../src/app/error");

function checkRecovery(document: Document) {
  assert.equal(document.querySelectorAll('main#main[tabindex="-1"] h1').length, 1);
  assert.equal(document.querySelector("[data-portal=instructor]"), null);
  const links = Array.from(document.querySelectorAll("a"));
  assert.deepEqual(links.map(a => a.getAttribute("href")), ["/", "/app/student", "/instructor", "/app"]);
  assert.ok(links.every(a => a.relList.contains("noreferrer")));
  assert.match(document.body.textContent!, /다시 제출하기 전에.*공식 제출 이력/);
  assert.doesNotMatch(document.body.textContent!, /계속 처리됩니다|교수자 포털로 돌아가기/);
}

test("unknown portal paths retain both role choices and a neutral title without a retry", () => {
  assert.equal(missing.metadata.title, "화면을 찾을 수 없습니다 | Autograde");
  const dom = new JSDOM(renderToStaticMarkup(createElement(missing.default)));
  try {
    checkRecovery(dom.window.document);
    assert.equal(dom.window.document.querySelector("button"), null);
  } finally {
    dom.window.close();
  }
});

test("render failure makes no submission promise and only retries on demand", async () => {
  const dom = new JSDOM("<div id=root></div>");
  const document = dom.window.document;
  const globals = {window: dom.window, document, IS_REACT_ACT_ENVIRONMENT: true};
  const originals = new Map(Object.keys(globals).map(key => [key, Object.getOwnPropertyDescriptor(globalThis, key)]));
  for (const [key, value] of Object.entries(globals)) {
    Object.defineProperty(globalThis, key, {value, configurable: true});
  }
  try {
    const {createRoot} = await import("react-dom/client");
    const root = createRoot(document.getElementById("root")!);
    let retries = 0;
    const reset = () => { ++retries; };
    try {
      await act(async () => root.render(createElement(failure.default, {reset})));
      checkRecovery(document);
      assert.match(document.querySelector('[role="alert"]')!.textContent, /다시 열어/);
      const button = document.querySelector<HTMLButtonElement>("button[type=button]")!;
      assert.equal(button.textContent, "화면 다시 열기");
      assert.equal(retries, 0);
      await act(async () => button.click());
      assert.equal(retries, 1);
    } finally {
      await act(async () => root.unmount());
    }
  } finally {
    dom.window.close();
    for (const [key, original] of originals) {
      if (original) Object.defineProperty(globalThis, key, original);
      else Reflect.deleteProperty(globalThis, key);
    }
  }
});
