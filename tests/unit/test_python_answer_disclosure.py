"""Exercise disclosure checks in the same JS used to build the instructor editor."""
import shutil
import subprocess

import pytest

from autograde import python_faculty


def studio_check(test):
    node = shutil.which("node")
    if not node:
        pytest.skip("Requires Node.js to run instructor editor checks")
    code = python_faculty.render().decode().split("<script>")[1].split("function step(")[0]
    harness = r"""
const assert = require("node:assert/strict");
const answer = "print(sum(map(int, input().split())))";
function example(){
  const d = structuredClone(lessons[0]);
  d.solution = "# 교수자 답안\n"+answer+"\n";
  return d;
}
function forbidden(d, field, what){
  assert.throws(()=>validate(d), err=>
    err.message.startsWith(field+"에 "+what) &&
    !err.message.includes(answer) && !err.message.includes("-10 1"));
}
"""
    subprocess.run([node, "-"], input=(code + harness + test).encode(), timeout=15, check=True)


def test_single_statement_and_copied_multiline_solutions_in_public_material():
    studio_check(r"""
    for(const [key, label, format] of [
      ["title", "과제명", "수업 예시 · %"],
      ["task", "문제 설명", "풀이\n~~~python\n%\n~~~"],
      ["task", "문제 설명", "확인 «%»을 실행합니다."],
      ["starter", "시작 코드", "# %\nx = 1\n"],
      ["starter", "시작 코드", "x = 1  # 참고 %\n"],
    ]){
      const d = example();
      d[key] = format.replace("%",answer);
      forbidden(d,label,"정답 코드");
    }
    const plain = example();
    plain.solution = "print(42)\n";
    plain.task = "예시 print(42) 실행";
    forbidden(plain,"문제 설명","정답 코드");
    const multi = example();
    multi.solution = "x = int(input())\n# comment\nprint(x + 1)\n";
    multi.task += "\n  # x = int(input())\n\n# print(x + 1)\n";
    forbidden(multi,"문제 설명","정답 코드");
    """)


def test_feedback_lengths_match_python_slice_without_cutting_unicode_or_grading_data():
    studio_check(r"""
    for(const n of [0,399,400,401,8192]){
      const raw="🌱".repeat(n);
      assert.deepEqual(feedbackExample(raw),{
        visible:"🌱".repeat(Math.min(n,400)),length:n,shortened:n>400
      });
    }
    """)


def test_exact_field_reported_including_feedback_on_hidden_cases():
    studio_check(r"""
    for(const [key, label] of Object.entries({
      title:"제목",input:"입력",output:"예상 출력",hint:"힌트",evaluation:"평가 요소",
    })){
      for(const i of (key==="hint" || key==="evaluation" ? [0,1] : [0])){
        const d = example();
        d.tests[i][key] = "예시: "+String.fromCharCode(96)+answer+String.fromCharCode(96);
        forbidden(d,"항목 "+(i+1)+" · "+label,"정답 코드");
      }
    }
    """)


def test_private_input_literal_punctuation_line_breaks_and_adjacent_prose():
    studio_check(r"""
    for(const [input, hint] of [
      ["-10 1\n", "테스트 -10 1 연습"],
      ["-10 1\n", "테스트(-10 1)을 추가하세요."],
      ["-10 1\n", "입력=-10 1을 처리하세요."],
      ["830 723\n031 547\n", "# 830 723\n# 031 547"],
      ["hidden12345\n", "숨긴 입력\nhidden12345\n"],
      ["[x.+(ab)?$\\ 7\n", "이 패턴 [x.+(ab)?$\\ 7 확인"],
    ]){
      const d = example();
      d.tests[1].input = input;
      d.tests[1].hint = hint;
      forbidden(d,"항목 2 · 힌트","비공개 입력");
    }
    """)


def test_fragments_small_values_and_distinct_examples_still_work():
    studio_check(r"""
    assert.equal(lessons.length,12);
    for(const lesson of lessons)validate(lesson);
    for(const fragment of ["input()", "import collections", "from helpers import work", "x = 1", "print()"]){
      const d = example();
      d.solution = fragment;
      d.task += "\n"+fragment;
      checkDisclosure(d);
    }
    const d = example();
    d.task += "\nmy"+answer+"\n-10 100\n-10 1.5\n-10 1e3\n2\n문장 안 hidden12345\n";
    d.tests[0].input = "5 -10 1 2\n";
    d.tests[0].output = "-10 1 2\n";
    d.tests[1].title = answer;
    d.tests[1].output = answer;
    d.tests.push({...d.tests[1],input:"2\n"});
    d.tests.push({...d.tests[1],input:"hidden12345\n"});
    validate(d);
    """)


def test_hiding_bicycle_example_requires_removing_its_table_row_or_restoring_visibility():
    studio_check(r"""
    const d = structuredClone(lessons.find(item=>item.key==="bicycle"));
    const test = d.tests[2];
    assert.equal(test.input.trim(),"31");
    assert.equal(test.output.trim(),"500");
    test.public = false;
    delete test.practice;
    for(const check of [checkDisclosure, validate]){
      assert.throws(()=>check(d), e=>e.message.startsWith("문제 설명에 비공개 입력") &&
        e.message.includes("26행") && e.message.includes("항목 3") &&
        !e.message.includes("31") && !e.message.includes("500"));
    }
    test.public = true;
    validate(d);
    test.public = false;
    d.task = d.task.split("\n").filter(row=>!row.includes("`31`")).join("\n");
    validate(d);
    """)


def test_hidden_pairs_require_matching_columns_and_values_in_the_same_table_row():
    studio_check(r"""
    const d = example();
    Object.assign(d.tests[1],{input:"31\n",output:"500\n"});
    for(const [key, format] of [
      ["starter","# 예제 입력 | 예시 예상 출력\n# :--- | ---:\n# 31 | 500\n"],
      ["task","Expected Output | Reason | INPUT\r\n--- | :---: | ---\r\n`500` | 확인 | `31`"],
      ["task","| 입력 | 예상 출력 |\n| --- | --- |\n|31|500|"],
    ]){
      const copy = structuredClone(d);
      copy[key] += "\n"+format;
      assert.throws(()=>checkDisclosure(copy),/비공개 입력/);
      copy[key] = copy[key].replace(/\r\n/g,"\n"); // textarea line endings
      forbidden(copy,key==="starter"?"시작 코드":"문제 설명","비공개 입력");
    }
    d.tests[1].hint="Input|output\n---|---\n31|500";
    forbidden(d,"항목 2 · 힌트","비공개 입력");
    d.tests[1].hint="31분을 초과하면 500원을 더하세요.";
    d.task += "\n31 | 500\n일 | 요금\n--- | ---\n31 | 500\n\n"
      +"입력 | 출력\n--- | ---\n31 | 5000\n131 | 500\n31 | 500.0\n500 | 31\n"
      +"\n31 | 500\n입력 | 출력\n31 | 500\n";
    validate(d);
    """)
