"""Instructor-owned single-file grader. Only C/C++ has a local pilot mode.

The isolated backend supplies an OCI-only runner for every language. Python
requires that backend, including for syntax checks. Hidden inputs never enter
results.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time

OUTPUT_LIMIT = 65536
SOURCE_FILES = {"c": "main.c", "cpp": "main.cpp", "python": "main.py"}
PROBES = {
    "c": "#include <stdio.h>\nint main(void){return 0;}\n",
    "cpp": "#include <iostream>\nint main(){return 0;}\n",
    "python": "pass\n",
}

# Fixed student-facing text. No traceback, submitted lines or exception values.
PYTHON_RUNTIME_HINTS = {
    b"NameError": "변수와 함수의 이름을 대소문자까지 비교하세요. 값을 대입하거나 함수를 정의한 뒤 사용해야 합니다.",
    b"UnboundLocalError": "함수 안에서 값을 읽기 전에 모든 조건 분기에서 해당 변수에 값을 대입했는지 확인하세요.",
    b"ValueError": "함수에 전달한 값의 형식을 확인하세요. int()로 변환할 때 빈 문자열, 소수점, 여러 수가 한 번에 들어오는지 살펴보세요.",
    b"TypeError": "연산에 사용하는 자료형과 함수의 인수 개수를 확인하세요. input()의 반환값은 문자열입니다.",
    b"EOFError": "입력을 모두 읽은 뒤 input()을 한 번 더 호출했는지 확인하세요. 한 줄의 여러 값은 input().split()으로 나눌 수 있습니다.",
    b"IndexError": "리스트나 문자열의 길이와 인덱스를 비교하세요. 원소가 3개라면 앞에서 세는 위치는 0, 1, 2입니다.",
    b"KeyError": "딕셔너리에 키가 있는지 확인하세요. 숫자와 숫자 모양의 문자열은 서로 다른 키입니다.",
    b"ZeroDivisionError": "나눗셈과 나머지 연산의 오른쪽 값이 0이 되는 경우를 확인하고, 계산 전에 해당 조건을 처리하세요.",
    b"AttributeError": "메서드나 속성 이름을 확인하세요. 사용한 객체의 자료형이 예상과 같은지, 반환값이 None인지 점검하세요.",
    b"RecursionError": "재귀 호출을 멈추는 조건이 있는지, 호출할 때마다 종료 조건에 가까워지는지 확인하세요.",
    b"ModuleNotFoundError": "모듈 이름과 import 문을 확인하세요. 이 실습은 main.py 한 파일과 Python 3.12 표준 라이브러리로 실행합니다.",
}
_PYTHON_SYNTAX_HINTS = {
    b"TabError": "탭과 공백을 섞어 들여쓰지 마세요. 같은 블록은 같은 수의 공백으로 맞추세요.",
    b"IndentationError": "들여쓰기 깊이를 확인하세요. 콜론 다음 줄은 한 단계 들여쓰고 같은 블록의 문장은 왼쪽을 맞추세요.",
    b"MissingColon": "if, for, while, def 등의 선언 끝에 콜론(:)을 붙이고 다음 줄의 들여쓰기를 확인하세요.",
    b"UnclosedBracket": "여는 괄호와 닫는 괄호를 한 쌍씩 맞추세요. 다음 줄까지 이어지는 식도 확인하세요.",
    b"UnclosedString": "문자열을 시작한 따옴표와 같은 따옴표로 닫았는지 확인하세요.",
}


def _output_kind(char, column):
    """Return a fixed label only. Never quote a submitted character."""
    if not char:
        return "출력 끝"
    if char == "\n":
        return "빈 줄" if column == 1 else "줄바꿈"
    if char == " ":
        return "공백"
    if char == "\t":
        return "탭"
    if char == "\r":
        return "캐리지 리턴(CR)"
    if "\udc80" <= char <= "\udcff":
        return "잘못된 UTF-8 바이트"
    if char.isspace():
        return "특수 공백"
    if char.isdecimal():
        return "숫자"
    if char.isupper():
        return "대문자"
    if char.islower():
        return "소문자"
    if char.isalpha():
        return "글자"
    return "기호" if char.isprintable() else "제어 문자"


def _python_output_hint(actual, expected):
    """Position in the normalized public output, not a line of student source."""
    actual, expected = (value.replace(b"\r\n", b"\n") for value in (actual, expected))
    # Count Unicode characters, not UTF-8 bytes. An invalid byte must not
    # compare equal to a valid U+FFFD or make the whole grading job fail.
    left, right = (value.decode("utf-8", "surrogateescape") for value in (actual, expected))
    offset = next((i for i, (a, b) in enumerate(zip(left, right)) if a != b), min(len(left), len(right)))
    line = left.count("\n", 0, offset) + 1
    column = offset - left.rfind("\n", 0, offset)
    observed = _output_kind(left[offset:offset + 1], column)
    wanted = _output_kind(right[offset:offset + 1], column)
    if observed == wanted:
        difference = f"서로 다른 {wanted}"
    elif offset == len(left):
        difference = f"예상 {wanted} / 실제 출력 끝(누락)"
    elif offset == len(right):
        difference = f"예상 출력 끝 / 실제 {observed} 추가"
    else:
        difference = f"예상 {wanted} / 실제 {observed}"
    summary = f"첫 차이 {line}행 {column}열 · {difference}."
    if len(left) > 400:
        summary += f" 실제 출력 {len(left):,}자 중 첫 차이만 표시합니다."
    return summary + "\n" + _python_output_advice(actual, expected)


def _python_output_advice(actual, expected):
    if not actual:
        return "출력이 없습니다. 계산한 값을 print()에 전달했는지, 출력문까지 실행되는지 확인하세요."
    if actual.rstrip(b"\n") == expected.rstrip(b"\n"):
        return "마지막 줄바꿈 수가 다릅니다. print()의 기본 줄바꿈과 end 설정을 확인하세요."
    observed, wanted = (value.removesuffix(b"\n").split(b"\n") for value in (actual, expected))
    for index, (left, right) in enumerate(zip(observed, wanted), 1):
        if left != right:
            if left.split() == right.split():
                return f"출력 {index}번째 줄의 공백이나 탭이 다릅니다. print()의 sep 설정과 앞뒤 공백을 확인하세요."
            if re.fullmatch(rb"[+-]?[0-9]+", right.strip()):
                if re.fullmatch(rb"[+-]?[0-9]+", left.strip()):
                    return f"출력 {index}번째 줄이 예상한 정수와 다릅니다. 공개 입력으로 계산 과정을 한 단계씩 확인하세요."
                if re.fullmatch(rb"[+-]?[0-9]*\.[0-9]+", left.strip()):
                    return f"출력 {index}번째 줄에 소수점이 있습니다. 예시의 정수 형식과 문제의 나눗셈 규칙을 확인하세요."
            if right and left.endswith(right) and left[:-len(right)].rstrip().endswith((b":", b"?")):
                return f"출력 {index}번째 줄의 예상 값 앞에 문구가 있습니다. input()과 print()에 안내 문구가 있는지 확인하세요."
            return f"출력 {index}번째 줄부터 다릅니다. 공개 예시와 값, 대소문자, 출력 순서를 비교하세요."
    return "출력 줄 수가 다릅니다. 반복 횟수와 불필요한 print()가 있는지 확인하세요."


def _case_feedback(reason, test, detailed):
    """Keep the public input and expected output available even for a long objective."""
    public = ""
    if test.get("public") is True:
        # The actual stdout and private titles never enter the public examples.
        source, expected = test["input"], test["output"]
        if detailed and max(len(source), len(expected)) > 400:
            # Put the notice first: the 64 KiB receipt budget may shorten even
            # the 400-character examples when a course has many cases.
            reason += (f"\n공개 예시 일부 생략 · 입력 {len(source):,}자 / 예상 출력 {len(expected):,}자"
                       "(각 최대 400자).")
        public = "\n공개 테스트: " + test.get("title", "테스트")[:100]
        for label, text in (("입력", source), ("예상 출력", expected)):
            public += f"\n{label}: " + text[:400]
            if detailed and len(text) > 400:
                public += "..."
    # Evaluation is student-visible for both private and public tests.
    objective = test.get("evaluation")
    if isinstance(objective, str) and objective.strip():
        reason += "\n평가 요소: "
        content = objective.strip()[:2048]
        if detailed and public:
            room = 2048 - len(reason) - len(public)
            if len(content) > room:
                content = content[:room - 3] + "..."
        reason += content
    return reason + public


def criterion(title, maximum, status, feedback, hint=None):
    item = {"title": title, "score": maximum if status == "passed" else 0,
            "max_score": maximum, "status": status, "feedback": feedback}
    if hint:
        item["hint"] = hint
    return item


def compiler_location(source_path, work, *, python_details=None):
    """Extract a bounded location, never compiler messages or source excerpts.

    Compilers can report absolute instructor/header paths and student-controlled
    #line names. Only accept the submitted entry file and existing coordinates.
    """
    try:
        with (work / "compile.err").open("rb") as stream:
            diagnostics = stream.read(OUTPUT_LIMIT).decode("utf-8", "replace")
        source_lines = source_path.read_bytes().splitlines()
    except OSError:
        return {}
    if source_path.suffix != ".py" and any(re.match(rb"\s*#\s*(?:line\b|[0-9])", line) for line in source_lines):
        return {}  # A #line directive can make physical source locations untrue.
    names = (str(source_path), str(source_path.resolve()), source_path.name)
    pattern = re.compile(r"^(.*?):([1-9][0-9]{0,8})(?::([1-9][0-9]{0,8}))?:\s+(?:fatal )?error:")
    for diagnostic in diagnostics.splitlines():
        match = pattern.match(diagnostic)
        if not match or match[1] not in names:
            continue
        line = int(match[2])
        if line > len(source_lines):
            continue
        if python_details is not None and source_path.suffix == ".py":
            code = diagnostic[match.end():].strip().encode()
            if code in _PYTHON_SYNTAX_HINTS:
                python_details["compile"] = code
        location = {"path": source_path.name, "line": line}
        if match[3]:
            column = int(match[3])
            # GCC/Clang may count bytes or tab-expanded display columns. Omit
            # an implausible column rather than presenting a made-up position.
            if column <= len(source_lines[line - 1].expandtabs(8)) + 1:
                location["column"] = column
        return location
    return {}


def execution_failure(status, failure, *, python=False):
    if failure == "time_limit":
        return ("실행 시간 제한을 초과했습니다. (time_limit)",
                "종료 조건과 입력을 기다리는 반복문을 확인하고, 입력 크기에 비해 반복 횟수가 너무 많지 않은지 점검하세요.")
    if failure == "output_limit":
        return ("출력량 제한을 초과했습니다. (output_limit)",
                "디버깅 출력과 반복 출력을 줄이고, 반복문이 종료되어 요구한 결과만 출력되는지 확인하세요.")
    if python:
        return ("Python 프로그램이 비정상 종료되었습니다.",
                "공개 예시를 직접 실행해 오류가 난 줄을 확인하세요. input()의 횟수, 숫자 변환, 리스트 인덱스와 0으로 나누기를 점검하세요.")
    return ("프로그램이 비정상 종료되었습니다.",
            "배열 범위, 포인터, 0으로 나누기와 예외 처리를 확인하세요. 정상 처리 후에는 main에서 0을 반환하세요.")


def budget_blocked(title, maximum):
    return criterion(title, maximum, "blocked", "전체 채점 시간 제한에 도달해 이 항목을 실행하지 못했습니다.",
                     "앞선 항목의 결과와 처리 시간을 확인하세요. 반복 횟수와 불필요한 작업을 줄이고, 계속 미검사라면 교수자에게 알려 주세요.")


def run(arguments, work, label, timeout, stdin=b""):
    with (work / (label + ".in")).open("wb+") as input_file, \
            (work / (label + ".out")).open("wb+") as output, \
            (work / (label + ".err")).open("wb+") as errors:
        input_file.write(stdin)
        input_file.seek(0)
        process = subprocess.Popen(arguments, cwd=work, stdin=input_file, stdout=output,
                                   stderr=errors, start_new_session=True)
        deadline, failure = time.monotonic() + max(0, timeout), None
        try:
            while process.poll() is None:
                if time.monotonic() >= deadline:
                    failure = "time_limit"
                    break
                if os.fstat(output.fileno()).st_size + os.fstat(errors.fileno()).st_size > OUTPUT_LIMIT:
                    failure = "output_limit"
                    break
                time.sleep(.01)
        finally:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            process.wait(timeout=5)
        if os.fstat(output.fileno()).st_size + os.fstat(errors.fileno()).st_size > OUTPUT_LIMIT:
            failure = "output_limit"
        output.seek(0)
        return process.returncode, output.read(OUTPUT_LIMIT), failure


def _local_runner(language, work, compiler):
    """Legacy trusted pilot adapter. No Python interpreter or fallback."""
    if language not in ("c", "cpp"):
        raise RuntimeError("isolated_grading_required")
    is_c = language == "c"
    compiler = compiler or shutil.which("cc" if is_c else "c++")
    if compiler is None:
        raise RuntimeError("compiler_unavailable")
    flags = []
    if sys.platform == "darwin" and not is_c:
        lookup = subprocess.run(["/usr/bin/xcrun", "--show-sdk-path"], capture_output=True, text=True, timeout=3)
        headers = Path(lookup.stdout.strip()) / "usr/include/c++/v1"
        if lookup.returncode == 0 and (headers / "iostream").is_file():
            flags = ["-isystem", str(headers)]

    def local_run(path, label, timeout, stdin=b""):
        if label in {"probe", "compile"}:
            executable = work / ("probe" if label == "probe" else "answer")
            command = [compiler, *flags, "-std=c17" if is_c else "-std=c++17", str(path), "-o", str(executable)]
        else:
            command = [str(work / "answer")]
        return run(command, work, label, timeout, stdin)
    return local_run


class EvaluationBudgetExhausted(RuntimeError):
    """The server cannot grant the next phase its full student time limit."""


def evaluate(source, configuration, work, *, runner=None, compiler=None, total_seconds=25, python_details=None,
             python_first=None, require_full_budget=False):
    # Leave teardown/serialization headroom below PilotLocalGrader's 30 seconds.
    total_deadline = time.monotonic() + total_seconds
    language = configuration["language"]
    if runner is None:
        runner = _local_runner(language, work, compiler)
    python = language == "python"
    detailed = python and python_details is not None
    diagnostics = []

    def phase_seconds(limit):
        remaining = total_deadline - time.monotonic()
        # OCI startup and teardown count against the worker's wall clock,
        # never against the student's compile or program time limit.
        if require_full_budget and remaining < limit:
            raise EvaluationBudgetExhausted()
        return min(limit, remaining)

    def diagnose(item, category):
        if "line" not in item:
            return
        diagnostic = {key: item[key] for key in ("path", "line", "column") if key in item}
        diagnostic.update(severity="error", code="python_" + category, message=category + " · " + item["hint"])
        if diagnostic not in diagnostics and len(diagnostics) < 5:
            diagnostics.append(diagnostic)

    def failed_run(title, weight, label, status, failure, public):
        item = criterion(title, weight, "failed", *execution_failure(status, failure, python=python))
        detail = python_details.get(label) if detailed and public and not failure and status == 1 else None
        if detail:
            kind, line = detail
            category = kind.decode("ascii")
            item["feedback"] += f" ({category})"
            item.update(path="main.py", line=line, hint=PYTHON_RUNTIME_HINTS[kind])
            diagnose(item, category)
        return item

    check_title = "문법 검사" if python else "컴파일"
    filename = SOURCE_FILES[language]
    def probe_toolchain():
        probe = work / filename
        probe.write_text(PROBES[language])
        status, _, failure = runner(probe, "probe", phase_seconds(15))
        if status or failure:
            raise RuntimeError("toolchain_unavailable")

    combined = python and python_first is not None
    checked = first_result = None
    if not combined:
        probe_toolchain()
    maximum = 10 if configuration["mode"] == "template" else sum(t["weight"] for t in configuration["tests"])
    source_path = source / filename
    compile_maximum = 2 if configuration["mode"] == "template" else 0
    if not source_path.exists():
        compilation = criterion(check_title, compile_maximum, "failed", f"제출 파일 {filename}을 찾을 수 없습니다.",
                                f"제출 폴더의 최상위에 {filename} 파일을 저장하고 다시 제출하세요. 파일 이름과 확장자도 확인하세요.")
    elif source_path.is_symlink() or not source_path.is_file():
        compilation = criterion(check_title, compile_maximum, "failed", f"{filename}이 일반 소스 파일이 아닙니다.",
                                "바로가기나 폴더 대신 실제 소스 파일을 제출 폴더에 저장하세요.")
    elif source_path.stat().st_size > 1024 * 1024:
        compilation = criterion(check_title, compile_maximum, "failed", "소스 파일 크기 제한을 초과했습니다.",
                                f"불필요한 내용을 제거하고 {filename}을 1 MiB 이하로 줄여 다시 제출하세요.")
    elif (seconds := phase_seconds(2 if combined else 15)) <= 0:
        compilation = budget_blocked(check_title, compile_maximum)
    else:
        if combined:
            # The OCI driver can run the trusted probe, isolated syntax check
            # and first example in sequence. Only that one input is exposed.
            template = configuration["mode"] == "template"
            first_input = b"" if template else configuration["tests"][0]["input"].encode("utf-8")
            checked, first_result = python_first(source_path, "case" if template else "case1", seconds, first_input)
            status, _, failure = checked
            if (first_result is None) != bool(status or failure):
                raise RuntimeError("inconsistent_python_evidence")
        else:
            status, _, failure = runner(source_path, "compile", seconds)
        if failure == "time_limit":
            compilation = criterion(check_title, compile_maximum, "failed", f"{check_title} 시간 제한을 초과했습니다. (time_limit)",
                                    "지나치게 긴 식이나 중첩된 괄호를 줄이고 Python 3.12에서 다시 확인하세요." if python else
                                    "과도하게 큰 선언이나 복잡한 템플릿을 줄이고, IDE에서 빌드가 끝나는지 확인하세요.")
        elif failure == "output_limit":
            compilation = criterion(check_title, compile_maximum, "failed", f"{check_title} 진단 출력량 제한을 초과했습니다. (output_limit)",
                                    "Python 3.12에서 첫 번째 문법 오류부터 수정하고 반복되는 경고를 줄이세요." if python else
                                    "IDE에서 빌드해 첫 번째 오류부터 수정하세요. 반복되는 경고와 오류를 줄인 뒤 다시 제출하세요.")
        elif status != 0:
            compilation = criterion(check_title, compile_maximum, "failed",
                                    "main.py에 Python 문법 오류가 있습니다." if python else "컴파일 오류로 실행 파일을 만들지 못했습니다.",
                                    "Python 3.12에서 오류가 난 줄과 바로 윗줄의 들여쓰기, 콜론(:), 괄호와 따옴표를 확인하세요." if python else
                                    "IDE에서 빌드해 첫 오류부터 수정하세요. 세미콜론, 괄호, 변수 선언, 자료형과 필요한 헤더를 확인하세요.")
            compilation.update(compiler_location(source_path, work, python_details=python_details))
            if detailed and "line" in compilation:
                code = python_details.get("compile")
                category = "SyntaxError"
                if code in _PYTHON_SYNTAX_HINTS:
                    compilation["hint"] = _PYTHON_SYNTAX_HINTS[code]
                    if code in (b"TabError", b"IndentationError"):
                        category = code.decode("ascii")
                compilation["feedback"] += f" ({category})"
                diagnose(compilation, category)
        else:
            compilation = criterion(check_title, compile_maximum, "passed",
                                    "Python 3.12 문법 검사를 통과했습니다." if python else "컴파일에 성공했습니다.")
    # A missing, unsupported or oversized source still needs the same runtime
    # check before a student error can be reported.
    if combined and checked is None:
        probe_toolchain()
    compiled = compilation["status"] == "passed"
    if configuration["mode"] != "template":
        # This explanation carries no points; case weights remain the complete
        # direct-mode scoring contract (zero-maximum rubric scores are invalid).
        compilation.pop("score")
        compilation.pop("max_score")
    rubric = {"compile": compilation}
    if configuration["mode"] == "template":
        rubric["execution"] = criterion("정상 실행", 3, "blocked",
                                        "문법 검사를 통과하지 못해 실행하지 못했습니다." if python else "컴파일을 완료하지 못해 실행하지 못했습니다.",
                                        f"{check_title} 항목의 안내를 먼저 확인하고 소스 파일을 수정하세요.")
        rubric["output"] = criterion("출력 비교", 5, "blocked", "프로그램이 정상 실행되지 않아 출력을 비교하지 못했습니다.",
                                     "문법 검사와 정상 실행 항목을 먼저 해결한 뒤 출력 형식을 확인하세요." if python else
                                     "컴파일과 정상 실행 항목을 먼저 해결한 뒤 출력 형식을 확인하세요.")
        if compiled:
            if not combined and (seconds := phase_seconds(2)) <= 0:
                rubric["execution"] = budget_blocked("정상 실행", 3)
                rubric["output"] = budget_blocked("출력 비교", 5)
            else:
                status, output, failure = first_result if combined else runner(source_path, "case", seconds)
                if status == 0 and failure is None:
                    rubric["execution"] = criterion("정상 실행", 3, "passed", "프로그램이 정상 종료되었습니다.")
                    if output.replace(b"\r\n", b"\n") == b"Hello, World!\n":
                        rubric["output"] = criterion("출력 비교", 5, "passed", "출력이 요구사항과 일치합니다.")
                    else:
                        rubric["output"] = criterion("출력 비교", 5, "failed", "정상 실행되었지만 출력이 요구사항과 다릅니다.",
                                                     "README의 예시와 대소문자, 공백을 비교하세요. print()의 기본 줄바꿈이 한 번만 들어가는지도 확인하세요." if python else
                                                     "README의 출력 예시와 대소문자, 공백, 줄바꿈을 비교하고 불필요한 출력 문구를 제거하세요.")
                        if detailed:
                            rubric["output"]["hint"] = _python_output_hint(output, b"Hello, World!\n")
                else:
                    rubric["execution"] = failed_run("정상 실행", 3, "case", status, failure, True)
    else:
        for index, test in enumerate(configuration["tests"], 1):
            title = f"테스트 {index}"
            item = criterion(title, test["weight"], "blocked", compilation["feedback"] + " 테스트를 실행하지 못했습니다.",
                             f"{check_title} 항목의 안내를 먼저 확인하고 다시 제출하세요.")
            if compiled:
                reuse_first = combined and index == 1
                if not reuse_first and (seconds := phase_seconds(2)) <= 0:
                    item = budget_blocked(title, test["weight"])
                else:
                    if reuse_first:
                        status, output, failure = first_result
                    else:
                        status, output, failure = runner(source_path, f"case{index}", seconds,
                                                         test["input"].encode("utf-8"))
                    if status != 0 or failure:
                        item = failed_run(title, test["weight"], f"case{index}", status, failure, test.get("public") is True)
                    elif output.replace(b"\r\n", b"\n") == test["output"].encode("utf-8").replace(b"\r\n", b"\n"):
                        item = criterion(title, test["weight"], "passed", "정상 실행되었으며 출력이 일치합니다.")
                    else:
                        item = criterion(title, test["weight"], "failed", "정상 실행되었지만 출력이 요구사항과 다릅니다.",
                                         "공개 예시와 경계 조건에서 계산 결과를 확인하고 출력 형식을 비교하세요." if python else
                                         "문제의 처리 규칙과 경계 조건을 점검하세요. 공개 예시로 계산 결과, 대소문자, 공백, 줄바꿈을 확인하세요.")
                        if detailed and test.get("public") is True:
                            item["hint"] = _python_output_hint(output, test["output"].encode("utf-8"))
            if item["status"] == "failed" and isinstance(test.get("hint"), str) and test["hint"].strip():
                # An authored hint is explicitly student-public, independently
                # of the test's input/expected-output disclosure policy.
                item["hint"] = (item["hint"] + "\n" + test["hint"].strip())[:2048]
            item["feedback"] = _case_feedback(item["feedback"], test, detailed)
            rubric[f"case_{index}"] = item
    result = {"score": sum(item.get("score", 0) for item in rubric.values()), "max_score": maximum,
              "rubric": rubric, "diagnostics": diagnostics}
    # The receipt sanitizer shares 64 KiB between all verdicts. Even a short
    # example can lose its last lines. Put the notice ahead of the objective
    # without changing the grading data or guessing how much will fit.
    if (detailed and configuration["mode"] == "direct"
            and len(json.dumps(result, ensure_ascii=False, separators=(",", ":")).encode()) > 64 * 1024):
        for index, test in enumerate(configuration["tests"], 1):
            if test.get("public") is True and max(len(test["input"]), len(test["output"])) <= 400:
                item = rubric[f"case_{index}"]
                item["feedback"] = "공개 예시 일부가 생략될 수 있습니다.\n" + item["feedback"]
    return result


def main():
    def interrupted(_number, _frame):
        # The active run() finally block kills the compiler/student process
        # group before shutdown. This is a trusted-code cleanup mechanism,
        # not containment of malicious processes.
        raise InterruptedError("validation_cancelled")
    signal.signal(signal.SIGTERM, interrupted)
    try:
        configuration = json.loads((Path(os.environ["AUTOGRADE_DATA_DIR"]) / "tests.json").read_text())
        with tempfile.TemporaryDirectory(prefix="autograde-fixed-") as temporary:
            result = evaluate(Path(os.environ["AUTOGRADE_SUBMISSION_DIR"]), configuration, Path(temporary))
        print(json.dumps(result))
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.TimeoutExpired):
        print("Fixed C/C++ grading environment unavailable.", file=sys.stderr)
        return 78


if __name__ == "__main__":
    raise SystemExit(main())
