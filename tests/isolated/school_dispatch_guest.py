"""Runs only with a synthetic shipment, a disposable filesystem and no signing material."""
from hashlib import file_digest
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys


def digest(path):
    with path.open("rb") as f:
        return file_digest(f, "sha256").hexdigest()


def inventory(folder):
    return {str(f.relative_to(folder)): digest(f) for f in folder.rglob("*") if f.is_file()}


def trial(target, edition):
    root = Path.cwd().resolve(strict=True)
    shipment = root / "shipment"
    support, order = shipment / "support", shipment / "order"
    tool = root / "tool/School-Receive.pyz"
    pin = (root / "test.pin").read_text()
    original = inventory(shipment)
    org, number = "ORG-TEST00000001", "ORD-TEST00000001"
    assert len(original) == 13 and pin.startswith("SHA256:") and os.getuid() != 0
    assert not list(root.glob("*.key"))
    target_cpu = target.split("-")[1]
    assert platform.machine() in (("aarch64", "arm64") if target_cpu == "arm64" else ("x86_64",))
    dest = root / "classroom"
    auth = {"shipment": shipment, "fingerprint": pin, "institution": org, "order-id": number,
            "expect": edition, "target": target}
    denials = []

    def call(action, error=None, **override):
        opts = dict(auth, **override)
        if action == "prepare":
            opts["output"] = dest
        args = [arg for key, val in opts.items() for arg in ("--" + key, val)]
        result = subprocess.run([sys.executable, "-ISB", tool, action, "--json", *args],
                                capture_output=True, timeout=240)
        assert not result.stderr and not any(v.encode() in result.stdout for v in [org, number, pin, str(root)])
        data = json.loads(result.stdout)
        assert result.returncode == int(error is not None) and data["ok"] == (error is None), data.get("stage")
        assert not any(data[k] for k in ("production_approved", "redistribution_approved", "installed", "service_started"))
        assert not list(root.glob(".ag-receive-*"))
        if error:
            assert data["stage"] == error and (not dest.exists() or error == "location"), (error, data["stage"])
            denials.append(error)
        else:
            assert data["verified_files"] == 11 and data["verified_signatures"] == 3 and data["recipient_matched"]
            assert data["dispatch_sha256"] == digest(support / "dispatch.json")
            assert data["receiver_sha256"] == digest(tool) and data["target"] == target and data["edition"] == edition
        return data

    check = call("check")
    assert not dest.exists() and check["prepared_server_files"] == 0
    call("prepare", "match", institution="ORG-TEST00000002")
    call("prepare", "match", **{"order-id": "ORD-TEST00000002"})
    call("prepare", "delivery", expect="google" if edition == "standard" else "standard")
    call("prepare", "target", target="macos-arm64" if target.startswith("ubuntu") else "ubuntu-amd64")
    call("prepare", "signature", fingerprint=pin[:7] + ("A" if pin[7] != "A" else "B") + pin[8:])
    grader = f"Autograde-Python-Grader-linux-{target_cpu}.pyz"
    school = "Autograde-School-3405e7cc80d5.zip"
    for name, error in (("dispatch.json", "signature"), ("dispatch.json.sig", "signature"),
                        ("components.html", "components"), (grader, "grader"), ("grader-notices.txt", "grader"),
                        (school, "school")):
        with (support / name).open("r+b", buffering=0) as f:
            old = f.read(1)
            try:
                f.seek(0)
                f.write(bytes([old[0] ^ 1]))
                call("prepare", error)
            finally:
                f.seek(0)
                f.write(old)
    signature = support / "dispatch.json.sig"
    saved = signature.read_bytes()
    try:
        signature.write_bytes((order / "portal/delivery.json.sig").read_bytes())
        call("prepare", "signature")
    finally:
        signature.write_bytes(saved)
    source = root / "tool/README.md"
    command, = re.findall(r'```bash\n([^\x60]+?)\n```', source.read_text())

    def guided(answer, expected, failed=False):
        args = "\n".join([expected, edition, org, number, pin, answer, ""])
        env = {**os.environ, "PATH": str(Path(sys.executable).parent) + ":/usr/bin:/bin"}
        proc = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", command],
                              input=args, text=True, capture_output=True, timeout=300, env=env)
        assert proc.returncode == int(failed)
        assert all(v not in proc.stdout + proc.stderr for v in (pin, org, number, str(root)))
        if not failed:
            assert not proc.stderr and check["dispatch_sha256"] in proc.stdout
        else:
            assert not proc.stdout and "지문" in proc.stderr
        return proc.stdout

    guided("yes", "0" * 64, failed=True)
    assert not dest.exists()
    assert "확인만" in guided("", digest(tool)) and not dest.exists()
    if edition == "standard":
        assert "classroom/START.html" in guided("yes", digest(tool))
        result = json.loads((dest / "receipt.json").read_bytes())
    else:
        result = call("prepare")
        assert json.loads((dest / "receipt.json").read_bytes()) == result
    count = 503 if edition == "standard" else 504
    assert result == dict(check, action="prepare", prepared_server_files=count)
    assert all(v not in (dest / "START.html").read_text() for v in (pin, org, number, str(root)))
    assert check["dispatch_sha256"] in (dest / "START.html").read_text()
    assert all(not p.is_symlink() and p.stat().st_mode & 0o077 == 0 for p in (dest, *dest.rglob("*")))
    before = inventory(dest)
    assert len(before) == count + 17
    call("prepare", "location")
    for name in (grader, "grader-notices.txt", "components.html"):
        assert before[name] == original["support/" + name]
    for folder in (dest / "school", dest / "ready/Autograde-Institution-Python"):
        rows = {s.split("  ", 1)[1]: s.split("  ", 1)[0] for s in (folder / "SHA256SUMS").read_text().splitlines()}
        assert inventory(folder) == dict(rows, SHA256SUMS=digest(folder / "SHA256SUMS"))
    run = [sys.executable, "-ISB"]
    kit = json.loads(subprocess.check_output([*run, dest / "ready/Portal-Offline.pyz", "verify"], timeout=240))
    assert kit["ok"] and kit["temporary_removed"] and kit["target"] == target and not kit["service_started"]
    assert kit["edition"] == edition and kit["status"] == "verified"
    verify = json.loads(subprocess.check_output([*run, dest / grader, "--verify-only", "--json"], timeout=120))
    assert verify["ok"] and verify["arch"] == target_cpu and verify["status"] == "verified"
    if target == "macos-arm64":
        probe = json.loads(subprocess.check_output([*run, dest / grader, "--check", "--json"], timeout=120))
        assert probe["ok"] and probe["probe"] == "ok" and probe["status"] == "reused"
        assert probe["runner_image"] == check["runner_image"]
    assert before == inventory(dest) and original == inventory(shipment)
    return dict(passed=True, edition=edition, target=target, python=platform.python_version(), cpu=platform.machine(),
                tool_sha256=digest(tool), signatures=3, guarded_files=11, prepared_server_files=count,
                prepared_files=len(before), kit_verified=True, grader_verified=True, declined=True, wrong_tool_refused=True,
                unchanged=True, refused=denials, grader_execution=target == "macos-arm64",
                component_hash=before["components.html"], grader_hash=before[grader], notices_hash=before["grader-notices.txt"],
                desk_hash=original["support/" + school], installed=False, service_started=False, production_approved=False)


if __name__ == "__main__":
    os.umask(0o077)
    print(json.dumps(trial(*sys.argv[1:]), sort_keys=True))
