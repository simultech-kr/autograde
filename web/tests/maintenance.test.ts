import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import test from "node:test";
import {JSDOM} from "jsdom";

const source = readFileSync(new URL("../../src/autograde/maintenance_notice.js", import.meta.url), "utf8");
const settle = () => new Promise(resolve => setImmediate(resolve));
// 15:00 UTC = midnight in Korea, irrespective of browser time zone.
const zero = Date.parse("2027-01-03T15:00:00Z") / 1000;

function mount(offset: number, faculty = false, remote = false) {
  const dom = new JSDOM(`<main><div hidden data-maintenance="${faculty ? "instructor" : "student"}"></div>
    <form><input type="datetime-local" name="due_at" aria-describedby="existing">
    <input type="checkbox" name="no_deadline"></form></main>`,
    {runScripts:"outside-only", pretendToBeVisual:true, url:"https://portal.example/app/student"});
  const w = dom.window;
  const host = w.document.querySelector("div")!;
  const due = w.document.querySelector("input")!;
  const none = w.document.querySelectorAll("input")[1];
  const calls: {url:string; options:RequestInit}[] = [];
  const timers = new Map<number, {callback: () => void; delay:number}>();
  let nonce = 0, elapsed = 0;
  let result:unknown = {daily_utc:"15:00", server_now:zero+offset};
  if (!remote) {
    host.dataset.dailyUtc = "15:00";
    host.dataset.serverNow = String(zero + offset);
  }
  w.fetch = async (url, options) => {
    calls.push({url:String(url), options:options!});
    if (result instanceof Error) throw result;
    return Response.json(result);
  };
  Object.defineProperty(w.performance, "now", {value: () => 1 + elapsed});
  w.setTimeout = ((callback: () => void, delay:number) => {
    timers.set(++nonce, {callback, delay});
    return nonce;
  }) as typeof w.setTimeout;
  w.clearTimeout = (id?: number) => {if (id) timers.delete(id);};
  const watch = w.eval(source.replace(/^export /, "")+"\nwatchMaintenance") as
    (options:{host:HTMLElement}) => () => void;
  const dispose = watch({host});
  return {host, due, none, w, calls, timers,
    minutes(delta:number) {
      elapsed += delta*60000;
      for (const [id,t] of [...timers]) if (t.delay <= delta*60000 && timers.delete(id)) t.callback();
    },
    async probe(payload:unknown) {
      result = payload;
      w.dispatchEvent(new w.PageTransitionEvent("pageshow",{persisted:true}));
      await settle();
    },
    close() {dispose(); assert.equal(timers.size,0); dom.window.close();}
  };
}

for (const [seconds, state] of [[-3601,""],[-3600,"내일"],[-1,"내일"],[0,"오늘"],[899,"오늘"],[900,""]] as const) {
  test("maintenance visibility at midnight KST "+seconds, () => {
    const ui = mount(seconds);
    assert.equal(ui.host.hidden,!state);
    if (state) {
      assert.ok(ui.host.textContent?.includes(state+" 00:00 (한국 시간)"));
      assert.match(ui.host.textContent!, /접수 내역/);
    }
    assert.equal(ui.calls.length,0);
    ui.close();
  });
}

test("server clock advances into the notice without fetching or reading the browser clock", () => {
  const ui = mount(-3650);
  ui.minutes(1);
  assert.match(ui.host.textContent!,/정기 점검 예정/);
  assert.equal(ui.calls.length,0);
  ui.close();
});

test("anonymous probes keep the last known warning on outage, ignore malformed data and accept explicit cancellation", async () => {
  const ui = mount(-1200,false,true);
  await settle();
  assert.equal(ui.calls.length,1);
  const {url,options} = ui.calls[0];
  assert.equal(url,"/student/api/v1/maintenance");
  assert.equal(options.credentials,"omit");
  assert.equal(options.referrerPolicy,"no-referrer");
  assert.equal(options.redirect,"error");
  assert.equal(options.cache,"no-store");
  for (const bad of [Error(), null, {daily_utc:"22:61", server_now:zero},
      {daily_utc:"<img>",server_now:zero}, {daily_utc:"10:10",server_now:1.2}]) {
    await ui.probe(bad);
    assert.match(ui.host.textContent!,/연결을 확인/);
    assert.match(ui.host.textContent!,/내일 00:00/);
  }
  await ui.probe({daily_utc:"15:15", server_now:zero+1});
  assert.match(ui.host.textContent!,/오늘 00:15/);
  assert.doesNotMatch(ui.host.textContent!,/연결을 확인/);
  await ui.probe({daily_utc:null, server_now:zero+60});
  assert.equal(ui.host.hidden,true);
  assert.equal(ui.host.textContent,"");
  ui.close();
});

test("expiry across midnight advises without changing the date, form validity or existing accessibility details", () => {
  const ui = mount(-4600,true);
  assert.match(ui.host.textContent!,/다음 정기 점검/);
  for (const hhmm of ["23:30","23:59","00:00","00:30","00:31","23:29"]) {
    ui.due.value = "2027-01-03T"+hhmm;
    ui.due.dispatchEvent(new ui.w.Event("input",{bubbles:true}));
    const clash = hhmm !== "00:31" && hhmm !== "23:29";
    assert.equal(ui.w.document.querySelectorAll(".ag-deadline-advice").length, Number(clash));
    assert.equal(ui.due.value,"2027-01-03T"+hhmm);
    assert.equal(ui.due.validity.valid,true);
    assert.equal(ui.due.getAttribute("aria-describedby"),clash ? "existing ag-planned-check-0" : "existing");
  }
  ui.close();
});

test("page hide suspends all timers and a restored tab checks the current plan", async () => {
  const ui = mount(-30);
  ui.w.dispatchEvent(new ui.w.PageTransitionEvent("pagehide",{persisted:true}));
  assert.equal(ui.timers.size,0);
  await ui.probe({daily_utc:null,server_now:zero});
  assert.equal(ui.host.hidden,true);
  assert.equal(ui.calls.length,1);
  ui.close();
});
