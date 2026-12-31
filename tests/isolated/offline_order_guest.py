"""Run in a disposable test folder on the receiving OS. Outputs no key or filesystem path."""
from hashlib import file_digest
import json
import os
from pathlib import Path
import platform
import subprocess
import sys


def digest(path):
    with path.open("rb") as src:
        return file_digest(src, "sha256").hexdigest()


def inventory(folder):
    return {x.relative_to(folder).as_posix(): digest(x) for x in folder.rglob("*") if x.is_file()}


def trial(target, edition):
    root = Path.cwd().resolve()
    tool = root / "tool/Offline-Intake.pyz"
    order = root / "order"
    extra = order / "offline"
    pin = (root / "test.pin").read_text().strip()
    original = inventory(order)
    assert len(original) == 7 and pin.startswith("SHA256:") and os.getuid() != 0
    package = extra / f"Portal-Offline-{edition}-{target}.pyz"
    guide = extra / f"Guide-{edition}-{target}.html"
    proof = extra / "offline.json.sig"
    ready = root / "새 설치 준비"
    denied = []
    count = 501 if edition == "standard" else 502

    def run(action, failure=None, *, selected=edition, key=pin, other=None):
        args = [sys.executable, "-ISB", tool, action, "--delivery", order, "--fingerprint", key,
                "--expect", selected, "--json"]
        if other:
            args += ["--target", other]
        if action == "prepare":
            args += ["--output", ready]
        result = subprocess.run(args, capture_output=True, timeout=180)
        assert not result.stderr and str(root).encode() not in result.stdout, (action, failure, result.returncode)
        report = json.loads(result.stdout)
        assert result.returncode == int(bool(failure)) and report["ok"] == (not failure), (action, report.get("stage"))
        assert not report["production_approved"] and not list(root.glob(".ag-receive-*"))
        if failure:
            assert report["stage"] == failure and key.encode() not in result.stdout, (failure, report.get("stage"))
            assert not ready.exists() or failure == "location"
            denied.append(failure)
        else:
            assert report["target"] == target and report["edition"] == edition
            assert report["publisher_fingerprint"] == pin and report["signature_verified"] and report["offline_signature_verified"]
            assert report["prepared_files"] == (count + 2 if action == "prepare" else 0)
            assert not report["installed"] and not report["service_started"] and not report["redistribution_approved"]
            assert report["artifacts"] == {Path(k).name: v for k, v in original.items() if k.endswith((".zip", ".pyz", ".html"))}
        return report

    first = run("check")
    assert not ready.exists()
    run("prepare", "target", other="ubuntu-arm64" if target != "ubuntu-arm64" else "macos-arm64")
    run("prepare", "delivery", selected="standard" if edition == "google" else "google")
    run("prepare", "publisher", key=pin[:7] + ("A" if pin[7] != "A" else "B") + pin[8:])
    saved = proof.read_bytes()
    try:
        proof.write_bytes((order / "portal/delivery.json.sig").read_bytes())
        run("prepare", "offline_signature")
    finally:
        proof.write_bytes(saved)
    for path, error in ((package, "kit"), (guide, "guide")):
        with path.open("r+b", buffering=0) as stream:
            byte = stream.read(1)
            try:
                stream.seek(0)
                stream.write(bytes([byte[0] ^ 1]))
                run("prepare", error)
            finally:
                stream.seek(0)
                stream.write(byte)
    done = run("prepare")
    assert done["artifacts"] == first["artifacts"] and done["server_files"] == count
    source = ready / "Autograde-Institution-Python"
    offline = ready / "Portal-Offline.pyz"
    html = ready / "portal-offline.html"
    assert set(ready.iterdir()) == {source, offline, html}
    assert digest(offline) == digest(package) and digest(html) == digest(guide)
    assert all(not p.is_symlink() and p.stat().st_mode & 0o077 == 0 for p in (ready, *ready.rglob("*")))
    sums = source / "SHA256SUMS"
    recorded = {s.split("  ", 1)[1]: s.split("  ", 1)[0] for s in sums.read_text().splitlines()}
    assert (source / "START-HERE.md").is_file() and len(recorded) == count - 1
    assert inventory(source) == dict(recorded, SHA256SUMS=digest(sums))
    prepared = inventory(ready)
    run("prepare", "location")
    # Use the authenticated kit's read-only verify action. No build, setup or server startup.
    data = json.loads(subprocess.check_output([sys.executable, "-ISB", offline, "verify"], timeout=180))
    assert data["ok"] and data["status"] == "verified" and data["temporary_removed"] and not data["service_started"]
    assert data["target"] == target and data["edition"] == edition and data["sums_sha256"] == digest(sums)
    assert inventory(order) == original and inventory(ready) == prepared
    return dict(ok=True, edition=edition, target=target, cpu=platform.machine(), python=platform.python_version(),
                tool_sha256=digest(tool), manifest_sha256=done["manifest_sha256"],
                offline_manifest_sha256=done["offline_manifest_sha256"], prepared_files=len(prepared),
                sums_sha256=digest(sums), artifacts=done["artifacts"], verified_signatures=2, refused=denied,
                kit_verified=True, order_unchanged=True, private_permissions=True, existing_result_preserved=True,
                installed=False, service_started=False, production_approved=False, redistribution_approved=False)


if __name__ == "__main__":
    os.umask(0o077)
    if not __debug__:
        sys.exit(2)
    print(json.dumps(trial(*sys.argv[1:]), sort_keys=True))
