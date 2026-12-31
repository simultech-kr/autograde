'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {resolve} = require('node:path');
const {runInNewContext} = require('node:vm');

const read = file => readFileSync(resolve(__dirname, '../..', file), 'utf8');
const {workshopTrials, rehearsalScore} = runInNewContext([
  read('scripts/faculty_tryout/rehearsal_score.js'),
  read('scripts/faculty_tryout/feedback-workshop-trials.js'),
  '({workshopTrials, rehearsalScore})',
].join('\n'), {}, {timeout:1000});

// Independent arithmetic for the initial Python floor division and the
// corrected (extra_minutes + 9) // 10, both capped at 3,000 won.
function run(tests, corrected) {
  const rows = tests.map(({input}) => {
    const extra = Math.max(0, Number(input) - 30);
    const blocks = corrected ? Math.ceil(extra / 10) : Math.floor(extra / 10);
    return {stdout:Math.min(blocks * 500, 3000) + '\n', error:'', line:null};
  });
  return rehearsalScore(tests, rows);
}

test('three ordered pairs teach rounding, free time and the price ceiling with exact Python I/O', () => {
  const pairs = JSON.parse(JSON.stringify(workshopTrials()));
  assert.equal(pairs.length, 3);
  const examples = [
    {minutes:[40,41], initial:[500,500], expected:[500,1000]},
    {minutes:[30,31], initial:[0,0], expected:[0,500]},
    {minutes:[90,91], initial:[3000,3000], expected:[3000,3000]},
  ];
  for (const [i, {minutes, initial, expected}] of examples.entries()) {
    const {prompt, explanation, tests} = pairs[i];
    assert.match(prompt, /\S/);
    assert.match(explanation, /\S/);
    assert.deepEqual(tests, minutes.map((n, j) => ({
      input:n + '\n', output:expected[j] + '\n', weight:1,
    })));
    for (const [corrected, outputs] of [[false,initial], [true,expected]]) {
      const grade = run(tests, corrected);
      const matches = outputs.map((n, j) => n === expected[j]);
      assert.deepEqual(Array.from(grade.results, r => r.stdout), outputs.map(n => n + '\n'));
      assert.deepEqual(Array.from(grade.results, r => r.match), matches);
      assert.equal(grade.passed, matches.filter(Boolean).length);
      assert.equal(grade.points, grade.passed);
      assert.equal(grade.maximum, 2);
    }
  }
});

test('example pairs are separate from the five-test assignment baseline of 60 then 100', () => {
  const {tests} = JSON.parse(read('src/autograde/workshops/python_bicycle/instructor/tests.json'));
  const initial = run(tests, false);
  assert.deepEqual(Array.from(initial.results, r => r.match), [true,true,false,false,true]);
  assert.deepEqual([initial.points,initial.maximum,initial.passed], [60,100,3]);
  for (const pair of workshopTrials()) run(pair.tests, true);
  assert.deepEqual(run(tests, false), initial);
  const corrected = run(tests, true);
  assert.deepEqual([corrected.points,corrected.maximum,corrected.passed], [100,100,5]);
});
