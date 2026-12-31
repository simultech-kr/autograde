"""Verify the commands in the school kit with a fresh OS process for each restart."""
from base64 import b64encode, b64decode
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import sys
from zipfile import ZipFile


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def inventory(folder):
    return {p.relative_to(folder).as_posix(): digest(p) for p in folder.rglob("*") if p.is_file()}


def respond(folder, state):
    request = (folder / "request.json").read_bytes()
    assert 0 < len(request) <= 1024 and set(json.loads(request)) == {"requested_at", "nonce", "dispatch_sha256", "schema"}
    print(json.dumps(dict(ask=state, request=b64encode(request).decode())), flush=True)
    data = json.loads(sys.stdin.buffer.readline(8192))
    body, sig = (b64decode(data[name], validate=True) for name in ("response", "signature"))
    assert json.loads(body)["state"] == state and json.loads(body)["request_sha256"] == sha256(request).hexdigest()
    return body, sig


def trial(target, edition):
    root = Path.cwd()
    assert __debug__ and os.geteuid() == os.getuid() != 0 and sys.version_info[:2] == (3, 12)
    assert platform.machine() == dict(zip(("macos-arm64", "ubuntu-arm64", "ubuntu-amd64"),
                                          ("arm64", "aarch64", "x86_64")))[target]
    order = root / "shipment"
    original = inventory(order)
    assert len(original) == 13 and not (root / "checks").exists()
    pins = json.loads((root / "test.json").read_bytes())
    pkg = root / "intake.zip"
    assert digest(pkg) == pins["zip_sha256"]
    with ZipFile(pkg) as z:
        names = ["tool/School-Intake.pyz", "tool/START.html", "tool/SHA256SUMS"]
        assert sorted(z.namelist()) == sorted(names)
        (root / "tool").mkdir(mode=0o700)
        for n in names:
            (root / n).write_bytes(z.read(n))
    page = (root / "tool/START.html").read_text()
    tool = root / "tool/School-Intake.pyz"
    assert digest(tool) == pins["tool_sha256"] and digest(tool) in page
    assert digest(root / "tool/START.html") == pins["guide_sha256"]
    first = "python3.12 -ISB tool/School-Intake.pyz"
    for element in ("resume", "request", "renew", "mac", "ubuntu"):
        text, = re.findall('<code id="' + element + '">([^<]+)</code>', page)
        expected = {"renew": first + " --new", "mac": "shasum -a 256 tool/School-Intake.pyz",
                    "ubuntu": "sha256sum tool/School-Intake.pyz"}.get(element, first)
        assert text == expected
    checksum = "shasum -a 256" if target.startswith("macos") else "sha256sum"
    assert subprocess.check_output([*checksum.split(), "tool/School-Intake.pyz"]).decode().split()[0] == digest(tool)
    credentials = [edition, pins["institution"], pins["order_id"], pins["fingerprint"]]
    runs = 0

    def call(*answers, renew=False, fail=None):
        nonlocal runs
        env = {**os.environ, "PATH": str(Path(sys.executable).parent) + ":/usr/bin:/bin"}
        cmd = ["/bin/bash", "--noprofile", "--norc", "-c", first + (" --new" if renew else "")]
        proc = subprocess.run(cmd, capture_output=True, timeout=240, env=env,
                              input="".join(s + "\n" for s in answers), text=True)
        runs += 1
        assert not any(v in proc.stdout + proc.stderr for v in (*credentials[1:], str(root)))
        assert proc.returncode == int(bool(fail)), (runs, proc.returncode)
        assert (fail in proc.stderr if fail else not proc.stderr), runs
        assert not list((root / "checks").rglob(".ag-receive-*"))
        return proc.stdout

    replies, requests = {}, []
    for idx, state in enumerate(("active", "cancelled", "replaced"), 1):
        folder = root / "checks" / f"request-{idx:06d}"
        ready = folder / "verified"
        fresh = call(*credentials) if idx == 1 else call("yes", *credentials, renew=True)
        assert folder.name in fresh and "request.json" in fresh and not ready.exists()
        assert folder.name in call() and not ready.exists()
        raw = (folder / "request.json").read_bytes()
        assert json.loads(raw)["dispatch_sha256"] == pins["digest"] and raw not in requests
        requests.append(raw)
        assert all(value.encode() not in raw for value in credentials[1:])
        answer, signature = folder / "response.json", folder / "response.json.sig"
        body, sig = replies[state] = respond(folder, state)
        if idx > 1:
            answer.write_bytes(replies["active"][0])
            signature.write_bytes(replies["active"][1])
            call("yes", fail="확인 요청이 다릅니다")
            assert not ready.exists()
        answer.write_bytes(body)
        if state == "active":
            call("yes", fail="한 개만")
            assert not ready.exists()
        signature.write_bytes(sig)
        if state != "active":
            call("yes", fail="취소했습니다" if state == "cancelled" else "교체됐습니다")
            assert not ready.exists()
            continue
        assert "확인만 마쳤습니다" in call("") and not ready.exists()
        assert "verified/classroom/START.html" in call("yes")
        assert json.loads((ready / "status.json").read_bytes()) == json.loads(body)
        classroom = ready / "classroom"
        receipt = json.loads((classroom / "receipt.json").read_bytes())
        count = 503 if edition == "standard" else 504
        assert receipt["edition"] == edition and receipt["target"] == target and receipt["verified_files"] == 11
        assert receipt["dispatch_sha256"] == pins["digest"] and receipt["prepared_server_files"] == count
        assert not receipt["production_approved"] and not receipt["installed"] and not receipt["service_started"]
        assert pins["digest"] in (classroom / "START.html").read_text()
        assert all(not p.is_symlink() and not p.stat().st_mode & 0o077 for p in ready.rglob("*"))
        prepared = inventory(classroom)
        assert len(prepared) == count + 17
        for package in (classroom / "school", classroom / "ready/Autograde-Institution-Python"):
            manifest = package / "SHA256SUMS"
            entries = {line.split("  ", 1)[1]: line.split("  ", 1)[0] for line in manifest.read_text().splitlines()}
            assert inventory(package) == dict(entries, SHA256SUMS=digest(manifest))
        arch = target.split("-")[1]
        grader = "Autograde-Python-Grader-linux-" + arch + ".pyz"
        for name in (grader, "grader-notices.txt", "components.html"):
            assert prepared[name] == original["support/" + name]
        check = [sys.executable, "-ISB"]
        archive = json.loads(subprocess.check_output(
            [*check, classroom / "ready/Portal-Offline.pyz", "verify"], timeout=240))
        assert archive["ok"] and archive["status"] == "verified" and archive["temporary_removed"]
        assert archive["edition"] == edition and archive["target"] == target and not archive["service_started"]
        verified = json.loads(subprocess.check_output(
            [*check, classroom / grader, "--verify-only", "--json"], timeout=120))
        assert verified["ok"] and verified["arch"] == arch and verified["status"] == "verified"
        call("yes", fail="이미 있습니다")
        assert inventory(classroom) == prepared
    assert len(list((root / "checks").glob("*/verified"))) == 1
    assert inventory(order) == original and inventory(classroom) == prepared
    return dict(passed=True, edition=edition, target=target, cpu=platform.machine(), python=platform.python_version(),
                signatures=4, verified_files=11, prepared_files=len(prepared), prepared_server_files=count,
                requests=len(requests), cli_runs=runs, grader_hash=prepared[grader], digest_guide=digest(root / "tool/START.html"),
                digest_tool=digest(tool), digest_zip=digest(pkg), grader_verified=True, offline_verified=True,
                stale_replies_refused=2, cancelled_blocked=True, replaced_blocked=True, waiting_resume=True,
                partial_refused=True, overwrite_refused=True, unchanged=True,
                installed=False, service_started=False, production_approved=False)


if __name__ == "__main__":
    os.umask(0o077)
    print(json.dumps(dict(result=trial(*sys.argv[1:]))), flush=True)
