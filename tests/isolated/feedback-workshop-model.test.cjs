'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');
const {runInNewContext} = require('node:vm');

const read = file => readFileSync(resolve(__dirname, '../..', file), 'utf8');
const {createFeedbackWorkshop, rehearsalScore} = runInNewContext([
  read('scripts/faculty_tryout/rehearsal_score.js'),
  read('scripts/faculty_tryout/feedback-workshop-model.js'),
  '({createFeedbackWorkshop, rehearsalScore})',
].join('\n'), {TextEncoder}, {timeout:1000});
const plain = value => JSON.parse(JSON.stringify(value));
const sample = file => read('src/autograde/workshops/python_bicycle/instructor/' + file);
const lesson = JSON.parse(sample('tests.json'));
const seed = sample('partial.py'), solution = sample('solution.py');
const hint = lesson.tests[2].hint;

// Exercise the same calculator as the Python worker without needing a DOM or network.
function score(outputs = [0, 1000, 0, 1500, 3000]) {
  return rehearsalScore(lesson.tests, outputs.map(value => ({
    stdout:value + '\n', error:'', line:null,
  })));
}
const perfect = () => score([0, 1000, 500, 2000, 3000]);
const workshop = (code = seed) => createFeedbackWorkshop(lesson, code, score());
function retry(model, code, grade) {
  model.edit('A', code);
  return model.submit('A', code, grade);
}
function guided(code) {
  const model = workshop(code);
  model.publish(model.preview(3, ['A'], hint));
  return model;
}

test('preview has no side effects and publication stays private to selected seats and exact attempts', () => {
  const m = workshop();
  assert.deepEqual(plain(m.ids), ['A', 'B', 'C']);
  assert.deepEqual(plain(m.eligible(3)), ['A', 'B', 'C']);
  assert.deepEqual(plain(m.eligible(1)), []);
  const check = m.preview(3, ['B', 'A'], '  첫 줄\r\n두 번째 줄\r다음  ');
  assert.deepEqual(plain(check), {ids:['A','B'], test:3, numbers:{A:1, B:1}, message:'첫 줄\n두 번째 줄\n다음'});
  for (const id of m.ids) {
    const student = m.student(id);
    assert.equal(student.draft, seed);
    assert.equal(student.latest.points, 60);
    assert.equal(student.latest.maximum, 100);
    assert.equal(student.previousBest, null);
    assert.equal(student.note, null);
    assert.equal(m.followup(id), null);
  }
  assert.equal(m.publish(check), 2);
  const note = {number:1, test:3, message:check.message, acknowledged:false};
  assert.deepEqual(plain(m.student('A').note), note);
  assert.deepEqual(plain(m.student('B').note), note);
  assert.equal(m.student('C').note, null);
  assert.throws(() => m.acknowledge('C'), /피드백/);
  const waiting = m.followup('A');
  assert.equal(waiting.retried, false);
  assert.equal(waiting.delta, null);
  assert.deepEqual(plain(waiting.diff), {lines:[], truncated:false});
  assert.deepEqual(plain(m.eligible(4)), ['C']);
  assert.throws(() => m.publish(check), /미리보기/);
  assert.throws(() => m.preview(4, ['A'], hint), /학생/);
});

test('rejects stale, superseded, edited and foreign previews with no partial publication', () => {
  const m = workshop();
  const old = m.preview(3, ['A'], hint);
  const current = m.preview(3, ['A','B'], hint);
  assert.throws(() => m.publish(old), /미리보기/);
  assert.throws(() => m.publish({...current}), /미리보기/);
  assert.throws(() => workshop().publish(current), /미리보기/);
  assert.throws(() => { current.numbers.B = 2; }, TypeError);
  assert.throws(() => { current.ids[0] = 'C'; }, TypeError);
  assert.throws(() => { current.message = '다른 피드백'; }, TypeError);
  m.submit('B', seed, score()); // Same failing tests, different receipt.
  assert.throws(() => m.publish(current), /제출 상태/);
  assert.throws(() => m.publish(current), /미리보기/);
  assert.equal(m.student('A').note, null);
  assert.equal(m.student('B').note, null);
  const updated = m.preview(3, ['A','B'], hint);
  m.submit('C', seed, score());
  assert.equal(m.publish(updated), 2);
  assert.equal(m.student('B').note.number, 2);
  assert.equal(m.student('B').attempts[0].note, null);
});

test('invalid recipients, tests or messages cannot reactivate a pending preview', () => {
  const m = workshop();
  const preview = m.preview(3, ['A'], hint);
  for (const ids of [[], null, 'A', ['A','A'], ['A','D'], ['A',,'B'], [{id:'B'}]]) {
    assert.throws(() => m.preview(3, ids, hint), /학생/);
  }
  assert.throws(() => m.publish(preview), /미리보기/);
  for (const index of [0, -1, 1.5, '3', 6, null]) assert.throws(() => m.eligible(index), /평가 항목/);
  assert.throws(() => m.preview(2, ['A'], hint), /학생/);
  for (const text of [' \n\t', null, 'a\x00b', 'a\x1bb', '😃'.repeat(1001)]) {
    assert.throws(() => m.preview(3, ['A'], text), /1,000/);
  }
  assert.equal(m.preview(3, ['A'], '😃'.repeat(1000)).message, '😃'.repeat(1000));
});

test('retry and acknowledgment are independent and a later decline keeps both the original and best score', () => {
  const m = workshop();
  m.publish(m.preview(3, ['A','B'], hint));
  retry(m, solution, perfect());
  const first = m.followup('A');
  assert.equal(first.delta, 40);
  assert.equal(first.latest.number, 2);
  assert.equal(first.latest.note, null);
  assert.equal(first.note.acknowledged, false);
  assert.equal(first.previousBest.points, 60);
  assert.deepEqual(plain(first.improved), [3,4]);
  assert.throws(() => m.acknowledge('A', 2), /피드백/);
  m.acknowledge('A');
  m.acknowledge('A', 1);
  assert.equal(m.student('B').note.acknowledged, false);
  assert.equal(m.followup('B').retried, false);

  retry(m, solution + '\n', perfect());
  retry(m, 'print(500)', score([500,500,500,500,500]));
  const latest = m.followup('A');
  assert.equal(latest.note.acknowledged, true);
  assert.equal(latest.baseline.number, 1);
  assert.equal(latest.latest.number, 4);
  assert.equal(latest.previousBest.number, 3);
  assert.equal(latest.previousBest.points, 100);
  assert.equal(latest.delta, -40);
  assert.deepEqual(plain(latest.improved), [3]);
  assert.deepEqual(plain(latest.repeated), [4]);
  assert.deepEqual(plain(latest.regressed), [1,2,5]);
  assert.throws(() => m.preview(3, ['A'], hint), /학생/);
});

test('a new hint follows the newest failed receipt, preserving older notes and runtime errors', () => {
  const m = guided();
  m.acknowledge('A');
  const rows = perfect().results.map(r => ({...r, error:'ValueError', line:2}));
  const failed = retry(m, 'raise ValueError()', rehearsalScore(lesson.tests, rows));
  assert.equal(failed.points, 0);
  assert.equal(failed.results[0].line, 2);
  assert.equal(m.followup('A').note.acknowledged, true);
  m.publish(m.preview(4, ['A'], '4번 다시 확인'));
  assert.equal(m.student('A').attempts[0].note.acknowledged, true);
  assert.equal(m.student('A').note.acknowledged, false);
  assert.equal(m.followup('A').retried, false);
  m.acknowledge('A');
  retry(m, seed, score());
  const result = m.followup('A');
  assert.equal(result.note.number, 2);
  assert.equal(result.note.acknowledged, true);
  assert.equal(result.baseline.points, 0);
  assert.equal(result.delta, 60);
  assert.deepEqual(plain(result.improved), [1,2,5]);
  assert.deepEqual(plain(result.repeated), [3,4]);
});

test('drafts are local to each seat, and stale, partial or inconsistent scores leave history intact', () => {
  const m = workshop();
  m.edit('A', solution);
  assert.equal(m.student('A').draft, solution);
  assert.equal(m.student('B').draft, seed);
  assert.throws(() => m.student('D'), /학생/);
  assert.throws(() => m.submit('A', seed, score()), /코드가 변경/);
  const valid = perfect();
  for (const patch of [
    {points:60}, {maximum:50}, {passed:3}, {results:valid.results.slice(0,4)},
    {results:valid.results.map(row => ({...row, match:false}))},
    {results:valid.results.map(row => ({...row, line:0}))},
  ]) assert.throws(() => m.submit('A', solution, {...valid, ...patch}), /결과|점수/);
  assert.equal(m.student('A').attempts.length, 1);
  m.submit('A', solution, valid);
  valid.results[0].stdout = 'changed';
  const state = m.student('A');
  state.attempts.pop();
  assert.throws(() => { state.latest.points = 0; }, TypeError);
  assert.equal(m.student('A').latest.results[0].stdout, '0\n');
  assert.equal(m.student('A').attempts.length, 2);
  assert.equal(workshop().student('A').draft, seed);
});

test('submission and draft resource limits do not erase earlier valid data', () => {
  const m = workshop();
  for (const code of ['a'.repeat(24001), '가'.repeat(11000), 'a\x00b', null]) {
    assert.throws(() => m.edit('A', code), /코드/);
  }
  assert.equal(m.student('A').draft, seed);
  m.edit('A', '');
  assert.throws(() => m.submit('A', '', score()), /코드/);
  for (let i = 2; i <= 30; i++) assert.equal(retry(m, seed, score()).number, i);
  assert.throws(() => retry(m, solution, perfect()), /30회/);
  assert.equal(m.student('A').latest.number, 30);
  assert.equal(m.student('B').attempts.length, 1);
});

test('line comparison aligns inserts and removals, with original and new line numbers', () => {
  const model = guided('a\r\nb\r\nc\r\nd');
  retry(model, 'a\nc\nx\ny\nd', score());
  const result = model.followup('A');
  assert.equal(result.delta, 0);
  assert.deepEqual(plain(result.diff.lines).map(({kind, text, oldLine, newLine}) => [kind,text,oldLine,newLine]), [
    ['same','a',1,1], ['remove','b',2,null], ['same','c',3,2],
    ['add','x',null,3], ['add','y',null,4], ['same','d',4,5],
  ]);
  assert.equal(result.diff.truncated, false);
});

test('large pastes show the first change, without fictitious shifts at the window edge', () => {
  const prefix = '\n'.repeat(20000);
  const tail = Array.from({length:200}, (_, i) => String(i)).join('\n');
  const a = prefix + tail, b = prefix + 'extra\n' + tail;
  for (const [before, after, kind] of [[a,b,'add'],[b,a,'remove']]) {
    const model = guided(before);
    retry(model, after, score());
    const {lines, truncated} = model.followup('A').diff;
    assert.equal(truncated, true);
    assert.ok(lines.length <= 320);
    assert.deepEqual(plain(lines.filter(row => row.kind !== 'same')), [
      {kind, text:'extra', oldLine:kind === 'add' ? null : 20001, newLine:kind === 'remove' ? null : 20001},
    ]);
  }
});
