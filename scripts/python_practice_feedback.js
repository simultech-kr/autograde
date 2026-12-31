// Feedback is calculated only from the current public example and its
// normalized stdout. Count Unicode code points as the Python grader does.
function outputKind(ch, column) {
  if (ch === undefined) return "출력 끝";
  if (ch === "\n") return column === 1 ? "빈 줄" : "줄바꿈";
  if (ch === " ") return "공백";
  if (ch === "\t") return "탭";
  if (ch === "\r") return "캐리지 리턴(CR)";
  if (/[\p{White_Space}\u001c-\u001f]/u.test(ch)) return "특수 공백";
  if (/\p{Decimal_Number}/u.test(ch)) return "숫자";
  if (/\p{Uppercase}/u.test(ch)) return "대문자";
  if (/\p{Lowercase}/u.test(ch)) return "소문자";
  if (/\p{Letter}/u.test(ch)) return "글자";
  return /[\p{C}\p{Z}]/u.test(ch) ? "제어 문자" : "기호";
}

function practiceAdvice(actual, expected, line) {
  if (!actual) return "출력이 없습니다. 계산한 값을 print()로 출력했는지 확인하세요.";
  if (!expected) return "출력이 없어야 합니다. 안내 문구나 디버깅용 print()를 확인하세요.";
  if (actual.replace(/\n+$/,"") === expected.replace(/\n+$/,"")) {
    return "마지막 줄바꿈 수가 다릅니다. 예상 "+trailing(expected)+"회, 실제 "+trailing(actual)+
      "회입니다. print()의 end 값과 추가 줄바꿈을 확인하세요.";
  }
  const left = actual.replace(/\n$/,"").split("\n")[line-1];
  const right = expected.replace(/\n$/,"").split("\n")[line-1];
  if (left === undefined || (left === right && expected.startsWith(actual))) return "출력이 부족합니다. 반복 횟수와 print()의 위치를 확인하세요.";
  if (right === undefined || left === right) return "불필요한 출력이 있습니다. 반복 횟수와 print()의 위치를 확인하세요.";
  if (left.replace(/[ \t]/g,"") === right.replace(/[ \t]/g,"")) {
    return "공백 또는 탭이 다릅니다. 줄 앞뒤의 공백과 print()의 sep 값을 확인하세요.";
  }
  if (left.toLowerCase() === right.toLowerCase()) {
    return "대소문자가 다릅니다. 출력할 문자열의 대문자와 소문자를 확인하세요.";
  }
  if (/^[+-]?[0-9]+$/.test(right.trim())) {
    if (/^[+-]?[0-9]+$/.test(left.trim())) return "정수 값이 다릅니다. 공개 입력으로 계산 과정을 한 단계씩 확인하세요.";
    if (/^[+-]?[0-9]*\.[0-9]+$/.test(left.trim())) return "소수점이 있습니다. 정수 형식과 문제의 나눗셈 규칙을 확인하세요.";
  }
  if (right && left.endsWith(right) && /[:?]$/.test(left.slice(0,-right.length).trimEnd())) {
    return "기대 출력 앞에 문구가 있습니다. input()과 print()의 안내 문구를 확인하세요.";
  }
  return "공개 예제의 값과 대소문자, 출력 순서를 비교하세요.";
}

function difference(item, result) {
  const expected = normalized(item.output), actual = normalized(result.stdout);
  if (actual === expected) return "";
  const a = Array.from(actual), b = Array.from(expected);
  let i = 0, line = 1, column = 1;
  while (i < a.length && a[i] === b[i]) {
    if (a[i] === "\n") { line++; column = 1; }
    else column++;
    i++;
  }
  const wanted = outputKind(b[i], column), got = outputKind(a[i], column);
  const label = wanted === got ? "서로 다른 "+wanted :
    i === a.length ? "예상 "+wanted+" / 실제 출력 끝(누락)" :
    i === b.length ? "예상 출력 끝 / 실제 "+got+" 추가" : "예상 "+wanted+" / 실제 "+got;
  return {label:"첫 차이 "+line+"행 "+column+"열 · "+label+".",
          advice:practiceAdvice(actual, expected, line), offset:i, column};
}

function markDifference(id, info) {
  const box = $(id), chars = Array.from(box.textContent);
  const ch = chars[info.offset];
  const kind = outputKind(ch, info.column);
  const marker = element("mark", ch || "");
  marker.title = "첫 차이 · "+kind;
  if (["줄바꿈","빈 줄","출력 끝","공백","탭","특수 공백","제어 문자","캐리지 리턴(CR)"].includes(kind)) {
    marker.dataset.note = ch === undefined ? "끝" : ch === "\r" ? "CR" : kind;
  }
  box.replaceChildren(chars.slice(0,info.offset).join(""), marker, chars.slice(info.offset+1).join(""));
}

// Scroll the two output panes only. Preserve page position and keyboard focus.
function revealDifferences() {
  for (const id of ["expected","actual"]) {
    const box = $(id), mark = box.querySelector("mark");
    if (!mark) continue;
    const bounds = box.getBoundingClientRect(), pos = mark.getClientRects()[0];
    if (!pos) continue;
    box.scrollTop += pos.top - bounds.top - (box.clientHeight - pos.height) / 2;
    box.scrollLeft += pos.left - bounds.left - (box.clientWidth - pos.width) / 2;
  }
}

// Only the existing public output is marked, never interpreted as HTML.
function renderFeedback(kind, info, item, result) {
  const node = $("feedback");
  if (typeof info === "string") {
    $("expected").scrollTop = $("actual").scrollTop = 0;
    return tone(node,kind,info);
  }
  node.dataset.tone = kind;
  node.replaceChildren(element("strong",info.label), element("br"), info.advice);
  if (item.output) markDifference("expected",info);
  if (result.stdout) markDifference("actual",info);
  revealDifferences();
}
window.addEventListener("resize",revealDifferences);
