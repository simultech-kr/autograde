"""Re-use the .50 field desk questions and its strict local trial validator."""
from hashlib import sha256
import json
from pathlib import Path

from scripts import build_portal_room as field, field_trial_link


HERE = Path(__file__).resolve().parent
REPORT_PARSER = "08134c67d492d111e2eb27e13e9277944f1c04626a4eb2d4a3733fe79350717d"


def _script(filename):
    return (HERE.parent / filename).read_text(encoding="utf-8")


def _scenarios():
    def extract(file, start, end):
        text = _script(file)
        if text.count(start) != 1 or text.count(end) != 1:
            raise ValueError("실습실 점검 순서를 확인하세요.")
        return text[text.index(start):text.index(end)]

    updates = [
        extract("field_desk.js", "const scenarios =", "const labels ="),
        extract("field_desk_4941.js", "const handover =", "const openReview ="),
        _script("field_desk_4944.js"),
        _script("field_desk_4945.js")
        .replace("설치 묶음의 BACKUP.html 1~3단계 A를 따르세요. CHECK.html에서",
                 "기관 설치판 START-HERE.md의 수업 복원 절차를 확인하세요.")
        .replace("설치 묶음의 BACKUP.html 4~5단계에서", "최신 사본과 대조하여"),
        extract("portal_ux_desk.js", "function addChecks(", "function measured("),
        "addChecks(scenarios);",
    ]
    return "\n".join(updates)


def _examples():
    """Do not accept a distributed reference after a change to its timestamp alone."""
    result = []
    for pins, workers in field.UX_MEASUREMENTS.items():
        for edition, pin in zip(("standard", "google"), pins, strict=True):
            data = (HERE.parent / "distribution_inputs" / "classroom-4950" /
                    f"workers{workers}" / edition / "report.json").read_bytes()
            if sha256(data).hexdigest() != pin:
                raise ValueError("개발팀 모의 수업 기록을 확인하세요.")
            record = json.loads(data)
            metrics = record["runs"][0]["web_capacity"]
            result.append([record["started_utc"], [metrics[wave + "_" + kind + "_seconds"][k]
                                                   for wave in ("first", "final")
                                                   for kind in ("visible", "receipt", "result")
                                                   for k in ("max", "p95")]])
    return json.dumps(result, separators=(",", ":"))


def render():
    validator = field_trial_link._validator(50)
    if sha256(validator.encode()).hexdigest() != REPORT_PARSER:
        raise ValueError("모의 수업 검증 코드가 배포본과 다릅니다.")
    code = (HERE / "visit.js").read_text(encoding="utf-8")
    code = (code.replace("/* VALIDATOR */", validator).replace("/* QUESTIONS */", _scenarios())
            .replace("/* SAMPLES */", _examples()))
    if "</script" in code.lower():
        raise ValueError("점검 화면 코드를 확인하세요.")
    return (HERE / "visit.html").read_text(encoding="utf-8").replace("@@LOGIC@@", code)
