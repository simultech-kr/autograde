'use strict';
const { test } = require('node:test');
const assert = require('node:assert/strict');
const { createHash, webcrypto } = require('node:crypto');
const { readFileSync } = require('node:fs');
const { resolve } = require('node:path');
const { runInNewContext } = require('node:vm');

const source = readFileSync(resolve(__dirname, '../../src/autograde/workshops/semester/reconcile.js'), 'utf8');
const { compare } = runInNewContext(source + '\nSemesterCheck', { crypto: webcrypto, TextDecoder, TextEncoder });
const digest = s => createHash('sha256').update(s).digest('hex');
const part = s => s + '-' + digest(s).slice(0, 12);
const student = 'students/' + part('0001');
const dir = student + '/' + part('draft_0') + '-v1';
const stamp = '2026-10-10T02:03:04.000000Z';
const file = { path: dir + '/main.py', size: 1, sha256: 'sha256:' + digest('0') };

function archive(titles, csv, score = 0) {
  const assignments = titles.map((title, i) => ({
    assignment_key: 'draft_' + i, assignment_id: 'a' + i, title, max_score: 10,
    release_id: 'r1', rubric_version: 'v1'
  }));
  const latest = { submission_id: 's1', received_at: stamp, state: 'published', status: '결과 공개', has_receipt: true };
  const cells = assignments.map(({ rubric_version, ...column }, i) => ({
    ...column, needs_review: false,
    ...(i === 0 ? { ...latest, latest, receipt_id: 'receipt', version: 1, score,
      source_digest: 'sha256:' + digest('source'), directory: dir } :
    { latest: null, has_receipt: false, received_at: null, state: 'unsubmitted', status: '미제출',
      receipt_id: null, version: null, score: null, submission_id: null, source_digest: null, directory: null })
  }));
  const manifest = {
    schema: 'autograde.semester-submissions.v1', policy: 'latest', snapshot_id: digest('snapshot'),
    course_key: 'course', as_of: stamp, assignments, review_count: 0, review_students: 0,
    students: [{ student_key: '0001', name: '@Kim', active: true, review_count: 0, directory: student,
      cells, total: titles.length === 1 ? score : null, total_max: titles.length * 10 }],
    file_inventory: { schema: 'autograde.semester-files.v1', files: [file] }
  };
  return { csv: Buffer.from(csv), manifest: Buffer.from(JSON.stringify(manifest)),
    directories: new Set([student, dir]), files: new Map([[file.path, file]]) };
}

test('score headers follow escaped titles in order, including reserved and conflicting names', async () => {
  const titles = ['Week06 Command, Adaptor, Facade', 'a', 'a', 'a (2)', '이름', '학번', '총점', '=x', "'=x"];
  const header = '\ufeff학번,이름,"Week06 Command, Adaptor, Facade",a,a (2),a (2) (2),이름 (2),학번 (2),총점 (2),\'=x,\'=x (2),총점\r\n';
  const csv = header + "0001,'@Kim,0.0" + ','.repeat(titles.length) + '\r\n';
  const a = archive(titles, csv);
  const result = await compare(a.csv, a);
  assert.equal(result.missing, 8);
  assert.equal(result.unscored, 8);
  assert.equal(result.unsettled, 1);
  assert.equal(result.verified, true);
  for (const changed of [csv.replace('a (2) (2)', 'a (2)'), csv.replace("'=x", '=x'),
      csv.replace('0.0,', ',0.0'), csv.replace(',\r\n', ',0.0\r\n')]) {
    const wrong = archive(titles, changed);
    await assert.rejects(compare(wrong.csv, wrong), { message: 'grades' });
  }
});

test('compact rows retain exact scores and totals, source inventory and receipt checks', async () => {
  const csv = "\ufeff학번,이름,실습,총점\r\n0001,'@Kim,7.375,7.375\r\n";
  const a = archive(['실습'], csv, 7.375);
  const result = await compare(a.csv, a);
  assert.equal(result.submissions, 1);
  assert.equal(result.unsettled, 0);
  for (const changed of [csv.replace('실습', '실습 [draft_0] 점수'), csv.replace('7.375,', '7.374,'),
      csv.replace('7.375\r', '7.374\r'), csv.replace("'@Kim", '@Kim'), csv.replace('0001', '0002')]) {
    const wrong = archive(['실습'], changed, 7.375);
    await assert.rejects(compare(wrong.csv, wrong), { message: 'grades' });
    await assert.rejects(compare(a.csv, wrong), { message: 'pair' });
  }
  const changed = JSON.parse(a.manifest);
  changed.students[0].cells[0].latest.status = '채점 대기';
  await assert.rejects(compare(a.csv, { ...a, manifest: Buffer.from(JSON.stringify(changed)) }), { message: 'manifest' });
  a.files.set(file.path, { ...file, sha256: 'sha256:' + digest('1') });
  await assert.rejects(compare(a.csv, a), { message: 'source' });
});
