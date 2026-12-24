import type { PracticeExample } from "./types";

function validText(value: unknown, bytes: number): value is string {
  // Reject invalid UTF-16 before Node could encode an unpaired surrogate as U+FFFD.
  return typeof value === "string" && Buffer.byteLength(value) <= bytes && !/[\0\r\ud800-\udfff]/u.test(value);
}

/** Optional public data. A bad item disables examples without blocking assignment receipt. */
export function parsePracticeExamples(environment: string | undefined, raw: unknown): readonly PracticeExample[] | undefined {
  if (environment !== "python-3.12" || !Array.isArray(raw) || raw.length < 1 || raw.length > 5) return undefined;
  const examples: PracticeExample[] = [];
  for (const item of raw) {
    if (!item || typeof item !== "object" || Array.isArray(item) || Object.keys(item).length !== 3 ||
        !Object.hasOwn(item, "title") || !Object.hasOwn(item, "input") || !Object.hasOwn(item, "output")) return undefined;
    const { title, input, output } = item as Record<string, unknown>;
    if (!validText(title, 800) || [...title].length > 200 || !validText(input, 4096) || !validText(output, 4096)) return undefined;
    examples.push({ title, input, output });
  }
  return examples;
}

function trailingNewlines(text: string): number {
  let end = text.length;
  while (end && text[end - 1] === "\n") end--;
  return text.length - end;
}

/** Match the assignment grader. Only CRLF is normalized, never spaces or final newlines. */
export function comparePracticeOutput(stdout: string, expected: string): { match: boolean; feedback: string } {
  const actual = stdout.replace(/\r\n/g, "\n");
  const wanted = expected.replace(/\r\n/g, "\n");
  if (actual === wanted) return { match: true, feedback: "이 예제의 출력이 일치합니다. 공식 채점은 제출 후 진행됩니다." };
  const last = trailingNewlines(actual), expectedLast = trailingNewlines(wanted);
  if (actual.slice(0, actual.length - last) === wanted.slice(0, wanted.length - expectedLast)) {
    return { match: false, feedback: "마지막 줄바꿈 수가 다릅니다. 예상 " + expectedLast + "회, 실제 " + last +
      "회입니다. print()의 end 값과 추가 줄바꿈을 확인하세요." };
  }
  if (!actual) return { match: false, feedback: "출력이 없습니다. 계산한 값을 print()로 출력했는지 확인하세요." };
  if (!wanted) return { match: false, feedback: "출력이 없어야 합니다. 입력 안내 문구와 디버깅용 print()를 확인하세요." };
  const lines = actual.split("\n"), expectedLines = wanted.split("\n");
  let index = 0;
  while (lines[index] === expectedLines[index]) index++;
  const line = lines[index], reference = expectedLines[index];
  const prefix = (index + 1) + "번째 줄";
  if (line === undefined || reference === undefined) {
    return { match: false, feedback: prefix + (line === undefined ? "부터 출력이 부족합니다." : "부터 불필요한 출력이 있습니다.") };
  }
  if (line.replace(/[ \t]/g, "") === reference.replace(/[ \t]/g, "")) {
    return { match: false, feedback: prefix + "의 공백 또는 탭이 다릅니다. 줄 앞뒤의 공백과 print()의 sep 값을 확인하세요." };
  }
  const characters = [...line], expectedCharacters = [...reference];
  let offset = 0;
  while (characters[offset] === expectedCharacters[offset]) offset++;
  return { match: false, feedback: prefix + " " + (offset + 1) +
    "번째 문자부터 다릅니다. 값, 대소문자, 입력 안내 문구를 확인하세요." };
}
