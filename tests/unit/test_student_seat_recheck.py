"""Run the shipped HTML seat guard with a controlled clock and asynchronous replies."""
import json
from pathlib import Path
import shutil
import subprocess

import pytest

from autograde.student_browser import SEAT_PANEL, SEAT_SCRIPT

ROOT = Path(__file__).resolve().parents[2]
HARNESS = r"""
const assert = require('node:assert/strict');
const {JSDOM} = require('jsdom');
const input = JSON.parse(require('node:fs').readFileSync(0, 'utf8'));
const flush = () => new Promise(done => setImmediate(done));
const scenario = process.argv[1];
const scope = 'a'.repeat(64), course = 'b'.repeat(64);
const scoped = scenario !== 'account';
const path = '/student/api/session' + (scoped ? '?course_key=come2201' : '');
const result = {navigation_scope:scope, expires_in:51, ...(scoped ? {course_scope:course} : {})};
const page = '<!doctype html><title>수업</title><main data-seat="' + scope +
  '" data-seat-course="' + (scoped ? 'come2201' : '') + '" data-seat-enrollment="' + (scoped ? course : '') +
  '"><input id="draft"><input type="password"><dialog></dialog>' +
  '<form action="/student/logout"><input name="csrf" value="example"></form></main>' + input.panel;
(async () => {
  const dom = new JSDOM(page, {url:'https://class.example/student/account', runScripts:'outside-only', pretendToBeVisual:true});
  const w=dom.window, d=w.document, main=d.querySelector('main'), retry=d.querySelector('[data-seat-retry]');
  const requests=[], timers=new Map();
  let now=0, seq=0, scrolled=0;
  const visible=()=> !main.hidden && main.hasAttribute('data-seat-ready');
  const ended=()=> {
    assert.ok(!visible() && !main.childElementCount);
    assert.match(d.querySelector('h2').textContent,/종료/);
    assert.equal(timers.size,0);
  };
  function advance(ms) {
    const until=now+ms;
    while (true) {
      const next=[...timers].sort((a,b)=>a[1].at-b[1].at)[0];
      if (!next || next[1].at>until) break;
      const [key, {at,fn}]=next;
      now=at; timers.delete(key); fn();
    }
    now=until;
  }
  function probe() {
    const n=requests.length;
    advance(14999); assert.equal(requests.length,n);
    advance(5001); assert.equal(requests.length,n+1);
    const req=requests.at(-1);
    assert.equal(req.url,path);
    assert.equal(req.options.method,undefined);
    assert.equal(req.options.body,undefined);
    assert.equal(req.options.credentials,'same-origin');
    assert.equal(req.options.cache,'no-store');
    return req;
  }
  async function respond(req, body={ok:true,result}, status=200) {
    req.resolve({ok:status===200, status, headers:{get:()=> 'application/json'}, json:async()=>body});
    await flush();
  }
  try {
    w.setTimeout=(fn,delay)=>{timers.set(++seq, {at:now+delay,fn}); return seq;};
    w.clearTimeout=id=>timers.delete(id);
    w.scrollTo=()=>++scrolled;
    w.performance.now=()=>now;
    w.Math.random=()=>0.5;
    d.hasFocus=()=>true;
    w.HTMLDialogElement.prototype.close=function(){this.open=false;};
    w.HTMLDialogElement.prototype.showModal=function(){this.open=true;};
    w.fetch=(url,options)=>new Promise((resolve,reject)=>requests.push({url,options,resolve,reject}));
    w.eval(input.script);
    assert.equal(requests.length,1); assert.equal(requests[0].url,path);
    assert.ok(!visible()); await respond(requests[0]); assert.ok(visible());
    const field=d.querySelector('#draft'), password=d.querySelector('[type=password]'), dialog=d.querySelector('dialog');
    field.value='작성 중'; field.focus(); password.value='temporary'; dialog.showModal();
    const req=probe();
    assert.ok(visible());
    if (scenario==='healthy') {
      // Even a reply with a later expiry cannot extend the page's initial grant.
      await respond(req,{ok:true,result:{...result,expires_in:600}});
      assert.equal(d.activeElement.id,'draft'); assert.equal(field.value,'작성 중');
      assert.equal(dialog.open,true); assert.equal(scrolled,0); assert.equal(d.title,'수업');
      await respond(probe());
      advance(10999); assert.ok(visible()); advance(1); ended();
    } else if (scenario==='account' || scenario==='changed course') {
      const field=scoped ? 'course_scope' : 'navigation_scope';
      await respond(req,{ok:true,result:{...result,[field]:'e'.repeat(64)}});
      ended();
    } else if (scenario==='revoked' || scenario==='suspended') {
      const revoked=scenario==='revoked';
      await respond(req,{ok:false,error:{code:revoked?'login_required':'course_access_denied'}},revoked?401:403);
      ended();
    } else if (scenario==='blur' || scenario==='focus') {
      if (scenario==='blur') {
        w.dispatchEvent(new w.Event('blur'));
        assert.ok(!visible() && req.options.signal.aborted); assert.equal(password.value,'');
        advance(20000); assert.equal(requests.length,2);
      }
      w.dispatchEvent(new w.Event('focus')); d.dispatchEvent(new w.Event('visibilitychange'));
      assert.ok(req.options.signal.aborted && !visible()); assert.equal(requests.length,3);
      await respond(req); assert.ok(!visible());
      await respond(requests[2]); assert.ok(visible() && dialog.open);
    } else if (scenario==='logout') {
      w.navigator.locks={query:async()=>({held:[]})};
      const form=d.querySelector('form');
      form.dispatchEvent(new w.Event('submit',{bubbles:true,cancelable:true}));
      await flush();
      assert.ok(req.options.signal.aborted && !visible());
      assert.equal(requests[2].url,'/student/logout'); assert.equal(requests[2].options.method,'POST');
      await respond(req); assert.ok(!visible());
      advance(20000); assert.equal(requests.length,3);
    } else {
      if (scenario==='timeout') {
        advance(7500); assert.ok(req.options.signal.aborted);
        req.reject(new Error('timeout')); await flush();
      } else if (scenario==='malformed') await respond(req,{ok:true,result:{...result,course_scope:null}});
      else await respond(req,{ok:false,error:{code:'proxy_sign_in'}},401);
      assert.ok(!visible() && !retry.hidden && !dialog.open);
      assert.equal(password.value, ''); assert.equal(field.value, '작성 중');
      advance(20000); assert.equal(requests.length,2);
      retry.click(); assert.equal(requests.length,3);
      await respond(requests[2]); assert.ok(visible() && dialog.open);
      assert.equal(field.value,'작성 중');
    }
  } finally {w.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
"""


@pytest.mark.parametrize('scenario', [
    'healthy', 'account', 'changed course', 'revoked', 'suspended', 'proxy', 'timeout',
    'malformed', 'blur', 'focus', 'logout',
])
def test_active_student_seat(scenario):
    node = shutil.which('node')
    if not node or not (ROOT / 'web/node_modules/jsdom').is_dir():
        pytest.skip('Node.js and web development dependencies are needed for DOM tests')
    run = subprocess.run(
        [node, '-e', HARNESS, scenario], input=json.dumps({'script': SEAT_SCRIPT, 'panel': SEAT_PANEL}),
        cwd=ROOT / 'web', text=True, capture_output=True, timeout=15,
    )
    assert run.returncode == 0, run.stdout + run.stderr
