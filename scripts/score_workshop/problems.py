"""Generate instructor lessons from bounded quiz parameters and synthetic scores."""

_THRESHOLDS = tuple(range(50, 91, 5))
PARAMETERS = {"count": _THRESHOLDS, "streak": _THRESHOLDS, "best": (2, 3, 4, 5)}


def _case(title, scores, expected, evaluation, hint, *, public=True):
    row = dict(title=title, input=" ".join(map(str, scores)) + "\n", output=f"{expected}\n",
               weight=20, public=public, evaluation=evaluation, hint=hint)
    if public:
        row["practice"] = True
    return row


def _pack(*, title, task, minimum, output, explanation, hints, constant, function, todo, solution, negative, cases):
    examples = "\n".join(
        f"| {case['title']} | `{case['input'].strip()}` | `{case['output'].strip()}` |"
        for case in cases if case.get("practice")
    )
    description = (
        f"# {title}\n\n"
        f"한 학생의 가상 퀴즈 점수가 응시 순서대로 주어집니다. {task}\n\n"
        "## 입력\n\n"
        f"한 줄에 점수 {minimum}개 이상 30개 이하가 공백으로 구분되어 주어집니다. "
        "각 점수는 0 이상 100 이하의 정수입니다. 점수 개수나 다른 설정값은 입력하지 않습니다.\n\n"
        "## 출력\n\n"
        f"{output} 안내 문구나 단위 없이 정수 하나를 출력하고 줄을 바꾸세요.\n\n"
        "## 공개 예제\n\n"
        "| 확인할 내용 | 입력 | 출력 |\n| --- | --- | --- |\n"
        f"{examples}\n\n{explanation}\n\n"
        "## 구현 힌트\n\n"
        f"- `main.py`의 `{function}(scores)`에서 `return -1`을 계산 결과를 반환하는 코드로 바꾸세요. "
        "입력과 출력은 이미 작성되어 있습니다.\n"
        f"{hints}\n\n"
        "## 채점\n\n공개 예시 세 개와 비공개 테스트 두 개가 각각 20점입니다.\n총점은 100점입니다."
    )
    header = f"{constant}\n\n\ndef {function}(scores):\n"
    main = f"\n\nscores = list(map(int, input().split()))\nprint({function}(scores))\n"
    return {
        "README.md": description,
        "starter.py": header + f"    # TODO: {todo}\n    return -1\n" + main,
        "solution.py": header + solution + main,
        "negative.py": header + negative + main,
        "tests.json": {"negative_score": 60, "tests": cases},
    }


def _count(t):
    def program(operator):
        return (
            "    count = 0\n"
            "    for score in scores:\n"
            f"        if score {operator} THRESHOLD:\n"
            "            count += 1\n"
            "    return count\n"
        )

    return _pack(
        title=f"01 · {t}점 이상 받은 횟수",
        task=f"{t}점 이상이면 통과입니다. 같은 점수를 여러 번 받아도 매번 따로 셉니다.",
        minimum=1, output="통과한 횟수를 출력하세요. 한 번도 통과하지 못했다면 0입니다.",
        explanation=f"세 번째 예제에서는 {t}점과 {t + 1}점이 통과이고 {t - 1}점은 미통과입니다.",
        hints=(
            "- 횟수를 0으로 초기화하고 `for` 문으로 점수를 하나씩 확인하세요.\n"
            "- 점수가 기준값 `THRESHOLD`와 같을 때도 횟수가 증가하는지 확인하세요."
        ),
        constant=f"THRESHOLD = {t}", function="count_passes", todo="통과한 횟수를 반환하세요.",
        solution=program(">="), negative=program(">"),
        cases=[
            _case("통과와 미통과", [t + 5, t - 5, 100, 0], 2,
                  "조건에 맞는 점수만 셉니다.", "점수의 합과 통과 횟수를 구분하세요. 통과할 때마다 1을 더합니다."),
            _case("통과가 없는 경우", [t - 1], 0,
                  "점수가 하나여도 통과 여부를 판정합니다.", "첫 점수를 읽기 전의 통과 횟수는 0입니다."),
            _case("기준 점수 포함", [t, t - 1, t + 1], 2,
                  f"{t}점도 통과로 셉니다.", "비교 연산자가 같은 값도 포함하는지 확인하세요."),
            _case("긴 기록", [100, 0, t + 2] * 10, 20,
                  "전체 기록을 빠짐없이 검사합니다.", "반복문 중간에 결과를 반환하거나 횟수를 초기화하지 마세요.",
                  public=False),
            _case("같은 점수 반복", [t, t, t, t], 4,
                  "여러 번 받은 기준 점수를 각각 셉니다.", "중복을 제거하지 말고 매번 같은 통과 조건을 적용하세요.",
                  public=False),
        ],
    )


def _streak(t):
    return _pack(
        title=f"02 · {t}점 이상 최장 연속 통과",
        task=f"{t}점 이상이면 통과입니다. {t}점 미만이면 연속 기록이 끊깁니다. "
             "응시 순서를 유지하면서 가장 길게 연속으로 통과한 구간을 찾으세요.",
        minimum=1, output="가장 긴 구간의 통과 횟수를 출력하세요. 한 번도 통과하지 못했다면 0입니다.",
        explanation=f"세 번째 예제에서는 {t - 1}점에서 기록이 끊깁니다. 앞의 2회와 뒤의 3회 중 더 긴 기록은 3회입니다.",
        hints=(
            "- 현재 연속 횟수와 지금까지의 최장 횟수를 서로 다른 변수에 저장하세요.\n"
            "- `THRESHOLD` 이상이면 현재 횟수를 1 늘리고 최장 횟수와 비교하세요. "
            "미통과일 때는 현재 횟수만 0으로 되돌리세요."
        ),
        constant=f"THRESHOLD = {t}", function="longest_streak", todo="가장 길게 연속 통과한 횟수를 반환하세요.",
        solution=(
            "    current = 0\n"
            "    longest = 0\n"
            "    for score in scores:\n"
            "        if score >= THRESHOLD:\n"
            "            current += 1\n"
            "            longest = max(longest, current)\n"
            "        else:\n"
            "            current = 0\n"
            "    return longest\n"
        ),
        negative=(
            "    count = 0\n"
            "    for score in scores:\n"
            "        if score >= THRESHOLD:\n"
            "            count += 1\n"
            "    return count\n"
        ),
        cases=[
            _case("하나의 통과 구간", [t - 2, t, t + 5, 0], 2,
                  "기준 점수에서 연속 기록을 시작할 수 있습니다.", "기준값과 같아도 연속 횟수를 1 늘리세요."),
            _case("통과가 없는 경우", [0], 0,
                  "통과한 구간이 없으면 0입니다.", "첫 점수를 확인하기 전에 두 횟수를 모두 0으로 두세요."),
            _case("끝에서 더 긴 기록", [t + 1, t + 2, t - 1, t, t, t + 5], 3,
                  "떨어진 구간을 합치지 않고 긴 쪽을 고릅니다.", "미통과 직후의 통과는 다시 1회부터 시작합니다."),
            _case("끝까지 이어진 기록", [t, t + 5, 100] * 10, 30,
                  "끝에서 끊기지 않은 기록도 반영합니다.", "미통과를 기다리지 말고 통과할 때마다 최장 기록을 갱신하세요.",
                  public=False),
            _case("앞에서 더 긴 기록", [t + 1, t + 8, t, 0, t + 2, t + 2, 0], 3,
                  "이전 구간의 최장 기록을 유지합니다.", "현재 횟수를 초기화할 때 최장 횟수는 그대로 남겨 두세요.",
                  public=False),
        ],
    )


def _best(k):
    return _pack(
        title=f"03 · 상위 {k}개 점수의 평균",
        task=f"점수가 높은 순서대로 {k}개를 골라 평균을 구하세요. 같은 점수도 응시 횟수만큼 포함합니다.",
        minimum=k, output="평균의 소수점 아래를 버리고 정수 부분만 출력하세요.",
        explanation=f"세 번째 예제에서는 25점을 제외하고 95점 한 개와 80점 {k - 1}개를 고릅니다. "
                    f"합계 {80 * k + 15}를 {k}로 나눈 몫은 {80 + 15 // k}입니다.",
        hints=(
            "- `sorted`의 `reverse=True` 옵션으로 큰 점수를 앞에 놓으세요.\n"
            "- 슬라이스로 앞에서 `K`개를 선택하세요. `sum`으로 더한 뒤 `//`로 몫을 구하세요."
        ),
        constant=f"K = {k}", function="best_average", todo="상위 점수의 평균에서 정수 부분을 반환하세요.",
        solution="    ranked = sorted(scores, reverse=True)\n    return sum(ranked[:K]) // K\n",
        negative="    return sum(scores[:K]) // K\n",
        cases=[
            _case("높은 점수부터 입력", [100] + [80] * (k - 1) + [40], 80 + 20 // k,
                  f"높은 점수 {k}개만 평균에 포함합니다.", "선택한 점수의 합을 선택한 개수로 나누세요."),
            _case("소수점 아래 버리기", [100] * (k - 1) + [99], 99,
                  "평균이 정수가 아니어도 정수 부분만 출력합니다.", "반올림하지 말고 정수 나눗셈의 몫을 사용하세요."),
            _case("마지막 점수 반영", [25] + [80] * (k - 1) + [95], 80 + 15 // k,
                  "나중에 받은 높은 점수도 선택합니다.", "점수를 처음부터 잘라내지 말고 전체를 먼저 정렬하세요."),
            _case("긴 기록에서 선택", [78] + [91] * (k - 1) + [61] * (30 - k), (78 + 91 * (k - 1)) // k,
                  "응시 횟수가 늘어도 선택 개수는 같습니다.", "점수 개수가 많아도 상위 점수를 고르는 범위를 유지하세요.",
                  public=False),
            _case("같은 최고점 반복", [86, 100] * k, 100,
                  "같은 점수도 각각 순위에 포함합니다.", "집합으로 바꾸면 같은 점수가 사라집니다. 리스트를 유지하세요.",
                  public=False),
        ],
    )


def lesson(kind, value):
    """Build one independent instructor lesson, rejecting unsupported configurations."""
    if (not isinstance(kind, str) or kind not in PARAMETERS
            or type(value) is not int or value not in PARAMETERS[kind]):
        raise ValueError("실습 종류와 기준 점수 또는 상위 점수 개수를 확인하세요.")
    return {"count": _count, "streak": _streak, "best": _best}[kind](value)
