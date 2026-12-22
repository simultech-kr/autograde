"""Student-facing Python exercises for the standalone, ungraded practice page."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path


LESSONS = Path(__file__).resolve().parents[1] / "lessons"
PUBLIC_STARTERS = {
    "01-studio": "4de3d194b31198f734da44c43df7c7ddcc39aadbee71171741a59e78c59cebf3",
    "02-signal": "93385a26a981514cbb391c0d68c708d7a753d224de35b39a3d4cbe1f3aa0af1e",
    "03-route": "16411e9cac91f9fe046d3011bfdbb714951315985d72f7e75806879ccd4eb9c4",
    "04-votes": "eb896408af067d370b2feeec8db0102b154d41e97a59ad83819bda1dd4b2723c",
}


def _exercise(key, *, topic, task, input_rule, output_rule, example, hint, challenge, practice):
    root = LESSONS / key
    tests = json.loads((root / "tests.json").read_text(encoding="utf-8"))["tests"]
    # Compare against a reviewed allowlist. A changed example needs a fresh
    # review of its hint, even if the number of exercises stays the same.
    public = [
        (case.get("title"), case.get("input"), case.get("output"))
        for case in tests if case.get("public") is True and case.get("practice") is True
    ]
    if public != [item[:3] for item in practice]:
        raise ValueError(f"{key}의 공개 연습 예제와 설명을 함께 확인하세요.")

    cases = [challenge]
    for name, stdin, stdout, tip in practice:
        cases.append(dict(name=name, input=stdin, output=stdout, hint=tip))
    private_inputs = {tuple(case["input"].split()) for case in tests if case.get("public") is not True}
    if private_inputs.intersection(tuple(case["input"].split()) for case in cases):
        raise ValueError(f"{key}의 연습 입력이 비공개 테스트와 겹칩니다.")

    title = (root / "README.md").read_text(encoding="utf-8").splitlines()[0].removeprefix("# ")
    starter = (root / "starter.py").read_text(encoding="utf-8")
    if hashlib.sha256((title + "\n" + starter).encode("utf-8")).hexdigest() != PUBLIC_STARTERS[key]:
        raise ValueError(f"{key}의 제목과 시작 코드가 학생에게 공개해도 되는 내용인지 검토하세요.")
    return {
        "id": key,
        "topic": topic,
        "title": title,
        "task": task,
        "inputRule": input_rule,
        "outputRule": output_rule,
        "starter": starter,
        "example": example,
        "hint": hint,
        "cases": cases,
    }


def exercises() -> list[dict]:
    """Start with signal tracking so the first example matches the workshop."""
    return [
        _exercise(
            "02-signal",
            topic="반복문",
            task="매초 신호 세기가 70 이상이면 수신에 성공합니다. 수신에 연속으로 성공한 가장 긴 시간을 구하세요.",
            input_rule="첫 줄에 기록 수(1~1,000), 둘째 줄에 신호 세기(0~100)를 순서대로 공백으로 구분해 적습니다.",
            output_rule="가장 긴 구간의 초 수만 출력합니다. 모두 실패했다면 0을 출력합니다.",
            example="""def longest_run(readings):
    current = 0
    best = 0
    for signal in readings:
        if signal >= 70:
            current += 1
        best = max(best, current)
    return best


n = int(input())
readings = list(map(int, input().split()))
print(longest_run(readings))
""",
            hint="if와 같은 깊이에 else를 추가해 보세요. 신호가 약할 때는 현재 길이만 0으로 되돌리고 최고 기록은 유지합니다.",
            challenge=dict(
                name="신호가 끊겼다가 돌아올 때",
                input="4\n75 80 20 99\n",
                output="2\n",
                hint="20에서 첫 두 초의 기록이 끝납니다. 마지막 99를 읽을 때 current가 1부터 다시 시작하나요?",
            ),
            practice=(
                ("첫 구간 뒤에 수신 중단", "5\n75 70 99 62 35\n", "3\n",
                 "70도 성공입니다. 처음 세 번 성공한 뒤 신호가 약해져도 best에는 3이 남아야 합니다."),
                ("전 구간 수신 실패", "3\n0 69 15\n", "0\n",
                 "세 값이 모두 70 미만입니다. 한 번도 성공하지 않았을 때의 초깃값을 확인하세요."),
            ),
        ),
        _exercise(
            "01-studio",
            topic="조건문",
            task="녹음실에서 신청 인원이 모두 앉아 30분 이상 녹음할 수 있는지 판정하세요. 좌석이 부족하면 시간을 확인하기 전에 거절합니다.",
            input_rule="한 줄에 좌석 수(0~40), 신청 인원(1~40), 남은 시간(0~180분)을 공백으로 구분해 적습니다.",
            output_rule="좌석이 부족하면 FULL, 자리는 있지만 시간이 부족하면 SHORT, 예약 가능하면 OK를 출력합니다.",
            example="""def booking(seats, people, minutes):
    if people >= seats:
        return "FULL"
    if minutes < 30:
        return "SHORT"
    return "OK"


seats, people, minutes = map(int, input().split())
print(booking(seats, people, minutes))
""",
            hint="좌석이 세 개일 때 두 명, 세 명, 네 명이 신청한 상황을 비교하세요. 첫 번째 조건에서 등호의 역할을 살펴보세요.",
            challenge=dict(
                name="세 자리에 세 명이 신청할 때",
                input="3 3 30\n",
                output="OK\n",
                hint="세 명이 모두 앉을 수 있고 30분을 채울 수 있습니다. 어떤 조건에서 예약을 거절하는지 확인하세요.",
            ),
            practice=(
                ("좌석과 시간이 충분한 경우", "8 4 45\n", "OK\n",
                 "네 명 모두 앉고도 네 자리가 남습니다. 45분이면 최소 시간도 충족합니다."),
                ("운영 종료 직전", "5 2 12\n", "SHORT\n",
                 "자리는 충분하지만 남은 시간은 12분입니다. 좌석 검사 다음에 시간 검사가 실행되나요?"),
            ),
        ),
        _exercise(
            "03-route",
            topic="리스트",
            task="같은 정류장 번호가 연달아 찍히면 한 번만 남기세요. 다른 정류장을 거쳐 돌아오면 새 방문으로 기록하세요.",
            input_rule="첫 줄에 기록 수(1~1,000), 둘째 줄에 정류장 번호(1~99)를 순서대로 공백으로 구분해 적습니다.",
            output_rule="방문 순서대로 번호를 한 줄에 공백 한 칸씩 띄워 출력합니다.",
            example="""def visits(records):
    result = []
    for stop in records:
        if stop in result:
            continue
        result.append(stop)
    return result


n = int(input())
records = list(map(int, input().split()))
print(*visits(records))
""",
            hint="결과가 비어 있으면 첫 번호를 남기세요. 이후에는 새 번호와 가장 최근에 남긴 번호인 result[-1]만 비교해 보세요.",
            challenge=dict(
                name="같은 정류장에 다시 올 때",
                input="5\n4 4 9 9 4\n",
                output="4 9 4\n",
                hint="마지막 4번 직전에 들른 곳은 9번입니다. 4번을 예전에 방문했다는 이유로 건너뛰고 있나요?",
            ),
            practice=(
                ("연달아 찍힌 번호", "6\n12 12 4 7 7 7\n", "12 4 7\n",
                 "처음 두 개의 12와 마지막 세 개의 7은 각각 한 번의 방문입니다. 순서를 유지하세요."),
                ("한 정류장에 정차", "4\n6 6 6 6\n", "6\n",
                 "맨 처음의 6 하나는 남겨야 합니다. 결과가 비어 있을 때도 첫 번호를 추가할 수 있나요?"),
            ),
        ),
        _exercise(
            "04-votes",
            topic="딕셔너리",
            task="사진전 투표 점수를 작품별로 합산해 가장 높은 총점을 받은 작품을 찾으세요. 동점이면 작품 코드가 알파벳 순서로 앞선 작품을 고릅니다.",
            input_rule="첫 줄에 투표 수(1~1,000), 이후 한 줄에 한 표씩 작품 코드(영어 대문자 한 글자)와 점수(1~10)를 공백으로 구분해 적습니다.",
            output_rule="당선된 작품 코드와 총점을 한 줄에 공백 한 칸으로 구분해 출력합니다.",
            example="""def winner(votes):
    scores = {}
    for code, points in votes:
        scores[code] = max(scores.get(code, 0), points)
    top = max(scores.values())
    for code in sorted(scores):
        if scores[code] == top:
            return code, top


n = int(input())
votes = []
for _ in range(n):
    code, points = input().split()
    votes.append((code, int(points)))
print(*winner(votes))
""",
            hint="작품별 점수를 모으는 단계와 최다 득점 작품을 찾는 단계를 나누세요. 첫 반복문에서 이전 합계에 새 점수를 어떻게 반영해야 할까요?",
            challenge=dict(
                name="한 작품에 두 표가 들어올 때",
                input="3\nC 3\nA 4\nC 2\n",
                output="C 5\n",
                hint="C가 받은 두 표는 3점과 2점입니다. 마지막 표까지 처리한 뒤 scores에 C의 총점 5가 들어 있나요?",
            ),
            practice=(
                ("득점 순위", "3\nB 4\nM 9\nD 2\n", "M 9\n",
                 "M이 9점으로 가장 높습니다. 작품 코드와 점수가 같은 작품의 값인지 확인하세요."),
                ("동점인 두 작품", "2\nZ 6\nK 6\n", "K 6\n",
                 "두 작품 모두 6점입니다. 표가 들어온 순서와 알파벳 순서가 다르다는 점에 주의하세요."),
            ),
        ),
    ]
