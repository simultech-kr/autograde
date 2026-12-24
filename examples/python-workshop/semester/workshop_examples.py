"""Two worked examples for a faculty demonstration. No imported or real student data."""
from copy import deepcopy


def bus():
    first = "seats, people = map(int, input().split())\n"
    cases = [
        ("남는 좌석", "12 5", "7", 20, "practice",
         "탑승하는 사람 수만큼 빈 좌석 수가 줄어듭니다.",
         "첫 번째 값이 전체 좌석 수입니다. 두 값의 순서를 바꿔 빼지 않았나요?"),
        ("빈 버스", "7 0", "7", 20, "practice",
         "탑승하는 사람이 없으면 모든 좌석이 비어 있습니다.",
         "탑승 희망자가 0명일 때 출력할 값이 좌석 수와 같은지 확인하세요."),
        ("만석", "5 5", "0", 20, "public",
         "좌석 수와 탑승 희망자 수가 같으면 빈 좌석은 없습니다.",
         "두 값이 같은 경우가 조건문에서 어느 쪽으로 들어가는지 확인하세요."),
        ("초과 인원", "5 9", "0", 60, "private",
         "탑승 희망자가 좌석보다 많아도 남은 좌석 수는 음수가 되지 않습니다.",
         "뺄셈 결과가 음수가 되는 경우를 떠올려 보세요. 빈 좌석 수의 최솟값은 얼마인가요?"),
    ]
    return dict(
        key="bus", topic="조건문", title="통학 버스의 남은 좌석",
        task="좌석 수와 탑승 희망자 수가 공백으로 구분되어 주어집니다.\n남는 좌석 수를 한 줄에 출력하세요. 자리가 없으면 0을 출력합니다.",
        prompt="좌석 수보다 더 많은 사람이 타려고 하면 뺄셈 결과를 그대로 출력해도 될까요?",
        starter=first + "# TODO 남은 좌석 수를 출력하세요.\nprint(-1)\n",
        solution=first + "print(max(0, seats - people))\n", negative=first + "print(seats - people)\n",
        tests=[dict(title=title, weight=weight, input=given+"\n", output=expected+"\n",
                    evaluation=criterion, hint=hint, public=access!="private", practice=access=="practice")
               for title, given, expected, weight, access, criterion, hint in cases],
    )


def loop(signal):
    item = deepcopy(signal)
    item.update(key="loop", topic="반복문", title="반복문 보충 실습 · 연속 기록",
                task="신호를 차례로 읽고 연속 구간의 길이를 셉니다.\n\n"+item["task"],
                prompt="수신이 끊겼다가 다시 시작할 때 유지할 값과 초기화할 값을 구분해 보세요.")
    item["tests"][2].update(title="단일 측정값 처리", hint="기록이 한 개라면 반복문이 그 값을 읽는지 확인하세요.")
    for test in item["tests"]:
        test.setdefault("practice", False)
    return item


def reviewed_examples(lessons):
    signal, = [entry for entry in lessons if entry["key"] == "02-signal"]
    return [bus(), loop(signal)]


def public_copy(item):
    return dict(id="assigned", topic="수업 과제", title=item["title"], task=item["task"], starter=item["starter"],
                cases=[dict(name=t["title"], input=t["input"], output=t["output"]) for t in item["tests"]
                       if t["public"] is True and t.get("practice") is True])


def sample_name(key, role):
    if key not in ("bus", "loop") or role not in ("student", "instructor"):
        raise ValueError("예시 과제와 전달 대상을 확인하세요.")
    return f"Autograde-{role.title()}-{key.title()}.zip"
