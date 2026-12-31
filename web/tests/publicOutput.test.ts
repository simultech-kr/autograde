import assert from "node:assert/strict";
import test from "node:test";
import {comparePublicOutput, outputKind} from "../src/features/student/publicOutput.ts";

test("the portal and grader normalize CRLF only", () => {
  assert.equal(comparePublicOutput("", ""), null);
  assert.equal(comparePublicOutput("가\r\n나\n", "가\n나\r\n"), null);
  assert.equal(comparePublicOutput("가\r나", "가\n나")?.label, "첫 차이 1행 2열 · 예상 캐리지 리턴(CR) / 실제 줄바꿈.");
  assert.equal(comparePublicOutput("1\n", "1")?.label, "첫 차이 1행 2열 · 예상 줄바꿈 / 실제 출력 끝(누락).");
  assert.equal(comparePublicOutput("1\n", "1\n\n")?.label, "첫 차이 2행 1열 · 예상 출력 끝 / 실제 빈 줄 추가.");
  assert.equal(comparePublicOutput("1 ", "1")?.label, "첫 차이 1행 2열 · 예상 공백 / 실제 출력 끝(누락).");
  assert.equal(comparePublicOutput("1", "1\t")?.label, "첫 차이 1행 2열 · 예상 출력 끝 / 실제 탭 추가.");
});

test("Unicode offsets count code points through CRLF, emoji and combining marks", () => {
  const prefix = "한🎓\n🧑‍💻a\u0301";
  const result = comparePublicOutput(prefix + "가", prefix.replace("\n", "\r\n") + "나");
  assert.ok(result);
  assert.equal(result.line, 2);
  assert.equal(result.column, 6);
  assert.equal(result.offset, 8);
  assert.equal(result.label, "첫 차이 2행 6열 · 서로 다른 글자.");
  const long = comparePublicOutput("가".repeat(420) + "\n", "가".repeat(409) + "!" + "가".repeat(10) + "\n");
  assert.equal(long?.offset, 409);
  assert.equal(long?.label, "첫 차이 1행 410열 · 예상 글자 / 실제 기호.");
});

test("the mark and hint use fixed character categories, including invisible characters", () => {
  const chars: [string | undefined, string][] = [
    [undefined, "출력 끝"], ["\n", "빈 줄"], [" ", "공백"], ["\t", "탭"], ["\r", "캐리지 리턴(CR)"],
    ["\x1f", "특수 공백"], ["\u00a0", "특수 공백"], ["\f", "특수 공백"], ["\u200b", "제어 문자"],
    ["\x00", "제어 문자"], ["１", "숫자"], ["①", "기호"], ["🎓", "기호"], ["λ", "소문자"],
    ["A", "대문자"], ["한", "글자"],
  ];
  for (const [ch, category] of chars) assert.equal(outputKind(ch, 1), category);
  assert.equal(outputKind("\n", 2), "줄바꿈");
  const result = comparePublicOutput("<script>public_answer</script>", "<img src='student_secret'>");
  assert.ok(result);
  assert.doesNotMatch(JSON.stringify(result), /[<>]|public_answer|student_secret|script|img/);
});

test("the first differing public line guides the next edit", () => {
  const pairs = [
    ["x", "", "출력이 없습니다"], ["", "x", "출력이 없어야 합니다"],
    ["x\n\n", "x", "예상 2회, 실제 0회"], ["x\n", "x\n\n\n", "예상 1회, 실제 3회"],
    ["a\nb\n", "a", "출력이 부족합니다"], ["a\nb", "a\n", "출력이 부족합니다"],
    ["a\n", "a\nb", "불필요한 출력"], ["a", "a\nb\n", "불필요한 출력"],
    ["x y", "x\ty", "공백 또는 탭"], ["0\n", "0 \n", "공백 또는 탭"],
    ["abc", "Abc", "대소문자가 다릅니다"], ["1\n-2", "1\n+2", "정수 값"],
    ["3", "3.0", "소수점"], ["3\n", "값: 3\n", "안내 문구"], ["x", "y", "출력 순서"],
  ];
  for (const [expected, actual, hint] of pairs) {
    assert.ok(comparePublicOutput(expected, actual)?.advice.includes(hint), JSON.stringify([expected, actual, hint]));
  }
});

test("a long run of internal line breaks still locates the last line", () => {
  const prefix = "\n".repeat(8191);
  const result = comparePublicOutput(prefix + "1", prefix + "2");
  assert.equal(result?.label, "첫 차이 8192행 1열 · 서로 다른 숫자.");
  assert.equal(result?.offset, 8191);
  assert.match(result!.advice, /정수 값/);
});
