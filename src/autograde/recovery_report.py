"""Offline operator view of a throwaway restore. Do not serialize raw inputs or exceptions."""
from datetime import datetime, timezone
from html import escape
from pathlib import Path
import os
import re

from .backup_integrity import SnapshotCheckError


def destination(output, reference):
    # A report is not part of the reference. Avoid introducing any files there,
    # including when the reference path is wrong or is reached via an alias.
    path = Path(output).absolute()
    try:
        if (path.suffix.lower() != ".html" or os.path.lexists(path)
                or path.parent.resolve(strict=True) != path.parent
                or (reference and path.is_relative_to(Path(reference).resolve()))):
            raise ValueError
    except (ValueError, RuntimeError, OSError):
        raise SnapshotCheckError("rehearsal_report_path",
            "최신 사본 밖의 실제 폴더에 아직 없는 .html 파일명을 지정하세요.") from None
    return path


_ACTIONS = {
    "backup_digest_mismatch": "백업 대장에 따로 기록한 SHA-256과 다른 매체의 사본을 대조하세요. 대장의 값을 덮어쓰지 마세요.",
    "submission_history_mismatch": "중지한 원본을 보존하세요. 마지막 접수·채점·공개 이후에 만든 백업으로 다시 대조하세요.",
    "offline_database_required": "서비스와 쓰기 작업을 중지하고 정상적으로 닫힌 DB 사본을 확보하세요. WAL과 저널은 직접 지우지 마세요.",
    "restore_would_revive_data": "파기된 수업이 되살아날 수 있습니다. 파기 이력이 반영된 최신 백업을 선택하세요.",
    "cleanup_pending": "수업 보관·삭제 정리를 마친 후 새 백업을 만드세요.",
    "student_publication_mismatch": "학생 피드백, 성적표, 개인 자료의 공개 상태를 확인하고 마지막 변경 이후의 백업을 사용하세요.",
    "student_authority_mismatch": "학생 인증과 수강 권한 변경이 반영된 백업을 사용하세요.",
    "consent_history_mismatch": "학생 동의 변경 이후의 백업을 확보하세요.",
    "instructor_authority_mismatch": "교수자 권한·비밀번호·인증 수단을 마지막으로 변경한 이후의 백업을 선택하세요.",
    "assignment_history_mismatch": "과제 초안·검증·공개와 마감 연장 기록을 확인하고 마지막 변경 이후의 백업을 사용하세요.",
    "student_deadline_history_invalid": "개별 연장 대상의 수강 상태와 과제·제출 기록을 대조하세요. 확인한 최신 사본으로 다시 점검하세요.",
    "practice_draft_mismatch": "학생 임시본의 마지막 저장 또는 삭제 이후에 만든 백업을 사용하세요.",
    "checkpoint_history_invalid": "IDE 작업 저장본을 검증할 수 없습니다. 원본을 보존하고 Git 설치 상태, Git 저장소와 버전별 파일·등록 정보를 확인한 뒤 정상 사본으로 다시 점검하세요.",
    "checkpoint_history_mismatch": "IDE 작업 저장본의 보존 버전이 최신 사본과 다릅니다. 원본을 보존하고 마지막 저장·삭제 이후의 백업으로 다시 대조하세요.",
    "extension_history_invalid": "IDE 확장 패키지 또는 승인 기록을 검증할 수 없습니다. 배포를 중지하고 VSIX 원본과 등록 정보·승인 이력이 일치하는 사본을 확보하세요.",
    "extension_history_mismatch": "IDE 확장 배포 설정이나 승인·철회 이력이 다릅니다. 철회한 확장이 다시 배포되지 않도록 마지막 변경 이후의 백업으로 다시 대조하세요.",
    "class_artifact_mismatch": "과제·채점 파일과 제출물 원본이 등록 기록과 일치하는지 확인하세요.",
    "report_history_mismatch": "실습 보고서와 양식의 최신 저장 이력이 포함된 백업을 확보하세요.",
    "report_history_invalid": "실습 보고서 양식, Git 버전과 연결 자료를 확인하고 정상 사본을 확보하세요.",
    "rubric_history_mismatch": "루브릭 이력이 최신 사본과 다릅니다. 마지막 기준 등록·승인·평가 이후에 만든 백업으로 다시 대조하세요.",
    "rubric_history_invalid": "루브릭 기준과 평가 근거를 검증할 수 없습니다. 수업과 루브릭 저장소를 함께 백업한 정상 사본을 확보하세요.",
    "rubric_catalog_missing": "루브릭 저장소가 누락됐습니다. 빈 저장소를 만들지 말고 같은 설치에서 저장소를 포함해 만든 전체 백업을 확인하세요.",
    "rubric_privacy_conflict": "보관·삭제한 수업의 개인별 루브릭 평가 기록이 되살아날 수 있습니다. 파기 완료 후 만든 백업으로 다시 대조하세요.",
    "reference_mismatch": "같은 설치의 인증 키가 포함된 최신 사본을 지정하세요.",
    "reference_incomplete": "동일한 설치에서 마지막으로 중지한 전체 데이터 사본을 확인하세요.",
}
_ROWS = (("receipts", "공식 접수증"), ("results", "채점 기록"), ("published", "공개 기록"))
_COLUMNS = (("reference", "최신 사본"), ("backup", "백업"), ("missing", "백업에 없음"),
            ("extra", "백업에만 있음"), ("changed", "내용 다름"))


def _comparison(data):
    parts = []
    for key, title in _ROWS:
        values = data[key]
        numbers = []
        for field, label in _COLUMNS:
            count = values[field]
            if type(count) is not int or count < 0:
                raise ValueError
            style = ' class="difference"' if count and field in ("missing", "extra", "changed") else ""
            numbers.append(f'<div{style}><dt>{label}</dt><dd>{count:,}건</dd></div>')
        parts.append(f'<section><h3>{title}</h3><dl>{"".join(numbers)}</dl></section>')
    return "".join(parts)


def _history_checks(checks):
    """Only bounded totals and fixed labels, never paths, student data or extension IDs."""
    pending, parts = [], []

    def count(key):
        value = checks.get(key)
        return value if type(value) is int and 0 <= value < 2**63 else None

    def show(title, metric, history, flag, note):
        compared = (metric is not None and checks.get(flag) is True
                    and checks.get("submission_history_compared") is True)
        if not compared:
            pending.append(title)
        status = "대조 통과" if compared else "대조 미확인"
        parts.append(f'<h2>{title}</h2><p>{metric or "건수 확인 불가"} · 최신 사본과 {history} {status}</p><p>{note}</p>')

    # Legacy results may omit an entire check. Missing metrics are never zero.
    rubric_counts = ("rubric_versions", "rubric_web_assessments", "rubric_offline_assessments")
    if any(key in checks for key in (*rubric_counts, "rubric_history_compared")):
        versions, web, offline = map(count, rubric_counts)
        metric = None
        if None not in (versions, web, offline) and (versions > 0 or web == offline == 0):
            metric = f"평가 기준 버전 {versions:,}건 · 교수자 비공개 평가 {web:,}건 · 오프라인 평가 {offline:,}건"
        show("루브릭 평가", metric, "기준·평가 이력", "rubric_history_compared",
             "같은 제출에 남긴 재평가도 각각 한 건으로 셉니다. 이 건수에는 학생에게 공개된 자동채점 결과를 합산하지 않습니다.")
    if "learning_checkpoints" in checks or "checkpoint_history_compared" in checks:
        versions = count("learning_checkpoints")
        show("IDE 작업 저장본", f"백업에서 검증한 버전 {versions:,}건" if versions is not None else None,
             "보존 버전", "checkpoint_history_compared", "작업 중 저장한 코드의 버전 수는 공식 제출 건수와 별도로 집계합니다.")
    if any(key in checks for key in ("ide_extension_releases", "ide_extensions_published", "extension_history_compared")):
        releases, published = count("ide_extension_releases"), count("ide_extensions_published")
        metric = None
        if releases is not None and published is not None and published <= releases:
            metric = f"등록 VSIX {releases:,}건 중 배포 승인 {published:,}건"
        show("IDE 확장 배포", metric, "승인·철회 이력", "extension_history_compared",
             "백업 시점의 승인 상태입니다. 학생 기기의 설치 여부는 별도로 확인하세요.")
    return "·".join(pending), "".join(parts)


_STYLE = """
:root{color-scheme:light dark;--bg:#f5f7fa;--ink:#182a44;--soft:#445874;--line:#c8d3df;--surface:white;
--ok:#066846;--error:#a02c25;--partial:#835500}
@media(prefers-color-scheme:dark){:root{--bg:#101822;--ink:#f1f5fb;--soft:#bfd0e6;--line:#46576a;
--surface:#182534;--error:#ffaea6;--ok:#74eac1;--partial:#ffd186}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.65 system-ui,sans-serif;
overflow-wrap:anywhere;word-break:keep-all}main{margin:auto;max-width:1040px;padding:32px clamp(16px,4vw,48px)}
header,footer{color:var(--soft);font-size:14px}header{border-bottom:1px solid var(--line);padding-bottom:14px}
p,h1,h2,h3,dl,dd{margin:0}h1{font-size:clamp(24px,4vw,34px);line-height:1.35;margin:26px 0 10px}
h2{font-size:20px;margin:28px 0 10px}h3{font-size:16px}p{margin:.6em 0}small{font-size:14px}
section{border:1px solid var(--line);background:var(--surface);padding:16px 20px;margin:10px 0;break-inside:avoid}
dl{display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:12px;margin-top:10px}
dt{font-size:14px;color:var(--soft)}dd{font-weight:650;font-size:20px;font-variant-numeric:tabular-nums}
.difference dd,.stop{color:var(--error)}.matched{color:var(--ok)}.partial{color:var(--partial)}
footer{margin-top:26px;padding-top:12px;border-top:1px solid var(--line)}
@media(max-width:710px){dl{grid-template-columns:repeat(2,minmax(0,1fr))}section{padding:14px}}
@media print{body{background:white;color:black;font-size:10pt}main{padding:0}header,footer,dt{color:#333}
section{background:white;padding:8px 12px}dl{grid-template-columns:repeat(5,minmax(0,1fr))}
h1,h2{break-after:avoid;margin-top:12px}h1{font-size:18pt}dd{font-size:12pt}.difference dd{text-decoration:underline}
.matched,.stop,.partial,.difference dd{color:black}}
"""


def render(payload, digest, elapsed):
    result = payload.get("result", {})
    checks = result.get("checks", {})
    counts = result.get("submission_comparison") if payload["ok"] else payload.get("submission_comparison")
    reason = payload.get("error", "")
    pending, history_notes = _history_checks(checks) if payload["ok"] else ("", "")
    if not payload["ok"]:
        state, heading = "stop", "복원 중단 · 원본 보존"
        action = _ACTIONS.get(reason, "점검을 완료하지 못했습니다. 저장 장치, 사본과 권한을 확인한 뒤 다시 대조하세요.")
    elif checks.get("submission_history_compared") is not True or counts is None:
        state, heading = "partial", "최신 제출 이력 확인 필요"
        action = "임시 복원 검사는 끝났습니다. 중지한 최신 데이터 사본을 지정해 이력을 대조하기 전에는 서비스를 열지 마세요."
    elif pending:
        state, heading = "partial", f"{pending} 대조 확인 필요"
        action = "중지한 서버의 최신 데이터 사본을 지정해 미확인 이력을 대조한 뒤 별도 장비에서 복원을 시험하세요."
    else:
        state, heading = "matched", "최신 사본과 이력 대조 통과"
        action = "아래에 표시한 이력만 대조했습니다. 별도 장비에서 실제 복원 후 로그인·대표 제출·결과 공개를 확인하고 전체 서비스 복구 시간을 기록하세요."
    if counts is not None:
        body = _comparison(counts)
        note = ("같은 제출을 접수·채점·공개 단계마다 집계합니다. 세 수를 합산하지 마세요. "
                "채점 후 공개만 바뀌면 공개 기록에만 차이가 표시됩니다.")
        if state == "stop":
            note += " 세 항목의 차이가 0건이어도 제출 순서, 처리 상태, 문서나 재채점 이력이 다를 수 있습니다."
    else:
        body = ""
        note = "대조 결과가 없습니다. 누락 0건으로 해석할 수 없습니다."
    subtitle = ""
    if payload["ok"]:
        subtitle = (f'<p>백업에서 확인한 과제 {checks["assignments"]:,}건 · 강의자료 파일 {checks["material_objects"]:,}개'
                    + (f' · 실습 보고서 버전 {checks["report_revisions"]:,}건' if "report_revisions" in checks else "")
                    + '</p>')
    elif re.fullmatch("[a-z][a-z0-9_]{0,63}", reason):
        subtitle = f'<p>점검 코드 <code>{escape(reason)}</code></p>'
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
    pin = digest[:16].lower() if re.fullmatch("[0-9a-fA-F]{64}", digest) else "확인 불가"
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>Autograde 복원 연습 · {heading}</title><style>{_STYLE}</style></head>
<body><main><header>Autograde　/　서버 운영　/　복원 연습</header>
<h1 class="{state}">{heading}</h1><p>{action}</p>{subtitle}
<h2>공식 제출 이력</h2>{body}<p>{note}</p>
{history_notes}
<h2>점검 범위</h2><p>임시 복원 점검에 {elapsed:.2f}초가 걸렸습니다. 운영 데이터는 교체하지 않았고 서비스도 시작하지 않았습니다.</p>
<p>실제 장애 시에는 서버 설치, 자료 전송, 로그인 및 채점 확인에 걸리는 시간도 포함하세요.</p>
<footer>보고서 생성 {stamp} · 입력한 SHA-256 앞 16자리 <code>{pin}</code><br>
기관 내부 점검용입니다. 별도로 보관한 백업 대장의 전체 SHA-256을 사용하세요.</footer></main></body></html>
"""
