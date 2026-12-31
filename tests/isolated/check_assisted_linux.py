"""Check the offline support CLI on Ubuntu AMD64. No deployment or host mounts."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import secrets
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_assisted_update as kit
from scripts.qa_files import _cli_path, _require

IMAGE = "sha256:9116b511fe5eb74b0ac2a06c8c7086a48dc4833218a013345e3b0a2557e761b0"

GUEST = r'''
import hashlib, json, os, platform, sqlite3, subprocess, sys, tempfile
from pathlib import Path

assert not sys.flags.optimize and os.geteuid() == 1000
os.umask(0o077)
release = platform.freedesktop_os_release()
assert (release["ID"], release["VERSION_ID"], platform.machine()) == ("ubuntu", "24.04", "x86_64")
data = sys.stdin.buffer.read()
assert hashlib.sha256(data).hexdigest() == sys.argv[1]
private = "synthetic-private-0827"
cli, simulated = [], []

def record(row, code, state="unknown"):
    assert row["ok"] is False and row["code"] == code and row["state"] == state
    assert row["platform"] == "linux" and row["cpu"] == "amd64"
    assert private not in json.dumps(row) and "/tmp/" not in json.dumps(row)
    assert set(row) == set("ok code stage state operation platform cpu elapsed_seconds signal message next_action release".split())
    return row["code"]

with tempfile.TemporaryDirectory(dir="/tmp") as directory:
    base = Path(directory)
    tool = base / "operator.pyz"
    tool.write_bytes(data)
    root = base / private
    root.mkdir()
    plan = ["--root", str(root), "--installer", str(base / "synthetic.zip"), "upgrade-plan"]
    def invoke(args, rc, expected, state="unknown"):
        proc = subprocess.run([sys.executable, "-ISB", tool, *args], capture_output=True, timeout=12)
        assert proc.returncode == rc and not proc.stdout
        assert len(proc.stderr.splitlines()) == 1 and private.encode() not in proc.stderr
        cli.append(record(json.loads(proc.stderr), expected, state))
    invoke([private], 2, "UPD-ARGUMENT")
    invoke(plan, 1, "UPD-ROOT")
    assert not list(root.iterdir())
    (root / "deployment.json").write_text(json.dumps({"install_dir": str(root)}))
    (root / "run").mkdir()
    journal = root / "run/upgrade.json"
    journal.write_text("{}")
    invoke(plan, 1, "UPD-RECOVER", "recovery_required")
    assert journal.read_bytes() == b"{}"

    # Feed synthetic engine output to the actual adapter in the archive.
    # No worker is killed, and a missing receipt must not claim a restoration.
    sys.path.insert(0, str(tool))
    from assisted_cli import Attempt
    from assisted_diagnostics import failure
    from operator_checks import result_line
    attempt = Attempt(failure)
    attempt.operation = "upgrade"
    notice = b"Next.js build worker exited with code: null and signal: SIGSEGV\n"
    message = "전환 실패로 기존 버전을 복구했습니다. 서비스는 중지 상태입니다. npm failed (exit 1); check its output."
    receipt = json.dumps(dict(ok=False, error="RuntimeError", message=message, path=private)).encode()
    result = subprocess.CompletedProcess([], 1, private.encode(), notice + receipt + b"\n")
    response = attempt.response(result, result_line)
    simulated.append(record(response, "UPD-WEB-SIGNAL", "previous_restored"))
    assert response["signal"] == "SIGSEGV"
    result.stderr = notice + private.encode()
    response = attempt.response(result, result_line)
    simulated.append(record(response, "UPD-RECEIPT"))
    assert response["signal"] is None
assert not base.exists()
print(json.dumps(dict(cli=cli, simulated=simulated, system=release["PRETTY_NAME"], cpu=platform.machine(),
                      python=platform.python_version(), sqlite=sqlite3.sqlite_version, scratch_removed=True)))
'''


def check(guide):
    kit.build(guide, check=True)
    binary = kit.package()
    name = "autograde-support-" + secrets.token_hex(12)
    cmd = ["docker", "run", "--rm", "--name", name, "--pull=never", "--platform", "linux/amd64",
           "--network", "none", "--read-only", "--tmpfs", "/tmp:rw,nosuid,nodev,size=32m",
           "--cap-drop", "ALL", "--security-opt", "no-new-privileges=true", "--user", "1000:1000",
           "--memory=256m", "--pids-limit", "48", "--entrypoint", "/usr/bin/python3.12", "-i",
           IMAGE, "-ISB", "-c", GUEST, sha256(binary).hexdigest()]
    try:
        run = subprocess.run(cmd, input=binary, capture_output=True, timeout=70)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "rm", "-f", name], capture_output=True, timeout=15)
        raise
    present = subprocess.check_output(["docker", "ps", "-a", "--filter", "name=^/" + name + "$", "-q"], timeout=15)
    _require(not present.strip(), "시험 컨테이너가 남았습니다.")
    _require(run.returncode == 0 and not run.stderr, "Ubuntu 진단 시험 실행 환경과 결과를 점검하세요.")
    result = json.loads(run.stdout)
    return dict(result, image=IMAGE, passed=True, host_cpu=platform.machine(), network=False, container_removed=True,
                updater_sha256=kit.PIN, synthetic=True, production_approved=False)


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--guide", type=_cli_path, required=True)
    print(json.dumps(check(cli.parse_args().guide), indent=2, sort_keys=True))
