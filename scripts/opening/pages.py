"""Extend the pinned institution desk in memory. Never edit an older review artifact."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.build_history_site import MANIFESTS
from scripts.field_review.desk_site import _hash, _once
from scripts.opening.entry import commands
from scripts.qa_files import _read, _require

HERE = Path(__file__).resolve().parent


def asset(name):
    return _read(HERE / name, 65536).decode().replace("\r\n", "\n")


def opening():
    body = asset("start.html")
    js = _once(asset("start.js"), "@COMMANDS@", json.dumps(commands(), sort_keys=True, ensure_ascii=False))
    for name, text in (("SCRIPT", js), ("STYLE", asset("start.css"))):
        pin = b64encode(sha256(text.encode()).digest()).decode()
        body = _once(_once(body, "@" + name + "@", text), "@" + name + "_PIN@", pin)
    _require(not re.search(r"@[A-Z_]+@", body), "첫 화면에 설정하지 않은 항목이 있습니다.")
    return body.encode()


def prepare(original):
    text = original.decode()
    text = _once(text, "기관 설치 도우미 2판", "서버 자료 준비와 현장 점검")
    text = _once(text, "<h1>수업 서버 설치 도우미</h1>",
                 '<a href="START.html">← 처음으로</a><h1>서버 자료 준비와 현장 점검</h1>')
    text = _once(text, "전산 담당자용 · 2판 · 설치 후에는 현장 점검에서 패키지와 실제 접속을 확인하세요.",
                 '두 폴더(portal·offline)로 새로 설치한다면 <a href="START.html">첫 화면에서 오프라인 설치</a>를 선택하세요.')
    return text.encode()


def field(original):
    base = original.decode()
    text = base.replace("../START.html", "../prepare.html")
    profiles = json.dumps({key: pin[:16] for key, pin in MANIFESTS.items()}, sort_keys=True)
    logic = asset("readiness.js") + "\n" + _once(asset("field.js"), "@PROFILES@", profiles)
    changes = [
        ("</style>", asset("evidence.css") + "</style>"),
        ('<div id="tasks"></div>', asset("evidence.html") + '<div id="tasks"></div>'),
        ('<p id="taskHint"', '<p id="reviewDeadline"></p><p id="taskHint"'),
        ('<p id="verdict"',  '<small id="reportReference"></small><p id="verdict"'),
        ("저장한 JSON에는 설치판, 확인 시각과 선택한 항목만 남습니다.",
         "설치판·기종, 점검 번호, 점검 시각과 확인한 항목이 저장됩니다. 원본 진단 파일은 포함하지 않습니다."),
        ('  function arrangeChecks() {', logic + '\n  const adminProof = $("adminProof");\n  function arrangeChecks() {'),
        ("pair.append(head, detail, ...rows.slice(-2));", "pair.append(head, detail, adminProof, ...rows.slice(-2));"),
        ("5분 안에 결과를 대조하고 인쇄하세요.", "진단 JSON을 열고 5분 안에 결과를 대조한 뒤 인쇄하세요."),
        ("      boxes.at(-2).focus();", '      $("diagnostic").focus();'),
        ('    result = row;', '    result = row;\n    monitorInspection(row);'),
        ('  function resetInput() {', '  function resetInput() {\n    forgetInspection();'),
        ('    return scope === "live" && result?.ok && result.ticket === ticket &&',
         '    return !staleLink() && scope === "live" && result?.ok && result.ticket === ticket &&'),
        ('      $("tasks").replaceChildren();', '      $("tasks").replaceChildren(adminProof);'),
        ('    boxes = [...tasks.querySelectorAll("input")];', '    boxes = [...tasks.querySelectorAll("input[type=checkbox]")];'),
        ("    clearInterval(timer);", "    forgetDiagnostic();\n    clearInterval(timer);"),
        ("    admin.disabled = !stamp;", '''    $("diagnostic").disabled = !ok || !stamp;
    admin.disabled = !diagnosticActive() || !diagnostic.passed;'''),
        ('    const ok = connected();', '''    const ok = connected();
    const late = !!result?.ok && scope === "live" && staleLink();
    set("reportReference", result ? "확인 번호 " + result.ticket + (late ? " · 유효 시간 만료" : "") : "");
    if (late) {
      set("status","접속 점검 결과가 만료됐습니다.","issue");
      set("advice","설치 확인 탭으로 돌아가서 현재 명령을 다시 실행한 후 결과를 여세요.");
    }'''),
        ('    } else if (!complete) {', '''    } else if (stamp && !diagnosticActive()) {
      set("verdict","관리자가 점검한 뒤 내려받은 진단 JSON을 확인하세요.");
    } else if (diagnosticActive() && !diagnostic.passed) {
      set("verdict","접속은 가능하지만 서버 운영에 확인할 항목이 있습니다.","issue");
    } else if (!complete) {'''),
        ("autograde-field-notes-2", "autograde-field-notes-3"),
        ("const raw = JSON.stringify({schema, version, edition, saved, selected});",
         "const raw = JSON.stringify({schema, version, edition, saved, selected, proof:proof()});"),
        ('if (JSON.stringify({schema, version, edition, saved, selected}) !== raw ||',
         'const p = priorProof(row, selected);\n      if (JSON.stringify({schema, version, edition, saved, selected, proof:p}) !== raw ||'),
        ('" · 저장 당시 " + selected.length + "건 선택");',
         '''" · 저장 당시 " + selected.length + "건 선택 · " + targets[p.target] +
        " · 확인 번호 " + p.receipt + (p.complete ? " · 당시 현장 확인 완료" : " · 확인 중 저장"));'''),
    ]
    for before, after in changes:
        text = _once(text, before, after)
    for tag in ("style", "script"):
        text = _once(text, _hash(base, tag), _hash(text, tag))
    return text.encode()
