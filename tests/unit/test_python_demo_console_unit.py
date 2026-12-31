"""Exercise the real loopback rehearsal HTTP host without launching Docker or a real student IDE."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import nullcontext
import http.client
import importlib.util
import io
import json
import os
from pathlib import Path
import plistlib
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest


SCRIPTS = Path(__file__).resolve().parents[2] / "scripts"
SPEC = importlib.util.spec_from_file_location("python_demo_console", SCRIPTS / "python_demo_console.py")
console = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(console)
COURSE = "py101-2026-2-f00d"
ASSIGNMENT = "basn_demo"
WEB, API = "http://127.0.0.1:32511", "http://127.0.0.1:32512"
TEACHER, PIN, CLAIM = "synthetic-teacher-secret", "805431", "synthetic-claim-secret"


@pytest.fixture
def example(tmp_path, monkeypatch):
    def row(student, count, score):
        return SimpleNamespace(student_key=student, submission_count=count, latest_score=score,
                               download_count=count, acceptance_count=count,
                               latest_received_at="2026-12-16T01:02:03Z",
                               latest_published_at="now" if count else None,
                               latest_state=SimpleNamespace(value="published") if count else None,
                               latest_submission_id="receipt-" + student)

    current = row("990003", 0, None)
    rows = [current, row("990002", 1, 60), row("990001", 2, 100)]
    items = [SimpleNamespace(assignment_id=ASSIGNMENT, course_key=COURSE, environment_package="python-3.12",
                             title="자전거 대여료", due_at=None, opens_at=None, max_score=100)]

    def dashboard(*, course_key, assignment_id):
        assert (course_key, assignment_id) == (COURSE, ASSIGNMENT)
        return rows

    projections = {}
    monkeypatch.setattr(console.instructor_assignment_handoff, "practice_content",
                        lambda state, course, assignment: None)
    monkeypatch.setattr(console.instructor_case_insights, "read_case_insights",
                        lambda db, course, assignment: projections.get((course, assignment)))
    state = SimpleNamespace(request_connections=nullcontext, list_bundle_dashboard_rows=dashboard,
                            _connection=lambda: nullcontext(SimpleNamespace(execute=lambda command: None)),
                            list_operator_bundle_assignments=lambda **kw: items,
                            get_bundle_previous_best=lambda sid: {"score": 60, "private": "hidden-case"},
                            get_bundle_assignment=lambda key: SimpleNamespace(course_key=COURSE))
    admin = SimpleNamespace(paths=SimpleNamespace(root=tmp_path / "autograde-python-demo-local" / "data"),
                            state=state)
    web = SimpleNamespace(public_base_url=WEB)
    api = SimpleNamespace(public_base_url=API)
    pins = {"990001": "fictional-first", "990002": "fictional-second", "990003": PIN}
    demo = (web, api, COURSE, TEACHER, pins, admin, None)
    actions = []

    def claim(server, course, student, pin, assignment):
        assert (server, course, student, pin, assignment) == (web, COURSE, "990003", PIN, ASSIGNMENT)
        actions.append("claim")
        return CLAIM

    def submit(session, key, variant):
        assert session is demo and key == ASSIGNMENT and variant in ("partial", "solution")
        actions.append(variant)
        current.submission_count += 1
        current.latest_score = 60 if variant == "partial" else 100
        current.latest_published_at = "now"
        current.latest_state = SimpleNamespace(value="published")
        return {"submission_id": current.latest_submission_id, "score": current.latest_score,
                "rubric": {"case_3": {"hint": "나머지를 확인하세요."}}}

    def build(seat=None, args=demo, *, student_work=None):
        return console.Lesson(args, ASSIGNMENT, claim, seat or console.DemoSeat(None), submit, student_work)

    return SimpleNamespace(build=build, demo=demo, actions=actions, rows=rows, current=current, items=items,
                           projections=projections)


def request(url, path, *, method="POST", body=b"", headers=None):
    # Send distinct header fields to test duplicates, not a combined comma-separated value.
    target = urlsplit(url)
    assert target.hostname == "127.0.0.1" and target.port
    connection = http.client.HTTPConnection(target.hostname, target.port, timeout=4)
    try:
        connection.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        if headers is None:
            headers = [("Host", target.netloc), ("Origin", "http://" + target.netloc),
                       ("X-Lesson-Key", target.fragment), ("Content-Length", str(len(body)))]
        for name, value in headers:
            connection.putheader(name, value)
        connection.endheaders(body)
        response = connection.getresponse()
        return response.status, response.headers, response.read()
    finally:
        connection.close()


def test_page_contains_no_capabilities_and_rotates_nonce_and_session_key(example, capsys):
    with console.console(example.build()) as url:
        target = urlsplit(url)
        assert target.fragment and target.scheme == "http"
        host = [("Host", target.netloc)]
        nonces = set()
        for _ in range(2):
            status, headers, body = request(url, "/", method="GET", headers=host)
            assert status == 200 and headers["Cache-Control"] == "no-store"
            assert headers["Referrer-Policy"] == "no-referrer"
            assert headers["Cross-Origin-Resource-Policy"] == "same-origin"
            assert headers["X-Content-Type-Options"] == "nosniff"
            assert not headers.get("Set-Cookie") and not headers.get("Access-Control-Allow-Origin")
            policy = headers["Content-Security-Policy"]
            for rule in ("frame-ancestors 'none'", "default-src 'none'", "connect-src 'self'"):
                assert rule in policy
            nonce, = set(re.findall(r'nonce="([^"]+)"', body.decode()))
            assert nonce != "__NONCE__" and policy.count(f"'nonce-{nonce}'") == 2
            nonces.add(nonce)
            assert all(secret.encode() not in body for secret in (target.fragment, TEACHER, PIN, CLAIM))
        assert len(nonces) == 2
        assert request(url, "/", method="GET", headers=[("Host", "wrong.invalid")])[0] == 404
        assert request(url, "/teacher", method="GET", headers=host)[0] == 404
        status, headers, body = request(url, "/status")
        assert status == 200 and headers["Cache-Control"] == "no-store"
        assert not any(value.encode() in body for value in (target.fragment, TEACHER, PIN, CLAIM, "hidden-case"))
        data = json.loads(body)
        assert [item["student"] for item in data["students"]] == list(console.COHORT)
        assert data["students"][0]["previous"] == 60 and data["students"][-1]["score"] is None
        assert data["course"] == f"{WEB}/courses/{COURSE}" and data["api"] == API
        assert data["student_url"] == f"{WEB}/app/student?course_key={COURSE}&assignment={data['assignment']}"
        for path, value in (("/teacher", TEACHER), ("/pin", PIN), ("/claim", CLAIM)):
            code, headers, raw = request(url, path)
            assert code == 200 and headers["Cache-Control"] == "no-store"
            assert json.loads(raw) == {"value": value}
    with console.console(example.build()) as fresh:
        assert urlsplit(fresh).fragment != target.fragment
        assert request(fresh.split("#")[0] + "#" + target.fragment, "/claim")[0] == 403
    assert example.actions == ["claim"]
    output = capsys.readouterr()
    assert all(value not in output.out + output.err for value in (target.fragment, TEACHER, PIN, CLAIM))


def test_actions_reject_untrusted_host_origin_key_and_nonempty_or_ambiguous_bodies(example):
    with console.console(example.build()) as url:
        netloc = urlsplit(url).netloc
        headers = {"Host": netloc, "Origin": "http://" + netloc, "X-Lesson-Key": urlsplit(url).fragment,
                   "Content-Length": "0"}
        for name, wrong in (("Host", "localhost:1234"), ("Origin", "null"), ("Origin", WEB),
                            ("X-Lesson-Key", "wrong"), ("Content-Length", "00")):
            others = [(k, v) for k, v in headers.items() if k != name]
            for attempt in (others, others + [(name, wrong)], [*headers.items(), (name, wrong)]):
                status, _, payload = request(url, "/claim", headers=attempt)
                assert status == 403 and json.loads(payload) == {}
        assert request(url, "/claim", headers=[*headers.items(), ("Transfer-Encoding", "chunked")])[0] == 403
        assert request(url, "/submit-partial", body=b'{"student":"990002","source":"alternate"}')[0] == 403
        for unknown in ("/missing", "/claim?student=990002", "/submit-custom", "/launch?path=elsewhere",
                        "/partial/../solution", "/launch"):
            assert request(url, unknown)[0] == 404
        assert not example.actions


def test_practice_before_results_only_discloses_count(example, monkeypatch):
    lesson = example.build()
    initial = lesson.status()
    assert initial["practice_count"] == 0
    monkeypatch.setattr(console.instructor_assignment_handoff, "practice_content",
                        lambda *_: ("example", [{"title": "private"}, {"output": "500"}]))
    assert lesson.status() == {**initial, "practice_count": 2}


def test_teaching_suggestion_uses_current_public_results_and_only_exposes_test_number(example):
    lesson = example.build()
    baseline = lesson.status()
    assert baseline["teaching_index"] is None
    cases = [dict(index=3, passed=1, failed=1, blocked=0), dict(index=2, passed=1, failed=1, blocked=0),
             dict(index=1, passed=0, failed=0, blocked=2)]
    snapshot = SimpleNamespace(public=dict(total=2, cases=cases, private="hidden-case"), matches=[1234])
    example.projections[COURSE, ASSIGNMENT] = snapshot
    assert lesson.status() == {**baseline, "teaching_index": 2}
    cases[0].update(failed=2, passed=0)
    assert lesson.status()["teaching_index"] == 3
    for case in cases:
        case.update(passed=1, failed=0, blocked=1)
    snapshot.public["precheck_failed"] = 1
    assert lesson.status()["teaching_index"] is None
    assert not lesson.status()["precheck_lesson"]
    snapshot.public["precheck_language"] = "python"
    assert lesson.status()["precheck_lesson"]
    cases[1].update(blocked=2, passed=0)
    assert lesson.status()["teaching_index"] == 2
    del snapshot.public["precheck_failed"]
    assert not lesson.status()["precheck_lesson"]
    for case in cases:
        case.update(passed=2, blocked=0)
    assert lesson.status()["teaching_index"] == 1
    cases[0].update(compared=1, resolved=1)
    cases[1].update(compared=2, resolved=1)
    assert lesson.status()["teaching_index"] == 2
    cases[1]["resolved"] = 0
    assert lesson.status()["teaching_index"] == 3
    snapshot.public["total"] = 0
    assert lesson.status()["teaching_index"] is None
    snapshot.public["total"] = 2
    example.items[0].opens_at = "2999-01-01T00:00:00Z"
    assert lesson.status()["teaching_index"] is None
    example.items[0].opens_at = None
    for row in example.rows:
        row.latest_published_at = None
    assert lesson.status()["teaching_index"] is None


def test_console_and_student_picker_use_the_same_course_registration_order(example):
    lesson = example.build()
    example.items.append(SimpleNamespace(**{**vars(example.items[0]), "assignment_id": "basn_earlier"}))
    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE bundle_assignment_releases (assignment_id TEXT PRIMARY KEY,course_key TEXT)")
        db.executemany("INSERT INTO bundle_assignment_releases VALUES (?,?)",
                       [("earlier_hidden", COURSE), ("basn_earlier", COURSE), (ASSIGNMENT, COURSE)])
        lesson.state._connection = lambda: nullcontext(db)
        choices = lesson._choices()
    assert {item["assignment_id"]: item["heading"] for item in choices} == {
        ASSIGNMENT: "과제 03 · 자전거 대여료", "basn_earlier": "과제 02 · 자전거 대여료"}


def test_course_switch_scopes_scores_claim_and_guided_answers_to_current_tab(example):
    lesson = example.build()
    lesson.feedback = "자전거 답안 힌트"
    other = SimpleNamespace(**{**vars(example.items[0]), "assignment_id": "basn_other", "max_score": 10,
                               "title": "합계 <script>", "private": "secret test"})
    example.items.extend([other, SimpleNamespace(**{**vars(other), "course_key": "forbidden",
                                                  "assignment_id": "basn_foreign"})])
    example.projections[COURSE, other.assignment_id] = SimpleNamespace(
        public=dict(total=2, cases=[dict(index=1, passed=1, failed=1, blocked=0, evaluation="secret test")]))
    lesson.state.list_bundle_dashboard_rows = lambda **kw: [
        SimpleNamespace(**{**vars(row), "latest_score": 10 if row.submission_count else None})
        if kw["assignment_id"] == other.assignment_id else row for row in example.rows]
    issued = []
    lesson.claim = lambda *args: issued.append(args[-1]) or CLAIM
    with console.console(lesson) as url:
        host = urlsplit(url)
        def post(path, *ids):
            headers = [("Host", host.netloc), ("Origin", "http://" + host.netloc),
                       ("X-Lesson-Key", host.fragment), ("Content-Length", "0")]
            return request(url, path, headers=headers + [("X-Lesson-Assignment", key) for key in ids])
        _, _, raw = post("/status", other.assignment_id)
        assert b"secret test" not in raw and b"basn_foreign" not in raw
        data = json.loads(raw)
        assert not data["selected"]["guided"] and data["selected"]["maximum"] == 10
        assert data["students"][0]["score"] == 10 and data["feedback"] is None
        assert data["teaching_index"] == 1
        assert json.loads(post("/status", ASSIGNMENT)[2])["teaching_index"] is None
        assert json.loads(post("/status")[2])["students"][0]["score"] == 100
        assert lesson.invoke("/position", other.assignment_id, step="2")[1]["step"] == 2
        assert lesson.invoke("/position", ASSIGNMENT, step="select")[1]["step"] == 0
        assert lesson.invoke("/position", other.assignment_id, step="select")[1]["step"] == 2
        assert json.loads(post("/status", ASSIGNMENT)[2])["step"] == 0
        assert json.loads(post("/status")[2])["assignment"] == other.assignment_id
        assert lesson.invoke("/position", "basn_foreign", step="1")[1]["assignment"] is None
        assert json.loads(post("/status")[2])["assignment"] == other.assignment_id
        assert post("/claim", other.assignment_id)[0] == 200
        for path in ("/submit-solution", "/submit-partial", "/solution", "/partial"):
            assert post(path, other.assignment_id)[0] == 404
        assert post("/claim", other.assignment_id, ASSIGNMENT)[0] == 400
        assert post("/claim", "../unsafe")[0] == 400
        assert post("/claim", "basn_foreign")[0] == 409
        other.due_at = "2000-01-01T00:00:00Z"
        assert post("/claim", other.assignment_id)[0] == 409
        assert json.loads(post("/status", other.assignment_id)[2])["selected"]["availability"] == "마감"
        example.items.remove(other)
        removed = json.loads(post("/status", other.assignment_id)[2])
        assert removed["assignment"] is None and removed["students"] == []
        assert removed.get("teaching_index") is None
        assert json.loads(post("/status")[2])["assignment"] is None
        assert post("/claim", other.assignment_id)[0] == 409
        assert issued == [other.assignment_id] and example.actions == []


@pytest.fixture
def editor(example):
    """An authored release with a different scale, student row and claim than the guided problem."""
    item = SimpleNamespace(**{**vars(example.items[0]), "assignment_id": "basn_sum", "max_score": 15,
                              "title": "두 정수의 합", "solution": "hidden-case"})
    example.items.append(item)
    row = SimpleNamespace(**vars(example.current))
    work = SimpleNamespace(starter={"source": "# 직접 작성\n", "readme": "두 수를 더하세요."},
                           opened=[], attempts=[], reads=[], closed=[], fault=None, score_only=False,
                           pending_digest=None, receipt=None, revision=0, latest_revision=0,
                           refresh_instructions=lambda _: None)

    def open_work(session, assignment):
        assert session is example.demo and assignment == item.assignment_id
        work.opened.append(assignment)
        return work

    def submit(source, attempt):
        work.attempts.append((source, attempt))
        work.pending_digest = "sha256:" + "a" * 64
        if work.fault and work.fault != "after":
            raise work.fault
        row.submission_count += 1
        row.latest_submission_id = f"bsub_{row.submission_count}"
        row.latest_state = SimpleNamespace(value="received")
        row.latest_score = row.latest_published_at = None
        work.receipt = SimpleNamespace(idempotency_key=attempt, source_digest=work.pending_digest,
                                       assignment_id=item.assignment_id, submission_id=row.latest_submission_id)
        if work.fault == "after":
            raise TimeoutError("hidden-case")
        return row.latest_submission_id, work.pending_digest

    def result(sid, digest):
        work.reads.append((sid, digest))
        assert row.latest_published_at and sid == row.latest_submission_id and digest == work.pending_digest
        check = dict(title="테스트 2", status="failed", score=0, max_score=5, hint="부호 확인",
                     feedback="뺄셈 확인", line=4, input="hidden-case", expected="hidden-case", stdout="hidden-case")
        return dict(score=row.latest_score, rubric={} if work.score_only else {"case_2": check},
                    diagnostics=["hidden-case"], submission_id=sid, source_sha256=digest)

    def publish(score):
        row.latest_score, row.latest_published_at = score, "now"
        row.latest_state = SimpleNamespace(value="published")

    work.submit, work.result, work.close = submit, result, lambda: work.closed.append(item.assignment_id)
    lesson = example.build(student_work=open_work)
    lesson._instruction_revision = lambda assignment: work.latest_revision
    lesson.state.list_bundle_dashboard_rows = lambda **kw: (
        [row, *example.rows[1:]] if kw["assignment_id"] == item.assignment_id else example.rows)
    lesson.state.get_bundle_submission = lambda sid: work.receipt
    lesson.state.get_bundle_previous_best = lambda sid: {"score": 10, "private": "hidden-case"}
    return SimpleNamespace(lesson=lesson, item=item, row=row, work=work, publish=publish,
                           invoke=lambda path, **kw: lesson.invoke(path, item.assignment_id, **kw))


def test_file_preview_preserves_local_drafts_and_rejects_late_results():
    """Execute the same chooser and preview handlers without an API or real student files."""
    from autograde.python_semester import bank

    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for browser-script event tests")
    html = (SCRIPTS / "python_demo_console.html").read_text(encoding="utf-8")
    harness = r"""
const assert = require('node:assert/strict');
const elements = new Map();
function $(id) {
  if(!elements.has(id))elements.set(id,{hidden:false,textContent:'',open:false,showModal(){this.open=true},
    close(){this.open=false},focus(){},setSelectionRange(){}});
  return elements.get(id);
}
function text(id,value){$(id).textContent=value;}
function fitCode(){}
function showPosition(){}
function updateJumps(){}
function status(){return 'waiting';}
const selected='lesson1', unconfirmed=new Map(), draft={source:'edited',initial:'starter',attempt:'one'};
let editing=selected, busy=false, sending=false, closed=false;
const drafts=new Map([[selected,draft]]), me={submitted:0,state:null,score:null};
const state={assignment:selected, editable:true, work:{attempt:'one'}, students:[{}, {}, me],
  selected:{availability:'수령 가능', title:'합계 <html>'}};
"""
    script = (html[html.index("function syncInstructions("):html.index("function renderWork(")] +
              html[html.index("function awaiting("):html.index("const clock=")] +
              html[html.index("function editControls("):html.index("function fitCode(")])
    cases = r"""
async function check() {
  const file = (body, props={}) => $('codeFile').onchange({target:{files:[{
    name:'main (1).py',size:body.length,arrayBuffer:()=>Buffer.from(body),...props
  }]}});
  for(const current of lessons) {
    draft.initial=current.starter;
    for(const incoming of lessons) {
      await file(incoming.answer);
      assert.equal($('importPreview').open,true);
      const mismatch=current!==incoming;
      const message=$('importWarning').textContent;
      assert.equal(message.includes('다른 과제'),mismatch,current.name+' vs '+incoming.name);
      assert.equal($('applyImport').textContent,mismatch?'현재 과제에 적용':'편집기에 적용');
      if(mismatch)assert.ok(message.includes(current.name)&&message.includes(incoming.name));
      assert.equal(draft.source,'edited');
      $('cancelImport').onclick();
    }
  }
  draft.initial='def summary(records):\n    pass\n';
  for(const code of [
      '# def booking():\nprint(1)', 'def custom():\n    def edit(): pass',
      'def edit(x): pass\ndef winner(x): pass', "'''\ndef longest_run(x): pass\n'''",
      'msg="def visits():"\ndef summary(x): pass'
  ]) {
    await file(code);
    assert.equal($('importWarning').textContent.includes('다른 과제'),false);
    $('cancelImport').onclick();
  }
  // A previous submission is not the authority on the selected assignment.
  draft.entryPoint=lessonFunction(draft.initial);
  draft.initial='def missing_numbers(roster, scans): pass\n';
  await file('def rental_fee(minutes): pass\n');
  assert.match($('importWarning').textContent,/summary.*rental_fee.*다른 과제/);
  $('cancelImport').onclick();
  await file('def missing_numbers(roster, scans): pass\n');
  assert.match($('importWarning').textContent,/summary.*missing_numbers.*다른 과제/);
  $('applyImport').onclick();
  assert.match(draft.source,/^def missing_numbers/);
  $('undoImport').onclick();
  assert.equal(draft.source,'edited');
  delete draft.entryPoint;
  draft.initial='def custom(x): pass\n';
  await file('def rank_teams(teams): pass\n');
  assert.equal($('importWarning').textContent.includes('다른 과제'),false);
  $('cancelImport').onclick();
  draft.initial='starter';
  for (const body of ['  ', '\0', '\f', '\u202e', Buffer.from([0xe0,0x80])]) {
    await file(body);
    assert.equal($('importPreview').open,false);
    assert.equal($('importStatus').className,'alert');
  }
  let read=false;
  await file('',{size:524289,arrayBuffer:()=>{read=true}});
  assert.equal(read,false);
  await file('print(1)',{name:'main.py.txt'});
  assert.equal($('importPreview').open,false);
  let done;
  const delayed=file('',{arrayBuffer:()=>new Promise(resolve=>{done=resolve})});
  assert.equal($('submitCode').disabled,true);
  const source="print('<img>')\n";
  await file('\ufeff'+source.replace('\n','\r\n'));
  done(Buffer.from('print(3)'));
  await delayed;
  assert.equal($('importSource').textContent,source);
  assert.equal($('importTarget').textContent,state.selected.title);
  assert.equal($('importPreview').open,true);
  assert.equal(draft.source,'edited');
  editControls(state);
  assert.equal($('importPreview').open,true);
  $('applyImport').onclick();
  assert.equal(draft.source,source);
  assert.equal($('submitCode').disabled,false);
  assert.equal($('importSource').textContent,'');
  draft.revision=0;
  syncInstructions(draft,{revision:2,correction:'새 문제 설명 <script>'});
  assert.equal($('brief').textContent,'새 문제 설명 <script>');
  assert.equal($('instructionNotice').hidden,false);
  syncInstructions(draft,{revision:1,correction:'stale'});
  assert.equal(draft.readme,'새 문제 설명 <script>');
  assert.equal(draft.attempt,'one');
  assert.equal(draft.source,source);
  assert.equal($('code').value,source);
  $('undoImport').onclick();
  assert.equal(draft.source,'edited');
  for(const [obj,field,value] of [
    [state.work,'pending',true], [state.work,'attempt','changed'], [state.selected,'availability','마감'],
    [me,'state','running'], [me,'submitted',1], [state,'assignment','other'],
    [state,'editable',false], [$('panel1'),'hidden',true]
  ]){
    const old=obj[field];
    await file('print(4)');
    assert.equal($('importPreview').open,true);
    obj[field]=value;
    editControls(state);
    assert.equal($('importPreview').open,false);
    $('applyImport').onclick();
    obj[field]=old;
    assert.equal(draft.source,'edited');
  }
  const abandoned=file('',{arrayBuffer:()=>new Promise(resolve=>{done=resolve})});
  clearImport();
  editing='other';
  done(Buffer.from('print(5)'));
  await abandoned;
  assert.equal($('importPreview').open,false);
  assert.equal($('importSource').textContent,'');
}
check().catch(error=>{console.error(error);process.exitCode=1;});
"""
    lessons = [
        dict(name=re.match(r"def (\w+)", item["starter.py"])[1],
             starter=item["starter.py"], answer=item["solution.py"])
        for item in bank().values()
    ]
    assert len({item["name"] for item in lessons}) == 10
    fixtures = "const lessons=" + json.dumps(lessons) + ";\n"
    subprocess.run([node, "-"], input=harness + script + fixtures + cases, text=True, encoding="utf-8",
                   check=True, timeout=10)


def test_correction_reaches_each_open_tab_and_reopen_without_new_claim_or_submit(editor):
    work = editor.work
    with console.console(editor.lesson) as url:
        host = urlsplit(url)

        def poll(path="/status", known=0):
            headers = [("Host", host.netloc), ("Origin", "http://" + host.netloc), ("X-Lesson-Key", host.fragment),
                       ("X-Lesson-Assignment", editor.item.assignment_id), ("Content-Length", "0"),
                       ("X-Lesson-Revision", str(known))]
            status, _, payload = request(url, path, headers=headers)
            assert status == 200
            return json.loads(payload)

        assert poll()["work"] is None
        token = poll("/open-work")["work"]["attempt"]
        editor.invoke("/submit-code", attempt=token, source=b"print(9)")
        editor.publish(10)
        first = poll()
        work.latest_revision = 1

        def refresh(revision):
            if revision > work.revision:
                work.starter["readme"] = "수정된 안내"
                work.revision = revision

        work.refresh_instructions = refresh
        updated = poll()
        assert updated["work"] == {**first["work"], "revision": 1, "correction": "수정된 안내"}
        assert poll()["work"] == updated["work"]
        assert "correction" not in poll(known=1)["work"]
        reopened = poll("/open-work")
        assert reopened["starter"] == {"source": "print(9)", "readme": "수정된 안내"}
        assert reopened["receipt"] == first["receipt"]
        assert "correction" not in reopened["work"]

        def unavailable(_):
            raise TimeoutError()

        work.latest_revision = 2
        work.refresh_instructions = unavailable
        failed = poll(known=1)
        assert failed["work"]["instructions_pending"]
        assert failed["receipt"] == first["receipt"]
        assert failed["work"]["attempt"] == first["work"]["attempt"]
        work.refresh_instructions = refresh
        assert poll(known=1)["work"]["revision"] == 2
        assert len(work.opened) == len(work.attempts) == 1


def test_editor_http_requires_explicit_release_origin_attempt_and_bounded_utf8(editor, capsys):
    work, item = editor.work, editor.item
    with console.console(editor.lesson) as url:
        host = urlsplit(url)
        base = {"Host": host.netloc, "Origin": "http://" + host.netloc, "X-Lesson-Key": host.fragment,
                "X-Lesson-Assignment": item.assignment_id}

        def post(path, body=b"", *, replace=None, extra=()):
            fields = {**base, "Content-Length": str(len(body)), **(replace or {})}
            headers = [(k, v) for k, v in fields.items() if v is not None] + list(extra)
            code, headers, payload = request(url, path, headers=headers, body=body)
            assert headers["Cache-Control"] == "no-store"
            assert all(s.encode() not in payload for s in (host.fragment, TEACHER, PIN, CLAIM, "hidden-case"))
            return code, json.loads(payload)

        assert post("/status")[1]["work"] is None and not work.opened
        for key in (None, "basn_foreign"):
            assert post("/open-work", replace={"X-Lesson-Assignment": key})[0] in (404, 409)
        assert not work.opened
        data = post("/open-work")[1]
        assert data["starter"] == work.starter and data["selected"]["maximum"] == 15
        token = data["work"]["attempt"]
        assert post("/open-work")[1]["work"]["attempt"] == token
        assert work.opened == [item.assignment_id]
        source = "print('답안')\n".encode()
        submit = {"X-Lesson-Attempt": token, "Content-Type": "text/plain;charset=UTF-8"}
        for missing in (*base, *submit, "Content-Length"):
            assert post("/submit-code", source, replace={**submit, missing: None})[0] in (400, 403)
        for name, value in [*base.items(), *submit.items(), ("Content-Length", str(len(source))),
                            ("Transfer-Encoding", "chunked"), ("X-Lesson-Step", "1")]:
            assert post("/submit-code", source, replace=submit, extra=[(name, value)])[0] in (400, 403)
        for name, value in (("Origin", WEB), ("X-Lesson-Key", "wrong"), ("X-Lesson-Attempt", "bad"),
                            ("Content-Type", "application/json"), ("Content-Length", "01")):
            assert post("/submit-code", source, replace={**submit, name: value})[0] in (400, 403)
        assert post("/submit-code", replace={**submit, "Content-Length": str(console.MAX_SOURCE + 1)})[0] == 413
        for body in (b"", b"   \n", b"\xff", b"a\x00b"):
            assert post("/submit-code", body, replace=submit)[0] == 400
        assert post("/open-work", source, replace=submit)[0] == 403
        assert not work.attempts
        with ThreadPoolExecutor(max_workers=2) as pool:
            responses = list(pool.map(lambda _: post("/submit-code", source, replace=submit), range(2)))
        assert sorted(code for code, _ in responses) == [200, 409]
        assert work.attempts == [(source, token)]
        assert post("/open-work")[1]["starter"]["source"] == source.decode()
        assert "starter" not in post("/status")[1]
        assert post("/status", replace={"X-Lesson-Assignment": ASSIGNMENT})[1]["work"] is None
    assert work.closed == [item.assignment_id] and not editor.lesson.editors
    logs = capsys.readouterr()
    assert all(s not in logs.out + logs.err for s in (host.fragment, token, source.decode(), CLAIM))


def test_editor_uses_published_student_rubric_and_clears_it_on_new_receipts(editor):
    work, invoke, row = editor.work, editor.invoke, editor.row
    attempt = invoke("/open-work")[1]["work"]["attempt"]
    status, response = invoke("/submit-code", attempt=attempt, source=b"print(0)")
    assert status == 200 and response["work"]["current"]
    for state in ("received", "queued", "running", "graded"):
        row.latest_state.value, row.latest_score = state, 10
        data = invoke("/status")[1]
        assert data["students"][-1]["score"] is None and data["work"]["rubric"] is None
        assert not work.reads
    editor.publish(10)
    data = invoke("/status")[1]
    assert data["students"][-1]["score"] == 10 and data["selected"]["maximum"] == 15
    assert data["work"]["rubric"] == [dict(title="테스트 2", status="failed", score=0, max_score=5,
                                          hint="부호 확인", feedback="뺄셈 확인", line=4)]
    assert "hidden-case" not in json.dumps(data)
    assert invoke("/submit-code", attempt=attempt, source=b"pass")[0] == 409
    work.score_only = True
    status, data = invoke("/submit-code", attempt=data["work"]["attempt"], source=b"print(7)")
    assert status == 200 and data["work"]["rubric"] is None and data["students"][-1]["previous"] == 10
    editor.publish(15)
    data = invoke("/status")[1]
    assert data["students"][-1]["score"] == 15 and data["work"]["rubric"] == []
    row.latest_submission_id = "bsub_ide"
    status = invoke("/status")[1]["work"]
    assert not status["current"] and status["rubric"] is None and status["attempt"] != data["work"]["attempt"]
    assert len(work.reads) == 2


def test_editor_pre_receipt_timeout_preserves_exact_retry_across_reopen(editor):
    work, invoke = editor.work, editor.invoke
    attempt = invoke("/open-work")[1]["work"]["attempt"]
    work.fault = TimeoutError()
    with pytest.raises(TimeoutError):
        invoke("/submit-code", attempt=attempt, source=b"print(1)")
    reopened = invoke("/open-work")[1]
    assert reopened["work"]["pending"] and reopened["work"]["attempt"] == attempt
    assert reopened["starter"]["source"] == "print(1)"
    assert invoke("/submit-code", attempt=attempt, source=b"print(2)")[0] == 409
    work.fault = None
    assert invoke("/submit-code", attempt=attempt, source=b"print(1)")[0] == 200
    assert work.attempts == [(b"print(1)", attempt)] * 2 and editor.row.submission_count == 1


def test_unconfirmed_retry_does_not_borrow_published_receipt_or_feedback(editor):
    work, invoke = editor.work, editor.invoke
    token = invoke("/open-work")[1]["work"]["attempt"]
    invoke("/submit-code", attempt=token, source=b"print(0)")
    editor.publish(10)
    first = invoke("/status")[1]
    assert first["receipt"] == dict(number="bsub_1", received_at="2026-12-16T01:02:03Z")
    assert first["work"]["rubric"] and not first["pending"]
    retry = first["work"]["attempt"]
    work.fault = TimeoutError()
    with pytest.raises(TimeoutError):
        invoke("/submit-code", attempt=retry, source=b"print(7)")
    state = invoke("/status")[1]
    assert state["pending"] and not state["work"]["current"]
    assert state["receipt"] is None and state["work"]["rubric"] is None
    assert len(work.reads) == 1
    work.fault = None
    second = invoke("/submit-code", attempt=retry, source=b"print(7)")[1]
    assert second["receipt"]["number"] == "bsub_2" and not second["pending"]
    assert second["students"][-1]["score"] is None and second["students"][-1]["previous"] == 10


@pytest.fixture
def guided(example, editor):
    """Use the actual guided assignment and synthetic browser learner."""
    lesson, row, work = editor.lesson, editor.row, editor.work
    def open_work(key):
        assert key == ASSIGNMENT
        work.opened.append(key)
        return work
    lesson.make_client = open_work
    lesson.state.list_bundle_dashboard_rows = lambda **kw: (
        [row, *example.rows[1:]] if kw["assignment_id"] == ASSIGNMENT else example.rows)
    lesson.state.get_bundle_previous_best = lambda sid: {"score": 60}
    return lesson


def test_guided_editor_requires_explicit_available_assignment_and_manual_seat(example, guided, editor):
    assert not example.build().status()["can_edit_guided"]
    assert guided.invoke("/open-work")[0] == 404
    guided.seat = SimpleNamespace(status="ready")
    assert not guided.status()["can_edit_guided"]
    assert guided.invoke("/open-work", ASSIGNMENT)[0] == 404
    guided.seat.status = "manual"
    example.items[0].due_at = "2000-01-01T00:00:00Z"
    assert not guided.status()["can_edit_guided"]
    assert guided.invoke("/open-work", ASSIGNMENT)[0] == 409
    example.items[0].due_at = None
    def unavailable(_):
        raise ValueError("unavailable")
    guided.make_client = unavailable
    assert guided.invoke("/open-work", ASSIGNMENT)[0] == 422
    assert guided.status()["can_edit_guided"] and not guided.status()["editable"]
    assert not guided.editors and not editor.work.attempts


def test_guided_edit_before_first_submission_uses_starter_without_running_sample(guided, editor):
    assert guided.status()["can_edit_guided"] and not guided.status()["editable"]
    code, data = guided.invoke("/open-work", ASSIGNMENT)
    assert code == 200 and data["starter"] == editor.work.starter
    assert data["editable"] and not data["can_edit_guided"] and not data["work"]["current"]
    assert guided.invoke("/submit-partial", ASSIGNMENT)[0] == 409
    assert not editor.work.attempts
    attempt = data["work"]["attempt"]
    assert guided.invoke("/submit-code", editor.item.assignment_id, attempt=attempt, source=b"pass")[0] == 409
    assert guided.invoke("/submit-code", ASSIGNMENT, attempt=attempt, source=b"print(500)")[0] == 200
    assert editor.work.attempts == [(b"print(500)", attempt)]
    assert not editor.invoke("/status")[1]["can_edit_guided"]


def test_guided_switch_reuses_partial_code_keeps_student_rubric_and_blocks_stale_tab(guided, editor):
    assert guided.invoke("/submit-partial")[0] == 200
    partial = editor.work.attempts[0][0]
    assert not guided.status()["can_edit_guided"]
    assert guided.invoke("/open-work", ASSIGNMENT)[0] == 409
    editor.publish(60)
    state = guided.status()
    assert state["can_edit_guided"] and not state["editable"] and state["work"] is None
    token = guided.editors[ASSIGNMENT].attempt
    assert guided.invoke("/submit-code", ASSIGNMENT, attempt=token, source=b"pass")[0] == 409
    code, data = guided.invoke("/open-work", ASSIGNMENT)
    assert code == 200 and data["selected"]["guided"] and data["editable"] and not data["can_edit_guided"]
    assert data["starter"]["source"] == partial.decode() and data["work"]["current"]
    assert data["work"]["rubric"][0]["hint"] == "부호 확인" and "hidden-case" not in json.dumps(data)
    assert data["feedback"] is None
    assert guided.invoke("/submit-solution")[0] == 409  # stale tab still offers 100-point answer
    assert guided.invoke("/submit-partial")[0] == 409
    assert len(editor.work.attempts) == 1
    answer = b"print(100)"
    attempt = data["work"]["attempt"]
    code, data = guided.invoke("/submit-code", ASSIGNMENT, attempt=attempt, source=answer)
    assert code == 200 and data["work"]["rubric"] is None and data["feedback"] is None
    assert data["students"][-1]["previous"] == 60
    assert guided.invoke("/submit-code", ASSIGNMENT, attempt=attempt, source=answer)[0] == 409
    editor.publish(100)
    assert guided.invoke("/status")[1]["editable"]
    assert guided.invoke("/open-work", ASSIGNMENT)[1]["starter"]["source"] == answer.decode()
    assert len(editor.work.attempts) == 2 and editor.work.opened == [ASSIGNMENT]


def test_guided_edit_transition_waits_for_confirmed_local_receipt(guided, editor):
    editor.work.fault = TimeoutError()
    with pytest.raises(TimeoutError):
        guided.invoke("/submit-partial")
    assert not guided.status()["can_edit_guided"]
    assert guided.invoke("/open-work", ASSIGNMENT)[0] == 409
    editor.work.fault = None
    assert guided.invoke("/submit-partial")[0] == 200
    assert editor.work.attempts[0] == editor.work.attempts[1]
    editor.publish(60)
    assert guided.status()["can_edit_guided"]
    editor.row.latest_submission_id = "bsub_ide"
    assert not guided.status()["can_edit_guided"]
    assert guided.invoke("/open-work", ASSIGNMENT)[0] == 409
    assert guided.invoke("/submit-solution", ASSIGNMENT)[0] == 409


def test_guided_examples_return_at_receipt_and_read_only_verified_learner_feedback(example, editor, guided):
    # Exercise the StudentWork branch used by Start.command, including a
    # second browser tab reading status before the worker has started.
    lesson, row, work = guided, editor.row, editor.work
    def result(sid, digest):
        work.reads.append((sid, digest))
        return dict(score=row.latest_score, rubric={"case_3": {"hint": "몫 확인", "input": "hidden-case"}})
    work.result = result
    assert lesson.invoke("/status")[1]["receipt"] is None
    code, first = lesson.invoke("/submit-partial")
    assert code == 200 and first["students"][-1]["state"] == "received"
    assert first["receipt"] == dict(number="bsub_1", received_at="2026-12-16T01:02:03Z")
    assert first["work"] is None and first["feedback"] is None
    assert not lesson.lock.locked() and not work.reads and not example.actions
    assert lesson.invoke("/submit-partial") == lesson.invoke("/submit-solution") == (409, {})
    for stage in ("accepted", "queued", "running", "graded"):
        row.latest_state.value, row.latest_score = stage, 60
        state = lesson.invoke("/status")[1]
        assert state["students"][-1]["state"] == stage and state["students"][-1]["score"] is None
        assert state["receipt"] == first["receipt"] and not work.reads
    editor.publish(60)
    published = lesson.invoke("/status")[1]
    assert published["feedback"] == "몫 확인" and len(work.reads) == 1
    assert "hidden-case" not in json.dumps(published) and work.attempts[0][1] not in json.dumps(published)
    work.fault = TimeoutError()
    with pytest.raises(TimeoutError):
        lesson.invoke("/submit-solution")
    timeout = lesson.invoke("/status")[1]
    assert timeout["receipt"] is None and timeout["feedback"] is None and timeout["pending"]
    work.fault = "after"
    with pytest.raises(TimeoutError):
        lesson.invoke("/submit-solution")
    retry = lesson.invoke("/status")[1]
    assert work.attempts[1] == work.attempts[2] and work.attempts[1][1] != work.attempts[0][1]
    assert retry["receipt"]["number"] == "bsub_2" and not retry["pending"]
    assert retry["students"][-1]["score"] is None and retry["students"][-1]["previous"] == 60
    assert lesson.invoke("/submit-solution") == (409, {})
    editor.publish(100)
    final = lesson.invoke("/status")[1]
    assert final["students"][-1]["score"] == 100 and final["feedback"] is None
    assert len(work.reads) == 2
    for index, variant in enumerate(["partial", "solution"]):
        fixed = SCRIPTS.parent / "src/autograde/workshops/python_bicycle/instructor" / (variant + ".py")
        assert work.attempts[index][0] == fixed.read_bytes()


@pytest.mark.parametrize("reason", ["source", "http"])
def test_editor_definitive_rejection_allows_a_corrected_answer(editor, reason):
    work, invoke = editor.work, editor.invoke
    attempt = invoke("/open-work")[1]["work"]["attempt"]
    work.fault = ValueError("invalid source") if reason == "source" else RuntimeError("submission rejected")
    if reason == "http":
        work.fault.status = 422
    with pytest.raises(type(work.fault)):
        invoke("/submit-code", attempt=attempt, source=b"print(1)")
    status = invoke("/status")[1]["work"]
    assert not status["pending"] and not status["current"]
    work.fault = None
    assert invoke("/submit-code", attempt=status["attempt"], source=b"print(2)")[0] == 200
    assert editor.row.submission_count == 1


def test_editor_retries_only_result_after_read_failure_and_rejects_stale_scores(editor):
    work, invoke = editor.work, editor.invoke
    get_result = work.result
    token = invoke("/open-work")[1]["work"]["attempt"]
    invoke("/submit-code", attempt=token, source=b"print(0)")
    editor.publish(10)

    def interrupted(*_):
        raise TimeoutError("hidden-case")

    work.result = interrupted
    assert invoke("/status")[1]["work"]["rubric"] is None
    work.result = lambda *_: dict(score=15, rubric={"case": {"hint": "wrong attempt"}})
    assert invoke("/status")[1]["work"]["rubric"] is None
    work.result = get_result
    assert invoke("/status")[1]["work"]["rubric"][0]["hint"] == "부호 확인"
    assert len(work.attempts) == len(work.opened) == 1


@pytest.mark.parametrize("mismatch", [None, "idempotency_key", "source_digest"])
def test_editor_lost_response_only_reconciles_a_matching_browser_receipt(editor, mismatch):
    work, invoke = editor.work, editor.invoke
    attempt = invoke("/open-work")[1]["work"]["attempt"]
    work.fault = "after"
    with pytest.raises(TimeoutError):
        invoke("/submit-code", attempt=attempt, source=b"print(0)")
    if mismatch:
        setattr(work.receipt, mismatch, "different-ide-request")
    editor.publish(10)
    state = invoke("/status")[1]["work"]
    assert state["current"] is (mismatch is None)
    assert bool(work.reads) is (mismatch is None)
    assert not state["pending"] and state["attempt"] != attempt
    assert invoke("/submit-code", attempt=attempt, source=b"print(0)")[0] == 409
    assert len(work.attempts) == 1


def test_editor_requires_browser_seat_and_an_available_release_on_each_request(editor):
    lesson, invoke, item = editor.lesson, editor.invoke, editor.item
    lesson.seat = SimpleNamespace(status="running")
    assert invoke("/open-work")[0] == 404
    lesson.seat.status = "manual"
    item.opens_at = "2999-01-01T00:00:00Z"
    assert invoke("/open-work")[0] == 409 and not editor.work.opened
    item.opens_at = None
    assert invoke("/submit-code", attempt="a" * 48, source=b"pass")[0] == 409
    token = invoke("/open-work")[1]["work"]["attempt"]
    item.due_at = "2000-01-01T00:00:00Z"
    assert invoke("/submit-code", attempt=token, source=b"pass")[0] == 409
    assert not editor.work.attempts


def test_reopen_restores_only_a_valid_step_and_never_reissues_commands(example):
    lesson = example.build()
    with console.console(lesson) as url:
        host = urlsplit(url)
        headers = [("Host", host.netloc), ("Origin", "http://" + host.netloc),
                   ("X-Lesson-Key", host.fragment), ("Content-Length", "0"),
                   ("X-Lesson-Assignment", ASSIGNMENT)]
        for invalid in [(), ("",), ("3",), ("1", "2"), ("-1",), ("01",), ("claim",)]:
            fields = [("X-Lesson-Step", value) for value in invalid]
            assert request(url, "/position", headers=headers+fields)[0] == 400
        fields = [("X-Lesson-Step", "1")]
        assert request(url, "/claim", headers=headers+fields)[0] == 400
        assert request(url, "/position", headers=headers[:-1]+fields)[0] == 400
        assert request(url, "/position", headers=headers+fields)[0] == 200
        with lesson.lock:
            assert request(url, "/status")[0] == 423
        assert json.loads(request(url, "/status")[2])["step"] == 1
        assert example.actions == []
    assert example.build().invoke("/status")[1]["step"] == 0


@pytest.mark.skipif(os.name != "posix", reason="Mac terminal")
def test_terminal_r_reopens_same_lesson_without_printing_key_or_rerunning_actions(example, monkeypatch, capsys):
    import pty

    master, slave = pty.openpty()
    ready = threading.Event()
    lesson = example.build()
    opened = []

    def browser(url):
        opened.append(url)
        if len(opened) == 1:
            ready.set()
            raise OSError("default browser unavailable")
        lesson.ended.set()
        return True

    monkeypatch.setattr(console.webbrowser, "open_new_tab", browser)
    with os.fdopen(master, "wb", buffering=0) as keyboard, os.fdopen(slave, "r") as terminal:
        monkeypatch.setattr(console.sys, "stdin", terminal)
        with console.console(lesson) as url, ThreadPoolExecutor(max_workers=1) as pool:
            stop = threading.Event()
            run = pool.submit(console.run_console, url, lesson, stop)
            try:
                assert ready.wait(3)
                keyboard.write(b"R\n")
                run.result(timeout=4)
            finally:
                stop.set()
    assert opened == [url, url] and not example.actions
    output = capsys.readouterr()
    assert "Enter" in output.out and urlsplit(url).fragment not in output.out + output.err


def test_manual_submissions_require_order_and_a_published_score_and_never_repeat(example):
    lesson = example.build()
    assert lesson.seat.status == "manual"
    for variant in ("partial", "solution"):
        status, source = lesson.invoke("/" + variant)
        expected = SCRIPTS.parent / "src/autograde/workshops/python_bicycle/instructor" / (variant + ".py")
        assert status == 200 and source == {"value": expected.read_text(encoding="utf-8")}
    assert lesson.invoke("/submit-solution") == (409, {})
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lesson.invoke, ["/submit-partial"] * 2))
    assert sorted(code for code, _ in responses) == [200, 409]
    assert lesson.status()["feedback"] == "나머지를 확인하세요."
    example.current.latest_submission_id = "other-attempt-same-score"
    assert lesson.status()["feedback"] is None
    example.current.latest_published_at = None
    assert lesson.invoke("/submit-solution") == (409, {})
    example.current.latest_published_at, example.current.latest_score = "now", 80
    assert lesson.invoke("/submit-solution") == (409, {})
    example.current.latest_score = 60
    status, final = lesson.invoke("/submit-solution")
    assert status == 200 and final["feedback"] is None
    assert final["students"][-1]["score"] == 100 and final["students"][-1]["previous"] == 60
    assert lesson.invoke("/submit-solution") == (409, {})
    assert lesson.invoke("/finish") == (200, {}) and lesson.ended.is_set()
    assert lesson.invoke("/teacher") == (410, {})
    assert example.actions == ["partial", "solution"]


def test_ide_controls_only_launch_the_preselected_seat_and_prevent_early_finish(example):
    launches = []
    seat = SimpleNamespace(status="ready", start=lambda web, api: launches.append((web, api)))
    lesson = example.build(seat)
    assert lesson.invoke("/launch")[0] == 200 and launches == [(WEB, API)]
    for state in ("starting", "running"):
        seat.status = state
        assert lesson.invoke("/launch") == lesson.invoke("/finish") == (409, {})
        assert not lesson.ended.is_set()
    for state in ("ready", "starting", "running", "cleaned", "failed"):
        seat.status = state
        assert lesson.invoke("/submit-partial") == lesson.invoke("/submit-solution") == (404, {})
    seat.status = "cleaned"
    assert lesson.invoke("/finish")[0] == 200
    assert launches == [(WEB, API)] and not example.actions


def test_unexpected_roster_and_service_error_do_not_disclose_secrets(example, capsys):
    lesson = example.build()
    example.rows[0].student_key = "unexpected-enrollment"
    with console.console(lesson) as url:
        for path in ("/status", "/submit-partial"):
            status, _, body = request(url, path)
            assert status == 503 and json.loads(body) == {}
        assert not example.actions

        def fail(*args):
            raise RuntimeError("sensitive detail " + TEACHER)

        lesson.claim = fail
        status, _, body = request(url, "/claim")
        assert status == 503 and json.loads(body) == {}
    assert lesson.ended.is_set() and TEACHER not in capsys.readouterr().err


@pytest.mark.parametrize("unsafe", ["external", "same-port", "out-of-range", "url-path", "regular-server",
                                    "extra-student", "wrong-course", "different-assignment"])
def test_lesson_is_bound_to_the_disposable_python_course(example, unsafe):
    demo = list(example.demo)
    if unsafe == "external":
        demo[0].public_base_url = "https://grade.example.edu"
    elif unsafe == "same-port":
        demo[1].public_base_url = WEB
    elif unsafe == "out-of-range":
        demo[1].public_base_url = "http://127.0.0.1:65536"
    elif unsafe == "url-path":
        demo[0].public_base_url = WEB + "/other"
    elif unsafe == "regular-server":
        demo[5].paths.root = Path("department") / "data"
    elif unsafe == "extra-student":
        demo[4]["another"] = "not-a-pin"
    elif unsafe == "wrong-course":
        demo[2] = "come2201"
        demo[5].state.get_bundle_assignment = lambda key: SimpleNamespace(course_key=demo[2])
    elif unsafe == "different-assignment":
        demo[5].state.get_bundle_assignment = lambda key: SimpleNamespace(course_key="py101-other")
    with pytest.raises(ValueError):
        example.build(args=tuple(demo))


@pytest.mark.skipif(os.name != "posix", reason="Finder launcher requires Bash")
@pytest.mark.parametrize("arguments", [[], ["--mac-ide-app", "/Applications/교수자 시연 IDE.app"]])
def test_teach_launcher_passes_explicit_app_path_or_uses_manual_mode_without_a_gui(tmp_path, arguments):
    scripts = tmp_path / "교수자 시연 키트/scripts"
    scripts.mkdir(parents=True)
    launcher = shutil.copy(SCRIPTS / "teach-python.command", scripts)
    os.chmod(launcher, 0o700)
    (scripts / "uname").write_text("#!/bin/sh\necho Linux\n")
    (scripts / "uname").chmod(0o700)
    (scripts / "demo-python.command").write_text('#!/bin/sh\npwd\nprintf "%s\\n" "$@"\n')
    (scripts / "demo-python.command").chmod(0o700)
    result = subprocess.run([launcher, *arguments], cwd=tmp_path, text=True, capture_output=True, check=True,
                            env={"PATH": f"{scripts}:/usr/bin:/bin"}, timeout=5)
    folder, *received = result.stdout.splitlines()
    assert Path(folder).samefile(scripts) and received == ["--teach", *arguments]


@pytest.fixture
def mac_app(tmp_path, monkeypatch):
    app = tmp_path.resolve() / "교수자 실습 IDE.app"
    contents = app / "Contents"
    resources = contents / "Resources"
    for name in ("runtime/bin/node", "autograde/mac-launcher.mjs"):
        file = resources / name
        file.parent.mkdir(parents=True)
        file.touch(mode=0o700)
    info = contents / "Info.plist"
    info.write_bytes(plistlib.dumps({"CFBundleIdentifier": "info.cbchoi.autograde.launcher"}))
    manifest = resources / "autograde/bundle.json"
    manifest.write_text(json.dumps({"node": "runtime/bin/node", "extensionVersion": "0.5.28"}))
    checks = []

    def check(argv, **options):
        assert argv == ["/usr/bin/codesign", "--verify", "--strict", "--deep", str(app)]
        assert options["check"] and options["timeout"] > 0
        checks.append(argv)

    # Patch only the script namespace; never run an unverified app or change global sys.platform.
    mock = SimpleNamespace(run=check, Popen=lambda *a, **kw: pytest.fail("unexpected process"),
                           DEVNULL=subprocess.DEVNULL, PIPE=subprocess.PIPE,
                           SubprocessError=subprocess.SubprocessError, TimeoutExpired=subprocess.TimeoutExpired)
    monkeypatch.setattr(console, "sys", SimpleNamespace(platform="darwin", stderr=sys.stderr))
    monkeypatch.setattr(console, "platform", SimpleNamespace(mac_ver=lambda: ("13.5", (), "arm64")))
    monkeypatch.setattr(console, "subprocess", mock)
    return SimpleNamespace(path=app, info=info, manifest=manifest, root=resources, checks=checks, mock=mock)


@pytest.mark.parametrize("host,app,manifest,accepted", [
    ("13.4.9", "13.0", "13.0", False), ("13.5", "13.0", "13.5", True),
    ("13.5.0", "13.5.1", "13.5", False), ("13.5.1", "13.5.1", "13.5", True),
    ("13.6", "13.0", "13.10", False), ("14.0", "13.5", "14", True),
    ("", "13.0", "13.5", False), ("14.0", "13.5", None, False),
    ("14.0", "13.5 beta", "13.5", False),
])
def test_mac_seat_checks_system_before_running_bundled_node(mac_app, host, app, manifest, accepted):
    console.platform.mac_ver = lambda: (host, (), "arm64")
    info = plistlib.loads(mac_app.info.read_bytes())
    mac_app.info.write_bytes(plistlib.dumps({**info, "LSMinimumSystemVersion": app}))
    raw = json.loads(mac_app.manifest.read_text())
    mac_app.manifest.write_text(json.dumps({**raw, "minimumMacOS": manifest}))
    if accepted:
        assert console.DemoSeat(mac_app.path).status == "ready"
    else:
        with pytest.raises(ValueError, match="브라우저 제출"):
            console.DemoSeat(mac_app.path)
        assert not mac_app.checks
        assert console.DemoSeat(None).status == "manual"


@pytest.mark.parametrize("name,content", [
    ("info", b"not a plist"),
    ("info", plistlib.dumps(["wrong shape"])),
    ("info", b'<?xml version="1.0"?><plist><dict>'),
    ("manifest", b"{"),
    ("manifest", b"[]"),
    ("manifest", b'{"node": "runtime/bin/node", "extensionVersion": 528}'),
    ("manifest", b'{"node": "runtime/bin/node", "extensionVersion": "0.5.28-beta"}'),
])
def test_bad_app_metadata_has_a_readable_error_before_codesign(mac_app, name, content):
    getattr(mac_app, name).write_bytes(content)
    with pytest.raises(ValueError, match="Autograde IDE"):
        console.DemoSeat(mac_app.path)
    assert not mac_app.checks


@pytest.mark.skipif(os.name != "posix", reason="Mac symlink check")
def test_mac_runtime_alias_is_rejected_before_execution(mac_app, tmp_path):
    node = mac_app.root / "runtime/bin/node"
    other = node.rename(tmp_path / "other-node")
    node.symlink_to(other)
    with pytest.raises(ValueError, match="실행 파일"):
        console.DemoSeat(mac_app.path)
    assert not mac_app.checks


@pytest.mark.parametrize("issue", ["stale", "wrong-id", "node-path", "missing-node", "signature"])
def test_bad_or_changed_app_cannot_launch(mac_app, issue):
    seat = console.DemoSeat(mac_app.path)
    assert seat.status == "ready"
    if issue == "wrong-id":
        mac_app.info.write_bytes(plistlib.dumps({"CFBundleIdentifier": "other-editor"}))
    elif issue == "missing-node":
        (mac_app.root / "runtime/bin/node").unlink()
    elif issue == "signature":
        def reject(*args, **kwargs):
            raise subprocess.CalledProcessError(1, "codesign")
        mac_app.mock.run = reject
    else:
        manifest = json.loads(mac_app.manifest.read_text())
        if issue == "stale":
            manifest["extensionVersion"] = "0.5.27"
        else:
            manifest["node"] = "/usr/bin/node"
        mac_app.manifest.write_text(json.dumps(manifest))
    with pytest.raises(ValueError):
        seat.start(WEB, API)
    assert seat.process is None


def test_launch_rechecks_app_limits_environment_and_verifies_cleanup(mac_app, monkeypatch):
    monkeypatch.setenv("NODE_OPTIONS", "must-not-inherit")
    monkeypatch.setenv("INSTRUCTOR_TOKEN", TEACHER)
    proc = SimpleNamespace(stdout=io.BytesIO(b"started\n"), code=None)
    proc.poll = lambda: proc.code
    proc.terminate = lambda: setattr(proc, "code", 0)
    proc.wait = lambda timeout: proc.code

    def launch(argv, **options):
        assert argv == [mac_app.root / "runtime/bin/node", SCRIPTS / "ide/demo-macos-seat.mjs",
                        mac_app.root, WEB, API]
        assert options["cwd"] == mac_app.root and options["start_new_session"]
        assert options["stdin"] == options["stderr"] == subprocess.DEVNULL
        assert options["stdout"] == subprocess.PIPE
        assert not {"INSTRUCTOR_TOKEN", "NODE_OPTIONS"}.intersection(options["env"])
        return proc

    mac_app.mock.Popen = launch
    seat = console.DemoSeat(mac_app.path)
    seat.start(WEB, API)
    assert len(mac_app.checks) == 2 and seat.started.wait(2) and seat.status == "running"
    with pytest.raises(ValueError):
        seat.start(WEB, API)
    seat.close()
    assert seat.status == "cleaned"
    proc.code = 1
    assert seat.status == "failed"
    proc.code = 0
    seat.started.clear()
    assert seat.status == "failed"  # A zero exit without the started signal is not proof of cleanup.


@pytest.mark.parametrize(("exit_code", "stream", "expected"), [
    (32, b"started\ninterrupted-cleaned\n", "interrupted"),
    (32, b"started\n", "failed"),
    (32, b"interrupted-cleaned\n", "failed"),
    (1, b"started\ninterrupted-cleaned\n", "failed"),
    (0, b"started\ninterrupted-cleaned\n", "failed"),
    (-9, b"started\n", "failed"),
])
def test_ide_interruption_requires_matching_supervisor_proof(mac_app, exit_code, stream, expected):
    proc = SimpleNamespace(stdout=io.BytesIO(stream), poll=lambda: exit_code)
    mac_app.mock.Popen = lambda *a, **kw: proc
    seat = console.DemoSeat(mac_app.path)
    seat.start(WEB, API)
    assert seat.observed.wait(2)
    assert seat.status == expected
    seat.close()
    assert seat.status == ("cleaned" if expected == "interrupted" else "failed")
    proc = SimpleNamespace(stdout=io.BytesIO(b"started\n"), poll=lambda: 32)
    seat.start(WEB, API)
    assert seat.observed.wait(2) and seat.status == "failed"


def test_unconfirmed_exit_does_not_report_cleaned(mac_app):
    seat = console.DemoSeat(mac_app.path)

    def timeout_expired(timeout):
        raise subprocess.TimeoutExpired("synthetic IDE", timeout)

    seat.process = SimpleNamespace(poll=lambda: None, terminate=lambda: None, wait=timeout_expired)
    seat.started.set()
    with pytest.raises(RuntimeError, match="종료"):
        seat.close()
    assert seat.status == "running"


@pytest.mark.parametrize(("path", "kwargs", "attempts"), [
    ("/v1/submissions/bs_0123/result", {}, 3),
    ("/v1/submissions/bs_0123", {}, 3),
    ("/v1/accepted-assignments", {}, 2),
    ("/v1/accepted-assignments/catalog", {}, 2),
    ("/v1/accepted-assignments", {"method": "POST"}, 1),
    ("/v1/assignments/id/starter", {}, 1),
    ("/v1/assignment-claims/redeem", {"payload": {"claim_code": "synthetic"}}, 1),
    ("/v1/submissions/bs_0123/result", {"method": "POST"}, 1),
    ("/v1/device-authorizations/token", {"payload": {"device_code": "synthetic"}}, 1),
    ("/v1/assignments/id/submissions", {"archive": b"sample"}, 1),
    ("/v1/sessions/current", {"method": "DELETE"}, 1),
])
def test_demo_retries_only_receipt_and_catalog_reads_after_transport_loss(monkeypatch, path, kwargs, attempts):
    import runpy
    demo = runpy.run_path(str(SCRIPTS / "demo_python_class.py"))
    observed = []
    pauses = []

    class DropConnection:
        def __init__(self, *args, **kw):
            self.closed = False

        def request(self, method, target, body, headers):
            observed.append((self, method, target))

        def getresponse(self):
            raise TimeoutError("test")

        def close(self):
            self.closed = True

    client = demo["Browser"](SimpleNamespace(public_base_url=API, server_address=("127.0.0.1", 32512)))
    transport = SimpleNamespace(HTTPConnection=DropConnection, IncompleteRead=http.client.IncompleteRead)
    monkeypatch.setitem(client.request.__globals__, "http", SimpleNamespace(client=transport))
    monkeypatch.setitem(client.request.__globals__, "time", SimpleNamespace(sleep=pauses.append))
    with pytest.raises(TimeoutError):
        client.request(path, **kwargs)
    assert len(observed) == attempts and client.result_retries + client.catalog_retries == attempts - 1
    assert all(conn.closed and target == path for conn, _, target in observed)
    if attempts == 2:
        assert client.catalog_retries == 1 and len(pauses) == 1 and .3 <= pauses[0] <= .75
    else:
        assert client.catalog_retries == 0 and pauses == ([.5, 1.] if attempts == 3 else [])


def test_demo_never_displays_a_different_submissions_result(tmp_path):
    import runpy
    from autograde.platform_bundle import BundleStore
    demo = runpy.run_path(str(SCRIPTS / "demo_python_class.py"))

    def request(path, **kwargs):
        if path.endswith("/submissions"):
            return {"submission": {"submission_id": "bs_new"}}
        if path.endswith("/result"):
            return {"result": {"submission_id": "bs_old", "score": 100}}
        return {"submission": {"state": "published"}}

    with pytest.raises(RuntimeError, match="접수번호"):
        demo["submit"](SimpleNamespace(request=request), "assignment", BundleStore(tmp_path / "store"), b"print(1)")
