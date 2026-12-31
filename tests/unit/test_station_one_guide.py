"""Use synthetic files and a stub interpreter to exercise the offline guide and its shell guards."""
from base64 import b64encode
from hashlib import sha256
from itertools import product
from pathlib import Path
import re
import subprocess
import sys

import pytest

if sys.platform not in ("linux", "darwin"):
    pytest.skip("Station guide uses Bash", allow_module_level=True)

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import station_one_guide as g
finally:
    sys.path.pop(0)


@pytest.fixture
def rows():
    return [dict(edition=e, cpu=c, file=f"Autograde-Practice-R10.49.54-{e}-ubuntu-{c}.pyz",
                 sha256=sha256((e + c).encode()).hexdigest(), size=192000000)
            for e, c in product(("standard", "google"), ("amd64", "arm64"))]


@pytest.mark.parametrize("field,data", [
    ("file", "</script>"), ("file", "Autograde-Practice-R10.49.53-standard-ubuntu-amd64.pyz"),
    ("edition", "$HOME"), ("cpu", []), ("extra", 1), ("size", True), ("size", 0), ("size", 2**32),
    ("sha256", None), ("sha256", "A" * 64), ("sha256", "a" * 64 + "\n"),
])
def test_invalid_record(rows, field, data):
    rows[0][field] = data
    with pytest.raises(ValueError):
        g.render(rows)


def test_reject_incomplete_or_duplicate_entries(rows):
    for catalog in (rows[:3], rows + [rows[0]], rows[1:] + [rows[1]]):
        with pytest.raises(ValueError):
            g.render(catalog)
    rows[0]["sha256"] = rows[1]["sha256"]
    with pytest.raises(ValueError):
        g.render(rows)


def test_deterministic_offline_document(rows):
    raw = g.render(rows)
    assert raw == g.render(rows[::-1])
    html = raw.decode("utf-8")
    for tag in ("style", "script"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
        pin = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in html
    assert "default-src 'none'" in html and "base-uri 'none'" in html
    for row in rows:
        assert row["file"] in html and row["sha256"] in html
    for unexpected in ("R10.49.46", "https:", "http:", "eval(", "localStorage", "innerHTML", "onclick="):
        assert unexpected not in html
    assert "8 GiB" in html and "needs_grader" in html
    assert "RESULT.html" in html and "rehearsal.json" in html


@pytest.mark.parametrize("cpu,edition,run", product(("amd64", "arm64"), ("standard", "google"), ("01", "02", "03")))
def test_shell_blocks(rows, cpu, edition, run):
    row = g._catalog(rows)[edition, cpu]
    commands = g._options(row)
    path = f"practice54-{edition}-{cpu}-{run}"
    selected = commands["runs"][run]
    assert selected["path"] == "~/" + path
    for key, action in (("verify", "--verify-only"), ("preflight", "--preflight"), ("rehearse", "--rehearse"),
                        ("install", "--rehearse")):
        body = (commands if key in commands else selected)[key]
        subprocess.run(["/bin/bash", "-n"], input=body.encode(), env={}, check=True, timeout=5)
        assert f'KIT="$HOME/media54/{row["file"]}"' in body
        assert body.index(row["sha256"]) < body.index("sha256sum -c -") < body.index("python3.12")
        assert f'python3.12 -ISB "$KIT" {action}' in body
        assert ('"$HOME/' + path + '"' in body) == (action == "--rehearse")
        assert ("--install-grader" in body) == (key == "install")
        assert all(t not in body for t in ("curl", "wget", "sudo", "pip ", "docker ", "source ", "rm ", "bash -c"))


@pytest.mark.parametrize("stage", ("verify", "preflight", "rehearse", "install"))
@pytest.mark.parametrize("fault", ("healthy", "bad-image", "wrong-cpu", "missing", "darwin"))
def test_checksum_and_cpu_before_invocation(tmp_path, rows, stage, fault):
    scripts = tmp_path / "commands"
    scripts.mkdir()
    tools = {
        "uname": "echo " + ("Darwin" if fault == "darwin" else "Linux"),
        "dpkg": "echo " + ("amd64" if fault == "wrong-cpu" else "arm64"),
        "python3.12": """printf '%s\\n' "$@" >"$HOME/called" """,
    }
    for name, body in tools.items():
        stub = scripts / name
        stub.write_text("#!/bin/sh\n" + body + "\n")
        stub.chmod(0o700)
    home = tmp_path / "합성 시험"
    media = home / "media54"
    media.mkdir(parents=True)
    commands = g._options(g._catalog(rows)["google", "arm64"])
    kit = media / commands["file"]
    if fault != "missing":
        kit.write_bytes(b"googlearm64" if fault != "bad-image" else b"not the same")
    body = (commands if stage in commands else commands["runs"]["02"])[stage]
    job = subprocess.run(["/bin/bash", "--noprofile", "--norc"], input=body.encode(), cwd=tmp_path,
                         env={"HOME": str(home), "PATH": f"{scripts}:/usr/bin:/bin:/sbin"}, capture_output=True,
                         timeout=5)
    called = home / "called"
    assert (job.returncode == 0) == called.exists()
    assert called.exists() == (fault == "healthy" or (fault == "darwin" and stage == "verify"))
    if called.exists():
        args = ["-ISB", str(kit)]
        if stage in ("verify", "preflight"):
            args.append("--verify-only" if stage == "verify" else "--preflight")
        else:
            args.extend(["--rehearse", str(home / "practice54-google-arm64-02")])
            if stage == "install":
                args.append("--install-grader")
        assert called.read_text().splitlines() == args
