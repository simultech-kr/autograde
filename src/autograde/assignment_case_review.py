"""Instructor-only checks on the stored fixed-stdio tests, never on student code."""
from __future__ import annotations

from decimal import Decimal
import io
from math import fsum
import re

from .assignment_admin_grader import OUTPUT_LIMIT


_BICYCLE_POINTS = "공개 예시 세 개와 비공개 테스트 두 개가 각각 20점입니다."
_TOTAL_LINE = re.compile(r"총점은[ \t]+([0-9]+(?:\.[0-9]{1,8})?)점입니다\.")


def description_score_warning(document, description):
    """Compare only explicit, known score statements, never infer rules from prose."""
    tests = document.get("tests")
    if not tests or document.get("language") != "python" or document.get("mode") != "direct":
        return ""
    public = sum(t["public"] for t in tests)
    private = len(tests) - public
    # The text and teacher-entered weights are decimal. 0.1 + 0.2 is 0.3 here.
    total = sum(Decimal(str(t["weight"])) for t in tests)
    reasons = []
    if _BICYCLE_POINTS in description and (
            public != 3 or private != 2 or any(t["weight"] != 20 for t in tests)):
        reasons.append("공개 3개·비공개 2개에 각각 20점이라는 안내")
    for line in description.splitlines():
        match = _TOTAL_LINE.fullmatch(line.strip())
        if not match:
            continue
        # At most 50 × 10,000 points, one decimal separator and eight places.
        amount = match[1].lstrip("0") or "0"
        if len(amount) > 15 or Decimal(amount) != total:
            reasons.append("총점 안내")
            break
    if not reasons:
        return ""
    return ("문제 설명의 " + " 및 ".join(reasons) + "가 실제 배점과 다릅니다. "
            f"저장한 기준은 공개 {public}개 · 비공개 {private}개 · 총점 {total.normalize():f}점입니다. "
            "문제 설명을 채점 기준에 맞게 수정해 저장하세요.")


def example_table_rows(text, *, literal_only=False):
    """Read explicitly labelled I/O columns, retaining line numbers for corrections.

    The disclosure check also scans commented tables and code. For a grading
    conflict, require an unambiguous Markdown table with literal values.
    """
    def value(cell):
        if len(cell) >= 2 and cell.startswith("`") and cell.endswith("`"):
            return cell[1:-1].strip()
        return cell

    def literal(cell):
        if cell.startswith("`") and cell.endswith("`"):
            return len(cell) > 2 and "`" not in cell[1:-1] and cell[1:-1] == value(cell)
        return bool(re.fullmatch(r"[\w.+-]+(?: [\w.+-]+)*", cell))

    # Read one row at a time. Public fields can include large supplementary documents.
    header = columns = fence = None
    for number, line in enumerate(io.StringIO(text, newline=None), 1):
        if literal_only:
            marker = re.match(r"^ {0,3}(`{3,}|~{3,})", line)
            if fence:
                if marker and marker[1].startswith(fence) and not line[marker.end():].strip():
                    fence = None
                continue
            if marker:
                fence = marker[1]
                header = columns = None
                continue
            if line.startswith(("    ", "\t")) or line.lstrip().startswith(("#", ">")) or "\\|" in line:
                header = columns = None
                continue
        if "|" not in line:
            header = columns = None
            continue
        row = line.strip().removeprefix("#").lstrip().removeprefix("|").removesuffix("|")
        cells = [cell.strip() for cell in row.split("|")]
        if header and len(cells) == header[2] and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells):
            columns, header = header, None
            continue
        if columns and max(columns[:2]) < len(cells):
            stdin, stdout = cells[columns[0]], cells[columns[1]]
            if not literal_only or (len(cells) == columns[2] and literal(stdin) and literal(stdout)):
                yield number, value(stdin), value(stdout)
        names = ["".join(value(cell).lower().split()) for cell in cells]
        inputs = [i for i, name in enumerate(names) if re.fullmatch(r"(?:예제|예시)?입력|input", name)]
        outputs = [i for i, name in enumerate(names)
                   if re.fullmatch(r"(?:예제|예시)?(?:예상)?출력|(?:expected)?output", name)]
        header = None
        if inputs and outputs and (not literal_only or len(inputs) == len(outputs) == 1):
            header = (inputs[0], outputs[0], len(cells))


def description_warning(document, description):
    """Compare only explicit claims in the effective student-facing description."""
    warning = description_score_warning(document, description)
    if (warning or "|" not in description or document.get("language") != "python"
            or document.get("mode") != "direct"):
        return warning
    examples = {}
    for index, test in enumerate(document.get("tests") or (), 1):
        if test.get("public") is not True or test.get("practice") is not True:
            continue
        # A one-line table cannot express terminal LF, multiline data or padding.
        stdin, stdout = (test[key].removesuffix("\n") for key in ("input", "output"))
        if all(s and s == s.strip() and "\n" not in s and "\r" not in s for s in (stdin, stdout)):
            examples.setdefault(stdin, {}).setdefault(stdout, index)
    if examples:
        for line, stdin, stdout in example_table_rows(description, literal_only=True):
            expected = examples.get(stdin)
            if expected and len(expected) == 1 and stdout not in expected:
                return (f"문제 설명 {line}행의 예시 출력이 {next(iter(expected.values()))}번 테스트의 "
                        "연습 예제와 다릅니다. 설명 표와 테스트의 예상 출력을 확인하고 수정해 저장하세요.")
    return ""


def case_review(document):
    """Give actionable positions and totals without copying private case values.

    The grader sends stdin unchanged. It treats CRLF and LF as equivalent in
    expected output only. In particular, whitespace and a final LF matter.
    """
    if document.get("language") != "python" or document.get("mode") != "direct":
        return None
    tests = document.get("tests") or []
    if not tests:
        return None
    from .assignment_admin_operations import python_score_warning

    blocker = python_score_warning(document)
    groups = {}
    for number, case in enumerate(tests, 1):
        groups.setdefault(case["input"], []).append(number)
        # Even with empty stderr, the smallest equivalent stdout must fit.
        if not blocker and len(case["output"].replace("\r\n", "\n").encode("utf-8")) > OUTPUT_LIMIT:
            blocker = (f"케이스 {number}번의 예상 출력이 채점 한도인 UTF-8 {OUTPUT_LIMIT:,}바이트를 초과합니다. "
                       "입력 규모나 출력 분량을 줄이고 예상 출력과 함께 다시 저장하세요.")
    notes = []
    for positions in groups.values():
        if len(positions) == 1:
            continue
        cases = [tests[i - 1] for i in positions]
        first = cases[0]["output"].replace("\r\n", "\n")
        conflict = next((n for n, t in zip(positions, cases)
                         if t["output"].replace("\r\n", "\n") != first), None)
        points = fsum(t["weight"] for t in cases)
        # Compare actual input bytes, even for an empty input or a single
        # digit. The prose copy guard deliberately ignores such short values.
        # Otherwise a private check can be solved in advance by a public one.
        first_public = cases[0]["public"]
        first_practice = cases[0].get("practice", False)
        mixed = next((n for n, t in zip(positions, cases) if t["public"] != first_public), None)
        mixed_practice = next((n for n, t in zip(positions, cases)
                               if t.get("practice", False) != first_practice), None)
        scope = ""
        if mixed:
            scope = (f"케이스 {positions[0]}번과 {mixed}번에서 비공개 테스트 입력 전체가 공개 테스트와 같습니다. "
                     "공개와 비공개에 서로 다른 입력을 사용하세요.")
        elif mixed_practice:
            scope = (f"케이스 {positions[0]}번과 {mixed_practice}번의 입력은 같지만 연습 예제 제공 여부가 다릅니다. "
                     "입력을 다르게 하거나 두 항목의 연습 예제 설정을 맞추세요.")
        message = f'케이스 {", ".join(map(str, positions))} · 같은 입력에 {points:.12g}점이 배정됩니다.'
        if conflict is not None:
            message = f'케이스 {", ".join(map(str, positions))} · 입력은 같지만 예상 출력이 다릅니다.'
        if blocker:
            if scope:
                message += " " + scope
        elif conflict is not None:
            blocker = (f"케이스 {positions[0]}번과 {conflict}번의 입력은 같지만 예상 출력이 다릅니다. "
                       "공백과 마지막 줄바꿈을 확인하고 저장하세요.")
            if scope:
                blocker += " " + scope
            if len(positions) == 2:
                continue
        elif scope:
            blocker = scope
        notes.append(message)
    mismatch = description_warning(document, document.get("description", ""))
    public = fsum(t["weight"] for t in tests if t["public"])
    private = fsum(t["weight"] for t in tests if not t["public"])
    return dict(summary=(f"테스트 {len(tests)}개 · 서로 다른 입력 {len(groups)}개 · "
                         f"공개 {public:.12g}점 · 비공개 {private:.12g}점"),
                notes=notes, blocker=blocker or mismatch,
                **({"description_mismatch": True} if mismatch and not blocker else {}))
