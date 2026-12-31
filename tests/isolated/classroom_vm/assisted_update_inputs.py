"""Inputs and completion checks for the two offline Ubuntu maintenance trials."""
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_field_trial import _private_module
import connection_x86_inputs as amd
from scripts import build_assisted_update as kit
from scripts.delivery_signature.verify import _regular, _unique
from scripts.portal_update.assisted_diagnostics import failure
from scripts.qa_files import _read, _require

# Use an isolated copy so old evidence and old harnesses continue to work.
base = _private_module("connection_update_payload")
EDITIONS, IMAGE, CHECKER = base.EDITIONS, base.IMAGE, base.CHECKER
ERROR = "진단판 지문과 실제 중단·복원 및 수업 기록을 확인하세요."
MAC = {
    "standard": "2337b4602847de713f931969fcf8fb312cae69b59cfdc37367d60609dba65bc6",
    "google": "19acd143833ecd9cbcaa342020b322146c58572932628f52a2d27aee321eb53c",
}
GUEST = {
    "arm64": "af5691107adcf197ee0154809c554bad1ba996c90ad8b1aee9ea137955f60711",
    "amd64": "608bd2f53f32a5d0e3e24e9139bab4b4b833e275bf1039fb6c4d2d09d039818a",
}
STALE = "backup_mismatch · backup_not_latest · synthetic"
PENDING = "전환 기록이 남아 있습니다. 서버를 중지하고 recover-upgrade를 실행하세요."
CASES = [("upgrade", STALE), ("rollback", STALE), ("upgrade-plan", PENDING)]


def reference(edition):
    _require(edition in EDITIONS, ERROR)
    raw = _read(ROOT / "docs/testing/assets/seat172" / (edition + ".json"), 64 << 10)
    _require(sha256(raw).hexdigest() == MAC[edition], ERROR)
    row = json.loads(raw, object_pairs_hook=_unique)
    _require(type(row["bytes"]) is int and row["bytes"] > 0 and row == dict(
        base.reference(edition), bytes=row["bytes"], updater_sha256=kit.PIN), ERROR)
    return row


base.trial.reference = reference


def expected(cpu):
    _require(cpu in GUEST, ERROR)
    return [dict(failure(op, reason), platform="linux", cpu=cpu) for op, reason in CASES]


def validate(data, edition, retry=False, *, cpu="arm64"):
    _require(type(data) is dict, ERROR)
    trial = dict(data)
    observations = trial.pop("diagnostics", None)
    _require(type(observations) is list and len(observations) == len(CASES), ERROR)
    for receipt, template in zip(observations, expected(cpu), strict=True):
        elapsed = receipt.get("elapsed_seconds") if type(receipt) is dict else None
        _require(type(elapsed) is int and elapsed >= 0 and base.vm.encode(receipt) ==
                 base.vm.encode(dict(template, elapsed_seconds=elapsed)), ERROR)
    base.validate(trial, edition, retry)


# Capture the actual child result, compare it byte-for-byte, then preserve the
# original assertions. Any unexpected reply stays on the guest.
_OBSERVE = r'''
        notices = []
        templates = @TEMPLATES@

        def observe(cmd, **kwargs):
            result = subprocess.run(cmd, **kwargs)
            if cmd[2] == args.updater and result.returncode:
                assert result.returncode == 1 and not result.stdout
                row = json.loads(result.stderr)
                elapsed = row["elapsed_seconds"]
                assert type(elapsed) is int and elapsed >= 0
                expected_row = dict(templates[len(notices)], elapsed_seconds=elapsed)
                assert cmd[7] == row["operation"] and row == expected_row
                assert result.stderr == (json.dumps(expected_row, ensure_ascii=False) + "\n").encode()
                notices.append(row)
                print("diagnostic", row["operation"], row["code"], row["state"], flush=True)
            return result

        lesson.update.subprocess = SimpleNamespace(run=observe)
'''

# Query a real, incomplete installation after the original source has moved.
# A read-only plan must fail and leave the recovery record intact.
_PROBE = r'''
    pending = journal.read_bytes(), record.read_bytes()
    probe = [sys.executable, "-ISB", args.updater, "--root", root, "--installer", args.target, "upgrade-plan"]
    probe_result = lesson.update.subprocess.run(probe, cwd=app.stage, env=app.env, capture_output=True, timeout=120)
    assert probe_result.returncode == 1 and not os.path.lexists(root / "source")
    assert pending == (journal.read_bytes(), record.read_bytes())
'''


def guest(cpu):
    source = amd.guest() if cpu == "amd64" else base.guest()
    _require(sha256(source).hexdigest() == GUEST[cpu], ERROR)
    text = source.decode()
    for old, new in [
            (base.kit.PIN, kit.PIN),
            ("        lesson.exercise(app, args)", _OBSERVE.replace("@TEMPLATES@", repr(expected(cpu)))
             + "        lesson.exercise(app, args)"),
            ('    recovered = lesson.update._invoke(app, args, "recover-upgrade")',
             _PROBE + '    recovered = lesson.update._invoke(app, args, "recover-upgrade")'),
            ("        interrupted_switch(app, args, lesson)", "        interrupted_switch(app, args, lesson)\n"
             "        assert len(notices) == len(templates)\n        log['diagnostics'] = notices")]:
        _require(text.count(old) == 1, ERROR)
        text = text.replace(old, new)
    compile(text, "seat_update_guest.py", "exec")
    return text.encode()


# Extra evidence for the two failures observed on the emulated Google edition.
# Inject only in the guest test client, inside its existing failure branch.
# No raw output, URLs, paths, command lines or credentials leave the guest.
EARLY_AMD_GUEST = "c7ac9b262f62044af15a5104cb6dcce688d5484e3ceec600a00a0d55d6b64100"
_FAILURE = r'''
            if verb in ("install", "check", "start", "preflight", "stop"):
                print("[deploy]", verb, "exit", proc.returncode, flush=True)
                for token in (b"TimeoutExpired", b"timed out", b"SIGSEGV", b"SIGBUS", b"SIGILL",
                              b"npm failed", b"node failed", b"python failed", b"ENOMEM",
                              b"No space left", b"Permission denied", b"SIGKILL", b"RuntimeError"):
                    if token in proc.stderr or token in proc.stdout:
                        print("[deploy] category", token.decode(), flush=True)
                if verb == "check" and proc.returncode == 2:
                    try:
                        data = json.loads(proc.stdout)
                    except (ValueError, RecursionError):
                        data = None
                    info = data.get("result") if type(data) is dict else None
                    for group in ("internal", "https"):
                        flags = info.get(group) if type(info) is dict else None
                        for name in ("api", "web", "api_route", "next", "instructor_login",
                                     "instructor_portal", "student_portal", "student_bootstrap"):
                            if type(flags) is dict and flags.get(name) is False:
                                print("[deploy]", group, name, "failed", flush=True)
'''


def diagnostic_guest(program):
    _require(sha256(program).hexdigest() == EARLY_AMD_GUEST, ERROR)
    point = b'    python, *_ = tools["trial"]._driver(WORK, src, driver, env)'
    _require(program.count(point) == 1, ERROR)
    patch = f'''
    client = "tests/isolated/check_rubric_installation.py"
    branch = b"        if proc.returncode and not denied:"
    assert driver[client].count(branch) == 1
    driver[client] = driver[client].replace(branch, branch + {_FAILURE.encode()!r})
    compile(driver[client], client, "exec")
'''
    observed = program.replace(point, patch.encode() + point)
    compile(observed, "seat_update_guest.py", "exec")
    return observed


def manifest(media, edition, tar=None, *, retry=False, cpu="arm64"):
    _require(not retry and cpu in GUEST and reference(edition)["operator_zip"] == edition, ERROR)
    kit.build(media / kit.FOLDER, check=True)
    files = {
        name: (media / ("Autograde-Portal-Review-" + base.COMMITS[i][:12]) / "candidate/portal"
               / f"Autograde-Portal-{edition}.zip", base.INSTALLERS[edition, i], 34 << 20)
        for i, name in enumerate(("old.zip", "new.zip"), 1)
    }
    files["update.pyz"] = (media / kit.FOLDER / kit.NAME, kit.PIN, 1 << 20)
    if cpu == "amd64":
        checker = media / ("Autograde-Ubuntu-Check-" + amd.build_retry_field.RELEASE)
        files["checker.pyz"] = (checker / "Autograde-Check-ubuntu-amd64.pyz", amd.CHECKER, 160 << 20)
    else:
        files["checker.pyz"] = (media / "Autograde-Ubuntu-Check-58b007f9d7f6/Autograde-Check.pyz", CHECKER, 160 << 20)
    pins = {}

    def add(name, stream, length):
        if tar is not None:
            entry = tarfile.TarInfo(name)
            entry.size, entry.mode = length, 0o600
            tar.addfile(entry, stream)

    for name, (path, pin, limit) in files.items():
        with _regular(path) as (stream, length):
            _require(0 < length <= limit and file_digest(stream, "sha256").hexdigest() == pin, ERROR)
            pins[name] = pin
            stream.seek(0)
            add(name, stream, length)
    payload = base.helpers()
    payload["seat_update_guest.py"] = guest(cpu)
    payload["seat_lesson.py"] = base.lesson()
    if cpu == "amd64":
        if edition == "google":
            payload["seat_update_guest.py"] = diagnostic_guest(payload["seat_update_guest.py"])
        payload["connection_update_ide.py"] = amd.delayed_rollback(payload["connection_update_ide.py"])
        _require(payload["seat_lesson.py"].count(IMAGE.encode()) == 1, ERROR)
        payload["seat_lesson.py"] = payload["seat_lesson.py"].replace(IMAGE.encode(), amd.IMAGE.encode())
    else:
        payload["fast_update_trial"] = base.vm.DRIVER.replace(b"login_update_guest.py", b"seat_update_guest.py").replace(
            b"@EDITION@", edition.encode("ascii"))
    for name, data in payload.items():
        if name.endswith(".py"):
            compile(data, name, "exec")
        pins[name] = sha256(data).hexdigest()
        add(name, BytesIO(data), len(data))
    listing = base.vm.arm.run.sums(pins)
    add("SHA256SUMS", BytesIO(listing), len(listing))
    return pins
