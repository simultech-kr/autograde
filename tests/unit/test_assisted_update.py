"""Only the approved operator-facing reporter changes the updater. All checks remain enforced."""
from hashlib import sha256
from io import BytesIO
import json
import os
import subprocess
import sys
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("POSIX institutional maintenance", allow_module_level=True)

from scripts import build_assisted_update as build
from scripts.portal_update import assisted_cli as cli
from scripts.portal_update.assisted_diagnostics import ACTIONS, CATALOG, RESTORED, failure


PRIVATE = "COURSE_TEST_CANARY-0732 /tmp/student-folder"
SIGNAL = b"Next.js build worker exited with code: null and signal: SIGSEGV\n"
NPM = "npm failed (exit 1); check its output."


def test_original_engine_unchanged_byte_for_byte():
    base = build.reviewed.package()
    assert sha256(base).hexdigest() == build.reviewed.PIN
    tool = build.package()
    assert sha256(tool).hexdigest() == build.PIN and tool == build.package()
    with ZipFile(BytesIO(base)) as old, ZipFile(BytesIO(tool)) as new:
        assert set(new.namelist()) == set(old.namelist()) | {"assisted_cli.py", "assisted_diagnostics.py"}
        assert len(set(new.namelist())) == len(new.namelist())
        for name in old.namelist():
            if name != "__main__.py":
                assert old.read(name) == new.read(name)
        before, after = (archive.read("__main__.py").decode() for archive in (old, new))
        assert before[:before.index("def run(")] == after[:after.index("def run(")]
        for check in ("check_route(", "installed(root,", "verify_result(", "stage(args.installer.",
                      "subprocess.run(cmd, cwd=work, capture_output=True)"):
            assert 0 < before.count(check) == after.count(check)


@pytest.mark.parametrize("code,phase,message", [
    ("UPD-ARGUMENT", "command", PRIVATE),
    ("UPD-RUNTIME", "preflight", "설치 소유자 계정에서 Python 3.12"),
    ("UPD-ROOT", "preflight", PRIVATE),
    ("UPD-MEDIA", "media", PRIVATE),
    ("UPD-BUSY", "engine", "서버·채점 작업·설정 편집을 중지하고 다시 시도하세요."),
    ("UPD-BACKUP", "engine", "backup_mismatch · backup_incomplete · " + PRIVATE),
    ("UPD-BACKUP-STALE", "engine", "backup_mismatch · backup_not_current · " + PRIVATE),
    ("UPD-SPACE", "engine", "[Errno 28] No space left on device " + PRIVATE),
    ("UPD-NPM", "engine", NPM),
    ("UPD-WEB-START", "engine", "설치된 Next.js 포털을 시험용 로컬 포트에서 열지 못했습니다."),
    ("UPD-WEB-HTTP", "engine", "Next.js 시험 실패 · " + PRIVATE),
    ("UPD-TIMEOUT", "engine", "Command " + PRIVATE + " timed out after 900 seconds"),
    ("UPD-RECOVER", "preflight", "전환 기록이 남아 있습니다. 서버를 중지하고 recover-upgrade를 실행하세요."),
    ("UPD-RECEIPT", "verification", PRIVATE),
    ("UPD-UNKNOWN", "engine", PRIVATE + " failed; trace " + NPM),
])
def test_catalog_never_copies_input(code, phase, message):
    data = failure("upgrade", message, phase=phase, stderr=PRIVATE.encode(), elapsed=1.99)
    assert data["code"] == code and data["ok"] is False and data["elapsed_seconds"] == 1
    assert (data["stage"], data["message"]) == CATALOG[code][:2]
    assert data["state"] == ("recovery_required" if code == "UPD-RECOVER" else "unknown")
    assert PRIVATE not in json.dumps(data, ensure_ascii=False)


@pytest.mark.parametrize("where", ["stdout", "stderr"])
@pytest.mark.parametrize("sig", ["SIGSEGV", "SIGKILL", "SIGTRAP", "SIGBUS", "SIGILL", "SIGABRT", "SIGTERM"])
def test_known_worker_exit_requires_correlated_error(where, sig):
    stream = PRIVATE.encode() + b"\n" + SIGNAL.replace(b"SIGSEGV", sig.encode())
    data = failure("rollback", RESTORED + NPM, **{where: stream})
    assert data["code"] == "UPD-WEB-SIGNAL" and data["state"] == "previous_restored"
    assert data["signal"] == sig and PRIVATE not in json.dumps(data)
    for text in (PRIVATE, "node failed", NPM + PRIVATE):
        assert failure("upgrade", text, **{where: stream})["signal"] is None


@pytest.mark.parametrize("stream", [
    b"SIGSEGV", b"credential" + SIGNAL, SIGNAL[:-1] + PRIVATE.encode(),
    SIGNAL + SIGNAL.replace(b"SIGSEGV", b"SIGKILL"), b"crash", b"\xff",
])
def test_no_signal_inferred_from_unrelated_lines(stream):
    row = failure("upgrade", NPM, stderr=stream)
    assert row["signal"] is None and row["code"] == "UPD-NPM"


@pytest.mark.parametrize("rc,raw", [
    (1, b""), (1, b"invalid"), (-9, b'{"ok":false,"message":"pending"}'),
    (1, b'{"ok":false,"ok":false,"message":"no"}'),
    (0, b'{"ok":false,"message":"fail"}'), (1, b'{"ok":true,"result":{}}'),
    (0, b'{"ok":true,"result":{"a":1,"a":2}}'), (0, b"\xff"),
])
def test_uncertain_end_cannot_be_mistaken_for_restoration(rc, raw):
    def last(process):
        obj = json.loads(raw)
        if obj["ok"] is not (rc == 0):
            raise ValueError(PRIVATE)
        return obj
    process = SimpleNamespace(returncode=rc, stdout=raw, stderr=raw)
    attempt = cli.Attempt(failure)
    attempt.operation = "rollback"
    report = attempt.response(process, last)
    assert report["state"] == "unknown" and report["code"] == "UPD-RECEIPT"
    assert "upgrade-plan" in report["next_action"]


def test_successes_are_unchanged_and_internal_failures_are_hidden(capsys):
    for operation in ACTIONS:
        parser = SimpleNamespace(parse_args=lambda: SimpleNamespace(action=operation))

        def complete(args, attempt):
            return {"ok": True, "result": {"status": "same"}}

        assert cli.dispatch(parser, complete, failure) == 0
        normal = capsys.readouterr()
        assert not normal.err and json.loads(normal.out) == complete(None, None)
        for fault, code, rc in [(RuntimeError(PRIVATE), "UPD-RECEIPT", 1),
                                (KeyboardInterrupt(), "UPD-RECEIPT", 130)]:
            calls = []

            def fail(args, attempt):
                calls.append(args.action)
                attempt.phase = "verification"
                raise fault

            assert cli.dispatch(parser, fail, failure) == rc
            output = capsys.readouterr()
            assert calls == [operation] and not output.out
            assert len(output.err.splitlines()) == 1 and PRIVATE not in output.err
            assert json.loads(output.err)["code"] == code


def test_standalone_kit_and_nonidentifying_cli_errors(tmp_path):
    out = tmp_path.resolve() / build.FOLDER
    build.build(out)
    build.build(out, check=True)
    with pytest.raises(FileExistsError):
        build.build(out)
    binary = out / build.NAME
    real_root = tmp_path.resolve() / PRIVATE.split()[0]
    real_root.mkdir(mode=0o700)
    for args, expected, rc in [
        ([PRIVATE], "UPD-ARGUMENT", 2),
        (["--root", str(real_root), "--installer", str(real_root.parent / "input.zip"),
          "--wrong-option", PRIVATE], "UPD-ARGUMENT", 2),
        (["--root", str(real_root), "--installer", str(real_root.parent / "input.zip")], "UPD-ROOT", 1),
    ]:
        result = subprocess.run([sys.executable, "-ISB", binary, *args], capture_output=True, timeout=10)
        assert result.returncode == rc and not result.stdout
        assert len(result.stderr.splitlines()) == 1 and real_root.name.encode() not in result.stderr
        assert json.loads(result.stderr)["code"] == expected
        assert not any(real_root.iterdir())
    for name in os.listdir(out):
        path = out / name
        before = path.read_bytes()
        path.write_bytes(before + b" ")
        with pytest.raises((OSError, ValueError)):
            build.build(out, check=True)
        assert path.read_bytes() == before + b" "
        path.write_bytes(before)
    (out / "unexpected").touch()
    with pytest.raises(ValueError):
        build.build(out, check=True)
