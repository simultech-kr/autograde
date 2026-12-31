"""Build an independent single-ZIP recipient and matching offline acceptance form."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path

from scripts import build_publication_handoff as delivery, build_guided_delivery as guided
from scripts import ubuntu_handover as handover
from scripts.portal_installer import first_class_intake as guide
from scripts.qa_files import _read, _require
from scripts.ubuntu_release import FIRST_CLASS, resolve

ROOT = Path(__file__).resolve().parents[1]
PROFILE = resolve(FIRST_CLASS)
# Both editions contain the same reviewed wheel. The source manifests differ.
WHEEL = "037926b519c46b6cd9727846f4e40d32ea02bcc653310a904cab9fc0012f7583"
FAIL = "첫 수업판의 검증 목록과 설치 원본을 확인하세요."


def profiles():
    result = {}
    for edition in delivery.EDITIONS:
        for arch in delivery.ARCHES:
            members = {f"Autograde-Portal-{edition}.zip": PROFILE.archives[edition],
                       delivery.installer.NAME: PROFILE.installer,
                       delivery.installer.RUNTIME.format(arch): delivery.installer.PINS[arch],
                       PROFILE.kit + ".zip": PROFILE.operations}
            page = delivery.render(edition, arch, dict(members), release=FIRST_CLASS)
            members["START.html"] = sha256(page).hexdigest()
            members["SHA256SUMS"] = sha256(delivery.shared._sums(members)).hexdigest()
            result[f"{edition}-{arch}"] = dict(members=members, installed=dict(
                manifest_sha256=PROFILE.manifests[edition], wheel_sha256=WHEEL, source_files=480, python_files=308))
    return result


def app(raw, profiles):
    paths = {"verifier.py": "delivery_signature/verify.py", "receipt_io.py": "institution_receiving/receive.py",
             "installed_check.py": "portal_installer/installed_check.py", "guided_receive.py": "portal_installer/guided_receive.py",
             "classroom_receive.py": "portal_installer/classroom_receive.py"}
    modules = {name: _read(ROOT / "scripts" / path, 65536) for name, path in paths.items()}
    modules["operations_identity.py"] = guided.identity(release=FIRST_CLASS)
    modules["__main__.py"] = ("from classroom_receive import main\n"
                              f"raise SystemExit(main({raw!r}, {profiles!r}, {FIRST_CLASS!r}))\n").encode()
    for name, body in modules.items():
        compile(body, name, "exec", dont_inherit=True)
    return delivery.installer._bundle(modules)


def checklist(spec):
    page = handover._seat_tasks(_read(handover.TEMPLATE, 65536).decode())
    start = page.index('  $("command").textContent=')
    end = page.index("  list.replaceChildren();", start)
    command = json.dumps(guide._COMMANDS["installed"].replace("@@KEY@@", "choice_key"))
    page = page[:start] + f'  $("command").textContent={command}.replaceAll("choice_key",choice());\n' + page[end:]
    changes = (
        ('<nav aria-label="서버 인수"><a href="#record">01 설치 기록</a><a href="#field">02 현장 확인</a>',
         '<nav aria-label="서버 인수"><a id="back" href="START.html#prepare">장비 준비</a>'
         '<a href="START.html#accept">파일 수령</a><a href="START.html#restore">복구 준비</a>'
         '<a href="#record" aria-current="page">현장 점검</a>', 1),
        ('let ready=false,serial=0;', '''let ready=false,serial=0;
const selection=location.hash.slice(1);
if(Object.hasOwn(spec.editions,selection)){
  const [ed,cpu]=selection.split("-");
  $("edition").value=ed;
  $("arch").value=cpu;
}''', 1),
        ('function reset(){', '''function reset(){
  document.querySelectorAll(".command-bar small").forEach(el=>{el.textContent=""});
  document.querySelectorAll('header a[href^="START.html"]').forEach(a=>{
    a.href="START.html?kit="+choice()+a.hash;
  });''', 1),
        ('<div class="inputs">', '''<label class="publisher" for="pin">발행자 공개키 지문</label>
<input type="text" id="pin" spellcheck="false" autocomplete="off" maxlength="50" aria-describedby="pin-help"
 placeholder="SHA256:…" autocapitalize="none">
<p class="extra" id="pin-help">기관 담당자가 별도로 받은 지문을 입력하세요. 검사 기록의 발행자와 비교합니다.</p>
<div class="inputs">''', 1),
        ('@media print{', '''.publisher{display:block;font-weight:650;margin:16px 0 6px}
#pin{display:block;width:min(100%,56ch);font:1rem/1.5 ui-monospace,monospace;min-height:46px;
padding:8px 12px;background:var(--paper);color:var(--ink);border:1px solid var(--edge);border-radius:6px}
@media print{.publisher,#pin{display:none}''', 1),
        ('  const row=spec.editions[choice()];',
         '''  if(msg.publisher_fingerprint!==$("pin").value.trim())throw Error("publisher");
  const row=spec.editions[choice()];''', 1),
        ('const messages={failed:', '''const messages={publisher:"발행자 지문과 기록이 다릅니다. 별도 경로로 받은 지문과 설치 기록을 확인하세요.",
  failed:''', 1),
        ('$("open").onclick=()=>{reset();$("file").click()};', '''$("pin").oninput=reset;
$("open").onclick=()=>{
  reset();
  if(!/^SHA256:[A-Za-z0-9+/]{43}$/.test($("pin").value.trim())){
    $("alert").textContent="SHA256:으로 시작하는 발행자 공개키 지문 50자를 먼저 입력하세요.";
    $("pin").focus();
    return;
  }
  $("file").click();
};''', 1),
        ("Receive.pyz", "Classroom.pyz", 2),
        ('window.addEventListener("pagehide",reset);', '''window.addEventListener("pagehide",()=>{$("pin").value="";reset()});''', 1),
        ('최신 점수와 이전 최고점이 맞습니다.', '덧셈 과제의 최신 점수는 60점, 이전 최고점은 100점입니다.', 1),
        ("수령 도구를 실행했습니다.", "수령 도구로 설치 ZIP 한 개의 서명을 확인했습니다.", 1),
        (' ["백업과 복원",', ''' ["원본 서버를 잃기 전 준비","recovery/README.md를 따라 별도 매체에 백업, 복구 준비 기록과 파기 이력을 보관하고 독립 대장의 지문과 대조했습니다."],
 ["백업과 복원",''', 1),
        ("설치 기록은 서명되지 않은 보고서입니다.", "설치 기록은 서명되지 않은 보고서입니다. 웹 빌드·채점기·실행 상태는 직접 점검하세요.", 1),
        ("@@RELEASE@@", FIRST_CLASS, 1),
        ("@@DATA@@", json.dumps(spec, sort_keys=True, separators=(",", ":")), 1),
        ('</style>', guide.COMMON_STYLE + '</style>', 1),
        ('</script>', guide.COPY + '</script>', 1),
    )
    for old, new, count in changes:
        _require(page.count(old) == count and (old != "@@DATA@@" or "<" not in new and ">" not in new), FAIL)
        page = page.replace(old, new)
    for tag in ("style", "script"):
        start, end = f"<{tag}>", f"</{tag}>"
        _require(page.count(start) == page.count(end) == 1, FAIL)
        inside = page.split(start)[1].split(end)[0]
        page = page.replace(f"@@{tag.upper()}@@", b64encode(sha256(inside.encode()).digest()).decode())
    _require("@@" not in page, FAIL)
    return page.encode()


def companion(raw, rows):
    delivery._approved_files(raw, PROFILE)
    builds = profiles()
    selections = {}
    for (ed, cpu), supplied in rows.items():
        key = f"{ed}-{cpu}"
        name = delivery.filename(ed, cpu, release=FIRST_CLASS)
        row = delivery.trust._select(raw, name, "institution")
        _require(row == supplied and row["release"] == FIRST_CLASS, FAIL)
        selections[key] = dict(installed=builds[key]["installed"], artifacts={name: row["sha256"]})
    _require(selections.keys() == builds.keys(), FAIL)
    spec = dict(release=FIRST_CLASS, manifest=sha256(raw).hexdigest(), editions=selections)
    return {"Classroom.pyz": app(raw, builds), "handover.html": checklist(spec)}
