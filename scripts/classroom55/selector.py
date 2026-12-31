"""Offline release selector. Every link is an existing, reviewed local filename."""

import json
from html import escape
from pathlib import Path

from scripts.classroom55 import BUILD_RELEASES as RELEASES, guide
from scripts.delivery_signature.verify import _require


def render(records, *, number=55):
    _require(type(number) is int and number in RELEASES, "통합 설치판 번호를 확인하세요.")
    version = f"R10.49.{number}"
    selections = []
    additions = {}
    for name, record in sorted(records.items()):
        if record["kind"] == "install":
            host, ed = record["target"], record["edition"]
            _require(
                host in guide.TARGETS
                and ed in guide.EDITIONS
                and name == f"Autograde-Classroom-{version}-{ed}-{host}.zip",
                "설치판 구성이 다릅니다.",
            )
            selections.append(
                {
                    "name": name,
                    "host": host,
                    "ed": ed,
                    "pin": record["sha256"],
                    "size": record["bytes"],
                }
            )
        else:
            expected = {"update": f"Autograde-Portal-Update-{version}.zip", "intake": f"Autograde-Intake-{version}.zip"}
            _require(expected.get(record["kind"]) == name, "갱신 파일과 수령 도구 판을 확인하세요.")
            additions[record["kind"]] = {
                "name": name,
                "pin": record["sha256"],
                "size": record["bytes"],
            }
    _require(
        selections and (not additions or additions.keys() == {"update", "intake"}),
        "갱신본과 수령 도구를 확인하세요.",
    )
    choices = {
        k: v[0]
        for k, v in guide.TARGETS.items()
        if any(p["host"] == k for p in selections)
    }
    variants = {
        k: v for k, v in guide.EDITIONS.items() if any(p["ed"] == k for p in selections)
    }
    _require(
        len(selections) == len(choices) * len(variants), "키트 구성 수가 다릅니다."
    )

    def options(rows, placeholder):
        start = f'<option value="">{placeholder}</option>' if len(rows) > 1 else ""
        return start + "".join(
            f'<option value="{k}">{escape(label)}</option>' for k, label in rows.items()
        )

    here = Path(__file__).resolve().parent
    data = json.dumps(
        {"products": selections, "supplements": additions}, separators=(",", ":")
    ).replace("<", r"\u003c")
    js = (here / "selector.js").read_text(encoding="utf-8").replace("__DATA__", data)
    css = guide._asset("guide.css") + (here / "selector.css").read_text(
        encoding="utf-8"
    )
    policy = (
        "default-src 'none'; connect-src 'none'; base-uri 'none'; form-action 'none'; "
        f"style-src {guide._hash(css)}; script-src {guide._hash(js)}"
    )
    page = (here / "selector.html").read_text(encoding="utf-8")
    page = page.replace(".55", f".{number}").replace(".54", f".{number - 1}")
    if number >= 57:
        anchor = '<li><strong>운영·복원</strong>'
        _require(page.count(anchor) == 1, "수업 시작 전 점검 순서를 확인하세요.")
        page = page.replace(
            anchor,
            '<li>교수자 개인 계정으로 두 탭에서 성적표를 여세요. 한 탭에서 <strong>계정·포털 → 로그아웃</strong>을 '
            '선택한 뒤 다른 탭으로 돌아가 이전 학생의 점수가 사라졌는지 확인하세요.</li>' + anchor,
        )
    if number >= 58:
        page = page.replace(
            anchor,
            '<li>관리자 화면의 <strong>서버·실습실 운영</strong>에서 제출에 따른 대기와 진행 건수 변화를 확인하세요. '
            '학생 화면의 <strong>내 점수</strong>에서는 최신 점수와 이전 최고점을 구분해 확인하세요.</li>' + anchor,
        )
    if number >= 59:
        page = page.replace(
            anchor,
            '<li>수업 명단에 연결한 뒤 모의 학생이 내 수업에서 해당 분반을 열 수 있는지 확인하세요. '
            '수동 공개 과제에서는 공개 대기 안내와 공개 후 점수를 차례로 확인하세요.</li>' + anchor,
        )
    if number == 60:
        page = page.replace(
            anchor,
            '<li>공용 좌석의 두 탭에서 보고서 작성 중 로그아웃 경고를 확인하세요. '
            '저장 후 로그아웃하고 다음 모의 학생으로 교대해 이전 탭에서 새 학생의 수업이 열리지 않는지 점검하세요.</li>'
            + anchor,
        )
    for key, value in (
        ("HOSTS", options(choices, "서버 장비 선택")),
        ("EDITIONS", options(variants, "설치판 선택")),
        ("CSP", policy),
        ("STYLE", css),
        ("SCRIPT", js),
        ("VERSION", version),
    ):
        _require(page.count(f"__{key}__") == 1, "키트 안내 양식이 변경됐습니다.")
        page = page.replace(f"__{key}__", value)
    return page.encode()
