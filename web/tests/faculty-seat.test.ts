import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { JSDOM } from "jsdom";
import { parseBootstrap, ContractError } from "../src/lib/contracts/instructor.ts";
import { sampleBootstrap } from "./fixtures.ts";

const scope = "a".repeat(64);
const live = {scope, remaining_seconds: 1800};
const path = "/instructor/session/status";
const source = readFileSync(new URL("../../src/autograde/instructor_seat.js", import.meta.url), "utf8");
const settle = () => new Promise(resolve => setImmediate(resolve));

test("only a personal bootstrap can declare a complete, bounded faculty session", () => {
  const expected = {...sampleBootstrap, session_scope: scope, session_remaining_seconds: 1800};
  assert.equal(parseBootstrap(expected).session_scope, scope);
  assert.equal(parseBootstrap(sampleBootstrap).session_scope, undefined);
  for (const change of [
    {session_scope: undefined}, {session_scope: "A".repeat(64)}, {session_scope: "x"},
    {session_remaining_seconds: undefined}, {session_remaining_seconds: "600"},
    {session_remaining_seconds: 1.1}, {session_remaining_seconds: 0}, {session_remaining_seconds: 28801},
    {principal: {...expected.principal, mode: "shared"}},
  ]) assert.throws(() => parseBootstrap({...expected, ...change}), ContractError);
});

// Use the renderer's own realm (AbortController, DOM events and timers). Real
// native stacked dialogs, trusted controls and cross-tab messages run in Chrome.
function browser() {
  const dom = new JSDOM("<title>수업</title><main>예시 답안</main>", {
    pretendToBeVisual: true, url: "https://school.test/app", runScripts: "outside-only",
  });
  const w = dom.window, d = w.document;
  let hidden = false, ended = 0;
  Object.defineProperty(d, "hidden", {get: () => hidden});
  w.HTMLDialogElement.prototype.showModal = function () { this.open = true; };
  w.HTMLDialogElement.prototype.close = function () { this.open = false; };
  const requests: {url: string; init: RequestInit; resolve: (reply: Response) => void}[] = [];
  w.fetch = (input, init) => new Promise<Response>(resolve => {
    requests.push({url: String(input), init: init!, resolve});
  });
  const watch = w.eval("(" + source.replace(/^export /, "") + ")") as
    (scope: string, csrf: string, seconds: number, forget: () => void) => {dispose(): void};
  const handle = watch(scope, "fixture", 1800, () => {
    ended++;
    d.querySelector("main")?.remove();
  });
  return {
    requests, d, w, state: () => d.documentElement.dataset.facultyGuard, ended: () => ended,
    close() {handle.dispose(); dom.window.close();},
    visibility(value: boolean) {
      hidden = value;
      d.dispatchEvent(new w.Event("visibilitychange"));
    },
  };
}

test("a late successful read cannot unmask or replace a newer decision", async t => {
  const b = browser();
  t.after(b.close);
  b.visibility(true);
  assert.equal(b.state(), "checking");
  assert.notEqual(b.d.title, "수업");
  assert.equal(b.requests.length, 0);
  b.visibility(false);
  b.visibility(true);
  b.visibility(false);
  assert.ok(b.requests[0].init.signal?.aborted);
  b.requests[1].resolve(Response.json({...live, scope: "b".repeat(64)}));
  await settle();
  b.requests[0].resolve(Response.json(live));
  await settle();
  assert.equal(b.ended(), 1);
  assert.equal(b.state(), "ended");
  assert.equal(b.d.querySelector("main"), null);
  assert.equal(b.d.querySelector("[data-faculty-entry]")?.getAttribute("href"), "/instructor/login");
  assert.equal(b.w.sessionStorage.length + b.w.localStorage.length, 0);
});

test("a restore and an untrusted keypress never extend an idle login", async t => {
  const b = browser();
  t.after(b.close);
  b.w.dispatchEvent(new b.w.PageTransitionEvent("pagehide", {persisted:true}));
  assert.equal(b.state(), "checking");
  b.w.dispatchEvent(new b.w.PageTransitionEvent("pageshow", {persisted:true}));
  const req = b.requests[0];
  assert.equal(req.url, path);
  assert.equal(req.init.credentials, "same-origin");
  assert.equal(req.init.redirect, "error");
  assert.equal(req.init.cache, "no-store");
  assert.equal(req.init.method, "GET");
  assert.equal(req.init.body, undefined);
  req.resolve(Response.json(live));
  await settle();
  b.d.dispatchEvent(new b.w.KeyboardEvent("keydown", {key:"a"}));
  assert.equal(b.requests.length, 1);
  assert.equal(b.state(), undefined);
  assert.equal(b.d.title, "수업");
});

test("a broken proxy response stays covered until an exact match, with no background form submission", async t => {
  const b = browser();
  t.after(b.close);
  b.visibility(true);
  b.visibility(false);
  for (const response of [new Response("<html></html>"), Response.json({scope}),
    Response.json({...live, remaining_seconds: -1}), Response.json({}, {status:503})]) {
    b.requests.at(-1)!.resolve(response);
    await settle();
    assert.equal(b.state(), "offline");
    assert.equal(b.ended(), 0);
    const escape = new b.w.KeyboardEvent("keydown", {key:"Escape", bubbles:true, cancelable:true});
    b.d.dispatchEvent(escape);
    assert.ok(escape.defaultPrevented);
    b.d.querySelector<HTMLButtonElement>("[data-faculty-retry]")!.click();
    assert.equal(b.state(), "checking");
  }
  b.requests.at(-1)!.resolve(Response.json(live));
  await settle();
  assert.equal(b.state(), undefined);
  assert.equal(b.d.querySelector("main")?.textContent, "예시 답안");
  assert.equal(b.requests.length, 5);
  assert.ok(b.requests.every(r => r.url === path && r.init.method === "GET"));
});
