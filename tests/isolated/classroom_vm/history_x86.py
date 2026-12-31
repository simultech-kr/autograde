"""Ubuntu AMD64 rehearsal of the 3405e7cc80d5 installation, update and field checks."""
from hashlib import sha256
from inspect import getsource
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
from check_field_trial import _private_module
from scripts.qa_files import _read, _require

# Pin the ARM source reused by this adapter. Never retarget the previous readiness run.
ERROR = "AMD64 시험의 설치판, 수업 시나리오와 현장 점검 기록을 확인하세요."
for name, pin in (
    ("history_ubuntu.py", "9e0ad9109ee5641439f4d3cdff558b877ebf4815a13fbd283a0e620be2cd61ba"),
    ("history_guest.py", "3528a1be6857d74c809dafe9d3859b5c8e66b871bd67c17c608cdc9bd3b7202e"),
):
    _require(sha256(_read(HERE / name, 65536)).hexdigest() == pin, ERROR)

history = _private_module("history_ubuntu")
inputs = history.inputs
amd = inputs.prior.amd
MAC, EDITIONS, IMAGE, CHECKER = history.MAC, history.EDITIONS, history.IMAGE, history.CHECKER
RELEASE = "3405e7cc80d5"
_require(history.kit.LABEL == RELEASE and history.COMMITS[2][:12] == RELEASE, ERROR)


def _durations(admin, full):
    """Send only stage names and bounded numbers. Diagnostics cannot mask the original assertion."""
    stages = (("next", "Next.js"), ("external", "외부 연결"), ("portal", "포털"), ("engine", "채점 엔진"),
              ("image", "검증 이미지"), ("python", "예제 채점"), ("exports", "임시 ZIP"), ("local", "서버 집계"))
    scope = "python" if full else "basic"
    try:
        lines = admin.request(HISTORY + ".txt").decode().splitlines()
        title = "Python 예제 채점 요청" if full else "기본 점검"
        if title not in lines[3]:
            raise ValueError()
        fields = []
        for key, label in stages:
            item = re.search(r"(?:^| · )" + re.escape(label) + r" ([0-9,]{1,12}) ms(?: · |$)", lines[4])
            if item and 0 <= (value := int(item[1].replace(",", ""))) <= 3600000:
                fields.append(key + "=" + str(value))
        if not fields:
            raise ValueError()
        print("[trial] stage_ms", scope, *fields, flush=True)
    except Exception:
        print("[trial] stage_ms", scope, "unavailable", flush=True)


def _observe(admin, report, checks, full):
    scope = "python" if full else "basic"
    state = next((tag for tag in ("attention", "ready", "stale", "checking", "not_checked")
                  if report.get("state") == tag), "other")
    print("[trial] completed", scope, state, flush=True)
    _durations(admin, full)
    _failed_cards(checks)
    external = checks.get("external", {})
    validation = checks.get("validation", {})
    if full and (external.get("state") != "warning" or "14일 이내" not in external.get("summary", "")):
        print("[trial] readiness external unexpected", flush=True)
    if (full and "정답 100점, 오답 0점" not in validation.get("summary", "")) or (
            not full and validation.get("reasons") != ["image_only"]):
        print("[trial] validation scope mismatch", scope, flush=True)


def _replace(text, old, new):
    _require(text.count(old) == 1, ERROR)
    return text.replace(old, new)


def lesson():
    # Only the test client changes. Poll at the same interval as the production browser.
    source = history.history_guest.lesson().decode()
    for old, new in (
        (IMAGE, amd.IMAGE),
        ("timeout=30)", "timeout=120)"),
        ("deadline = time.monotonic() + 100\n", "deadline = time.monotonic() + 600\n"),
        ("until = time.monotonic() + 60\n", "until = time.monotonic() + 600\n"),
        ("    _failed_cards(checks)\n    assert all(checks[k]", "    _observe(admin, report, checks, True)\n    assert all(checks[k]"),
        ("    _failed_cards(checks)\n    assert all(checks[key]", "    _observe(admin, latest, checks, False)\n    assert all(checks[key]"),
    ):
        source = _replace(source, old, new)
    for name, phase in (("deadline", "python"), ("until", "basic")):
        marker = f"        assert time.monotonic() < {name}\n        time.sleep(.3)"
        source = _replace(source, marker, f'        if time.monotonic() >= {name}:\n'
                         f'            print("[trial] poll expired {phase}", flush=True)\n'
                         f'        assert time.monotonic() < {name}')
    _require(source.count(" + 600\n    while True:\n") == 2, ERROR)
    source = source.replace(" + 600\n    while True:\n", " + 600\n    while True:\n        time.sleep(2)\n")
    return (source + "\n\n" + getsource(_durations) + "\n\n" + getsource(_observe)).encode()


def payload(cpu, edition):
    _require(cpu == "amd64" and edition in EDITIONS, ERROR)
    parts = history.base.helpers()
    del parts["connection_release.py"]
    parts.update(history.history_guest.helpers())
    parts["connection_update_ide.py"] = amd.delayed_rollback(parts["connection_update_ide.py"])
    site = history.site
    parts[site.COMMAND] = site.files()[site.COMMAND]
    _require(sha256(parts[site.COMMAND]).hexdigest() == site.PIN, ERROR)
    field = (history._FIELD.replace("@COMMANDS@", repr(history._commands()))
             .replace("@RESULT@", repr(history.field_reference(edition)))
             .replace("@TOOL@", repr(site.COMMAND)).replace("@PIN@", repr(site.PIN)))
    program = inputs.guest(cpu).decode()
    for old, new in (
        ('"progress_release", "gradebook_release"', '"progress_release", "operations_history_release"'),
        ("        lesson.exercise(app, args)", field + "\n        lesson.exercise(app, args)"),
        ("        check_ports()\n        assert log",
         history._FRESH.replace("@ZIP@", repr(history.ZIP)) + "        check_ports()\n        assert log"),
        ('log["final_backup_receipts"] == 4', 'log["backup_receipts"] == 4'),
    ):
        program = _replace(program, old, new)
    parts["seat_update_guest.py"] = program.encode()
    parts["seat_lesson.py"] = lesson()
    for key, raw in parts.items():
        if key.endswith(".py"):
            compile(raw, key, "exec")
    return parts


inputs.payload = payload


def manifest(media, edition, tar=None, *, cpu):
    _require(cpu == "amd64" and edition in EDITIONS, ERROR)
    _require(history.site.build(media / history.site.FOLDER, check=True)["verified"], ERROR)
    return inputs.manifest(media, edition, tar, cpu=cpu)


def validate(data, edition, *, cpu):
    # check_seat_x86 has already validated the outer CPU, runtime, image and checker.
    # The fresh root must independently attest to the AMD64 grading image.
    _require(cpu == "amd64" and type(data) is dict and edition in EDITIONS, ERROR)
    result = dict(data)
    fresh = dict(history.fresh_reference(edition), image=amd.IMAGE)
    for key, expected in (("field_checks", history.field_reference(edition)), ("fresh_install", fresh)):
        _require(history.base.vm.encode(result.pop(key, None)) == history.base.vm.encode(expected), ERROR)
    inputs.validate(result, edition, cpu=cpu)
