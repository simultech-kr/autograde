"""Generate one private Python exercise from four bounded integer parameters."""
import re
from collections.abc import Mapping
from dataclasses import dataclass


PRESET = "python-bicycle-custom"
# name, label, minimum, maximum, suggested value
FIELDS = (
    ("free_minutes", "무료 시간(분)", 1, 120, 20),
    ("block_minutes", "추가 단위(분)", 2, 60, 15),
    ("block_fee", "단위 요금(원)", 10, 10000, 600),
    ("fee_limit", "최대 요금(원)", 40, 120000, 3600),
)


@dataclass(frozen=True)
class Tariff:
    free_minutes: int
    block_minutes: int
    block_fee: int
    fee_limit: int

    @classmethod
    def parse(cls, values):
        if not isinstance(values, Mapping) or set(values) != {row[0] for row in FIELDS}:
            raise ValueError("자전거 요금 조건 네 가지를 모두 확인하세요.")
        numbers = {}
        for name, label, low, high, _ in FIELDS:
            value = values[name]
            if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,5}", value) or not low <= int(value) <= high:
                raise ValueError(f"{label}에 {low} 이상 {high} 이하의 정수를 입력하세요.")
            numbers[name] = int(value)
        price = numbers["block_fee"]
        if not price * 4 <= numbers["fee_limit"] <= price * 12:
            raise ValueError(f"최대 요금은 단위 요금의 4~12배인 {price * 4:,}~{price * 12:,}원으로 설정하세요.")
        return cls(**numbers)

    def lesson(self):
        free, unit, price, cap = self.free_minutes, self.block_minutes, self.block_fee, self.fee_limit
        description = (
            f"# 자전거 대여료 · {free}분 무료, {unit}분당 {price:,}원, 최대 {cap:,}원\n\n"
            "자전거를 빌린 시간에 따라 지불할 금액을 계산하세요.\n\n"
            "## 요금 규칙\n\n"
            f"- 처음 {free}분까지는 무료입니다.\n"
            f"- 무료 시간을 뺀 뒤 {unit}분마다 {price:,}원씩 부과합니다. "
            f"남는 시간이 1분이라도 있으면 한 단위를 더 부과합니다.\n"
            f"- 계산한 금액이 {cap:,}원을 넘으면 {cap:,}원만 받습니다.\n\n"
            "## 입력\n\n전체 대여 시간(분)이 1 이상 1440 이하의 정수로 한 줄에 주어집니다.\n\n"
            "## 출력\n\n지불할 금액을 정수 한 줄로 출력하세요. 쉼표나 ‘원’은 붙이지 마세요.\n\n"
            "## 구현 힌트\n\n"
            "- `main.py`의 `rental_fee(minutes)`를 완성하세요. 입력과 출력은 이미 작성되어 있습니다.\n"
            f"- {free}분과 {free + 1}분에 요금이 어떻게 달라지는지 확인하세요.\n"
            f"- 초과 시간을 {unit}으로 나눴을 때 나머지가 있으면 단위 수를 하나 늘려 보세요.\n"
            "- 마지막에 최대 요금을 적용하세요."
        )
        read = "\n\nminutes = int(input())\nprint(rental_fee(minutes))\n"
        start = "def rental_fee(minutes):\n"

        def answer(expression):
            return (start + f"    extra_minutes = max(0, minutes - {free})\n"
                    f"    blocks = {expression}\n    return min(blocks * {price}, {cap})\n" + read)

        def case(title, minutes, expected, evaluation, hint, *, public=True):
            row = dict(title=title, input=f"{minutes}\n", output=f"{expected}\n", weight=20,
                       public=public, evaluation=evaluation, hint=hint)
            if public:
                row["practice"] = True
            return row

        # The expected amounts follow from the 4–12 unit cap. Keep them independent
        # of the instructor's reference implementation to catch arithmetic errors.
        cases = [
            case("무료 시간 경계", free, 0, "무료 시간이 끝나는 분까지 요금이 없습니다.",
                 f"{free}분도 무료입니다. 비교 연산자에 등호가 있는지 확인하세요."),
            case("정확히 두 단위", free + 2 * unit, 2 * price, "남는 분이 없으면 추가 요금은 없습니다.",
                 f"무료 시간을 먼저 빼고, 초과 시간이 {unit}의 배수일 때 단위를 늘리지 마세요."),
            case("첫 초과 1분", free + 1, price, "무료 시간보다 1분만 길어도 한 단위 요금을 냅니다.",
                 f"1 // {unit}의 결과는 0입니다. 나머지가 있는 경우 한 단위를 더하세요."),
            case("여러 단위 뒤의 나머지", free + 3 * unit + 1, 4 * price,
                 "여러 단위를 채운 뒤 남는 분도 올림 처리합니다.",
                 "첫 단위만 예외 처리했나요? 초과 시간의 몫과 나머지를 함께 확인하세요.", public=False),
            case("최대 요금 적용", free + 13 * unit, cap, "대여 시간이 길어도 최대 요금을 넘지 않습니다.",
                 "단위 수가 아닌 최종 금액을 최대 요금과 비교하세요.", public=False),
        ]
        return {
            "README.md": description,
            "starter.py": start + "    # TODO: 무료 시간, 단위별 올림, 최대 요금을 적용하세요.\n    return -1\n" + read,
            "solution.py": answer(f"(extra_minutes + {unit - 1}) // {unit}"),
            "negative.py": answer(f"extra_minutes // {unit}"),
            "tests.json": {"negative_score": 60, "tests": cases},
        }
