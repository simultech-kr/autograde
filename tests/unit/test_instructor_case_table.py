"""Exercise the exact TSV source used by the instructor editor without a DOM or server."""

import shutil
import subprocess

import pytest

from autograde.instructor_case_table import SCRIPT


def run_node(test):
    node = shutil.which("node")
    if not node:
        pytest.skip("Node.js is required for the browser parser")
    result = subprocess.run(
        [node, "-"], input="const assert = require('node:assert/strict');\n" + SCRIPT + test,
        text=True, encoding="utf-8", capture_output=True, timeout=10,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert not result.stdout and not result.stderr


def test_spreadsheet_rows_preserve_data_and_only_add_requested_output_newline():
    run_node(r'''
const header = '제목\t입력\t예상 출력\t배점';
const basic = '기본\t 42 \t 007 \t0.50';
const expected = {title: '기본', input: ' 42 ', output: ' 007 ', weight: '0.50', evaluation: '', hint: ''};
assert.deepEqual(parseCaseTable(basic, false), [expected]);
assert.deepEqual(parseCaseTable('\ufeff' + header + '\r\n' + basic + '\r\n', true),
                 [{...expected, output: ' 007 \n'}]);
assert.deepEqual(parseCaseTable(header + '\t평가 요소\n' + basic + '\t범위', false),
                 [{...expected, evaluation: '범위'}]);
const verbose = '케이스 제목\t입력\t예상 출력\t배점\t학생 공개 평가 요소\t학생용 수정 가이드';
const cells = '문자열\t"left\t""middle""\r\nright"\t"답\r\n\r\n"\t10000\t"가\r\n나"\t"""표시"""';
assert.deepEqual(parseCaseTable(verbose + '\r\n' + cells + '\r\n빈 칸\t\t\t1\t\t', true), [
  {title: '문자열', input: 'left\t"middle"\nright', output: '답\n\n', weight: '10000',
   evaluation: '가\n나', hint: '"표시"'},
  {title: '빈 칸', input: '', output: '', weight: '1', evaluation: '', hint: ''},
]);
assert.deepEqual(parseCaseTable('기본\t"<b>"\t\\n\t0.50', true),
                 [{...expected, input: '<b>', output: '\\n\n'}]);
assert.equal(parseCaseTable('제목\t입력\t예상 출력\t1', false)[0].title, '제목');
''')


def test_malformed_or_ambiguous_pastes_fail_as_a_unit_without_echoing_cell_values():
    run_node(r'''
const header = '제목\t입력\t예상 출력\t배점';
const first = header + '\n정상\t"첫 줄\n둘째 줄"\t답\t5\n';
const invalid = (table, row, reason) => {
  assert.throws(() => parseCaseTable(table, false),
    e => e.message.startsWith(row + '행') && reason.test(e.message) && !e.message.includes('SECRET'));
};
invalid('', 1, /열/);
invalid(header + '\n', 2, /테스트/);
invalid('이름,SECRET,출력,4', 1, /탭/);
invalid(first + 'SECRET\t\t', 3, /열/);
invalid(first + 'SECRET\t\t\t2\t다섯', 3, /4열/);
invalid(first + 'SECRET\t\t\t2\t\t\t공개', 3, /6열/);
invalid(first + 'SECRET\t"x\ny\t\t12\n', 3, /큰따옴표/);
invalid(first + 'SECRET\t"x"y\t\t12', 3, /큰따옴표/);
invalid(first + 'SECRET\tx"y\t\t12', 3, /큰따옴표/);
invalid(first + '"SECRET\n가"\t\t\t2', 3, /제목/);
invalid(first + '   \tSECRET\t\t2', 3, /제목/);
for (const control of ['\0', '\x1f', '\r', '\x7f', '\ud800']) {
  invalid(first + 'SECRET\t"' + control + '"\t\t1', 3, /문자/);
}
for (const score of ['', '0', '-3', '10000.5', '1e2', 'NaN', 'Infinity', '0xff', '1,200', '4.', '=1+2']) {
  invalid(first + 'SECRET\t값\t결과\t' + score, 3, /배점/);
}
''')


def test_spreadsheet_limits_count_rows_utf8_bytes_and_unicode_code_points_separately():
    run_node(r'''
const header = '제목\t입력\t예상 출력\t배점\t평가 요소\t힌트\n';
const title = '😀'.repeat(200);
const feedback = '가'.repeat(2048);
const row = (label, evaluation, hint) => [label, '', '', '20', evaluation, hint].join('\t');
const valid = row(title, feedback, feedback);
assert.equal(parseCaseTable(header + valid, true)[0].title, title);
assert.throws(() => parseCaseTable(row(title + 'x', '', '')), /1행.*제목/);
assert.throws(() => parseCaseTable(row(title, feedback + 'x', '')), /1행.*평가 요소/);
assert.throws(() => parseCaseTable(row(title, '', feedback + 'x')), /1행.*힌트/);
const fifty = header + (row('제목', '', '') + '\n').repeat(50);
assert.equal(parseCaseTable(fifty).length, 50);
assert.throws(() => parseCaseTable(fifty + valid), /52행.*50개/);
const limit = 'x\t' + '한'.repeat(21843) + 'ab\t\t1';
assert.equal(Buffer.byteLength(limit), 65536);
assert.equal(parseCaseTable(limit).length, 1);
assert.throws(() => parseCaseTable(limit + '\n'), /64 KiB/);
assert.throws(() => parseCaseTable('a'.repeat(65537)), /64 KiB/);
''')
