"""Reviewed Python exercises shipped with the server, never with the student IDE."""
from __future__ import annotations

import json
from hashlib import sha256
from importlib.resources import files

from .assignment_admin import _archive_files, _document, practice_examples
from .assignment_documents import starter_readme

_TOPICS = {
    "python-bicycle": "조건문과 정수 연산으로 구간별 요금 계산하기",
    "python-01-studio": "조건문으로 좌석과 시간 조건을 함께 판정하기",
    "python-02-signal": "반복문으로 가장 긴 연속 구간 찾기",
    "python-03-route": "리스트에서 연속된 중복만 제거하기",
    "python-04-votes": "딕셔너리로 작품별 점수를 합산하고 동점 처리하기",
}
PRESETS = tuple(_TOPICS)
# The short authoring example is separate from the numbered offline lesson bank.
QUICK_START = "python-addition"
# These optional workshops don't occupy numbered slots in the ten-week course.
_CAFE_TOPICS = {
    "python-cafe-01-functions": "함수와 반환값",
    "python-cafe-02-validation": "입력 검증과 예외 처리",
    "python-cafe-03-receipt": "반올림과 출력 형식",
}
CAFE_PRESETS = tuple(_CAFE_TOPICS)
DRAFT_PRESETS = (QUICK_START, *PRESETS, *CAFE_PRESETS)
_CAFE_SHA256 = "fc37fa27ad3f11b4b349cf77bfbf4a6c832154feb968599ad38d89cf4ddbfd3b"
_BANK_SHA256 = "086b05b1c1ab8fa0aef19645c904b07904fda5625f134fc75edb048a90b50d6a"


def _addition():
    """Editable counterpart to the spreadsheet example. Never render the grading files on the picker."""
    read = "x, y = map(int, input().split())\n"
    return {
        "README.md": (
            "# 부호가 있는 두 정수의 합\n\n"
            "공백으로 구분한 정수 두 개를 입력받고 합을 한 줄에 출력하세요.\n\n"
            "## 입력\n\n한 줄에 정수 두 개가 주어집니다. 각 수는 -1000 이상 1000 이하입니다.\n\n"
            "## 출력\n\n두 수의 합을 정수로 출력하세요. 합이 음수이면 음수 부호를 유지합니다. "
            "안내 문구 없이 마지막에 줄바꿈을 넣으세요.\n\n"
            "## 구현 힌트\n\n"
            "- `main.py`에는 입력을 읽어 두 정수로 변환하는 코드가 있습니다. 그 아래에 출력문을 작성하세요.\n"
            "- 두 수의 합이 양수, 0, 음수인 경우를 각각 실행해 보세요."
        ),
        "starter.py": "# 계산식을 완성하세요.\n" + read,
        "solution.py": read + "print(x + y)\n",
        "negative.py": read + "print(abs(x + y))\n",
        "tests.json": {
            "negative_score": 60,
            "tests": [
                dict(title="기본 덧셈", input="2 3\n", output="5\n", weight=60, public=True, practice=True,
                     evaluation="두 정수의 합을 한 줄로 출력합니다.", hint="숫자를 더하기 전에 정수로 바꾸세요."),
                dict(title="부호 확인", input="-10 1\n", output="-9\n", weight=40, public=False,
                     evaluation="음수 결과를 그대로 출력하는지 확인합니다.", hint="합이 음수인 경우의 부호를 확인하세요."),
            ],
        },
    }


def _lessons():
    # Use the reviewed, LF-normalized package resource even in a Windows checkout.
    source = files("autograde").joinpath("workshops").joinpath("python_lessons.json")
    raw = source.read_text(encoding="utf-8").encode("utf-8")
    if sha256(raw).hexdigest() != _BANK_SHA256:
        raise ValueError("Python 실습 자료의 버전을 확인하세요.")
    lessons = json.loads(raw)
    if set(lessons) != set(PRESETS[1:]):
        raise ValueError("Python 실습 목록이 일치하지 않습니다.")
    return lessons


def _cafe_lessons():
    try:
        resource = files("autograde").joinpath("workshops").joinpath("python_cafe.json")
        raw = resource.read_text(encoding="utf-8").encode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise ValueError("캠퍼스 카페 실습 자료를 읽을 수 없습니다.") from exc
    if sha256(raw).hexdigest() != _CAFE_SHA256:
        raise ValueError("캠퍼스 카페 실습 자료의 버전을 확인하세요.")
    return json.loads(raw)


def _lesson_document(lesson):
    description = lesson["README.md"].strip()
    return _document({
        "title": description.splitlines()[0].removeprefix("# "),
        "description": description, "language": "python", "platform": "linux", "mode": "direct",
        "negative_score": lesson["tests.json"]["negative_score"], "tests": lesson["tests.json"]["tests"],
    })


def workshop_catalog():
    """Only public exercise metadata and explicitly selected practice examples leave this boundary."""
    return _catalog(_TOPICS, _lessons())


def topic_catalog():
    """Numbered exercises remain usable if the separate demonstration is unavailable."""
    return _catalog({name: _TOPICS[name] for name in PRESETS if name != "python-bicycle"}, _lessons())


def bicycle_preview():
    """Use the same explicit publication flags as student practice, even for instructors' previews."""
    row, = _catalog({"python-bicycle": _TOPICS["python-bicycle"]}, {}, include_practice=True)
    return row


def cafe_catalog():
    return _catalog(_CAFE_TOPICS, _cafe_lessons())


def _catalog(topics, lessons, *, include_practice=False):
    rows = []
    for preset, topic in topics.items():
        document = _bicycle_document()[0] if preset == "python-bicycle" else _lesson_document(lessons[preset])
        practice = practice_examples(document)
        if not practice:
            raise ValueError("Python 실습의 공개 연습 예제를 확인하세요.")
        rows.append(dict(preset=preset, title=document["title"], topic=topic,
                         introduction=document["description"].split("\n## ", 1)[0].split("\n", 1)[1]
                         .strip().replace("**", ""),
                         example_input=practice[0]["input"].rstrip(), example_output=practice[0]["output"].rstrip(),
                         test_count=len(document["tests"]), practice_count=len(practice),
                         max_score=sum(case["weight"] for case in document["tests"])))
        if include_practice:
            rows[-1]["examples"] = practice
    return rows


def _bicycle_document():
    """Read the original bicycle document without packaging the answers for the catalog."""
    root = files("autograde").joinpath("workshops").joinpath("python_bicycle")
    starter, private = root.joinpath("starter"), root.joinpath("instructor")
    tests = private.joinpath("tests.json").read_bytes()
    configuration = json.loads(tests)
    description = starter.joinpath("README.md").read_text(encoding="utf-8").rstrip()
    document = _document({
        "title": "캠퍼스 자전거 대여료 계산하기",
        "description": description,
        "language": "python", "platform": "linux", "mode": "direct",
        "negative_score": configuration["negative_score"], "tests": configuration["tests"],
    })
    return document, starter, private, tests


def build_workshop(preset="python-bicycle", *, tariff=None):
    """Build only the requested exercise. Keep the original bicycle archives byte-compatible."""
    if not isinstance(preset, str) or preset not in DRAFT_PRESETS:
        raise ValueError("목록에서 Python 실습을 선택하세요.")
    if preset != "python-bicycle" or tariff is not None:
        if tariff is not None:
            from .python_tariff import Tariff
            if preset != "python-bicycle":
                raise ValueError("요금 조건은 자전거 과제에서만 설정할 수 있습니다.")
            lesson = Tariff.parse(tariff).lesson()
        elif preset == QUICK_START:
            lesson = _addition()
        elif preset in CAFE_PRESETS:
            lesson = _cafe_lessons()[preset]
        else:
            lesson = _lessons()[preset]
        document = _lesson_document(lesson)
        tests = {key: document[key] for key in ("tests", "negative_score")}
        return {
            "document": document,
            "starter": _archive_files({
                "README.md": starter_readme(document).encode("utf-8"),
                "main.py": lesson["starter.py"].encode("utf-8"),
            }),
            "grading": _archive_files({
                "solution/main.py": lesson["solution.py"].encode("utf-8"),
                "negative/main.py": lesson["negative.py"].encode("utf-8"),
                "tests.json": (json.dumps(tests, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode("utf-8"),
            }),
        }
    document, starter, private, tests = _bicycle_document()
    # Explicit names keep solutions and the partial-credit demonstration out of delivery.
    return {
        "document": document,
        "starter": _archive_files({
            "README.md": (document["description"] + "\n").encode("utf-8"),
            "main.py": starter.joinpath("main.py").read_bytes(),
        }),
        "grading": _archive_files({
            "solution/main.py": private.joinpath("solution.py").read_bytes(),
            "negative/main.py": private.joinpath("negative.py").read_bytes(),
            "tests.json": tests,
        }),
    }
