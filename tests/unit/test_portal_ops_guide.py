"""Checks for the offline .50 ↔ .51 operations trial guide. No real installations."""
from base64 import b64encode
from hashlib import sha256
from html import unescape
import re
import shutil
import subprocess
import sys

import pytest

from scripts.portal_update import guide, ops_guide as ops


def blocks(text):
    return {key: unescape(command) for key, command in re.findall(r'<pre><code id="([^"]+)">(.+?)</code>', text, re.S)}


def test_operator_and_faculty_instructions_cover_the_same_trial():
    manual, start, handoff = (ops.render(name) for name in ("README.md", "START.html", "handoff.html"))
    assert ops.ARCHIVE == "Autograde-Portal-Update-R10.49.51.zip"
    for text in (manual, start, handoff):
        assert "R10.49.50 → R10.49.51" in text and "모의" in text
        assert set(re.findall(r"R10\.49\.(\d+)", text)) == {"50", "51"}
        assert ops.READINESS in text
    for text in (manual, start):
        assert ops.ARCHIVE in text and ops.LIMITS in text and ops.INCOMPLETE in text
        assert "발행자 서명이 없" in text and "프로그램만 되돌립니다" in text
        assert "previous-restored" in text and "rollback-available" in text and "rolled-back" in text
    assert set(re.findall(r"__[A-Z_]+__", handoff)) == {
        "__EDITION__", "__ASSIGNMENTS__", "__SUBMISSION_RECEIPTS__", "__MATERIAL_OBJECTS__",
    }
    assert "maintain.py" not in handoff and "backup_sha256" not in handoff
    with pytest.raises(ValueError):
        ops.render("../START.html")


def test_standalone_navigation_and_resource_policy():
    start = ops.render("START.html")
    ids = re.findall(r'\bid="([^"]+)"', start)
    assert len(ids) == len(set(ids))
    assert re.findall(r'href="#([^"]+)"', start.split("<nav ")[1].split("</nav>")[0]) == [
        "prepare", "preserve", "resume", "rollback",
    ]
    for link in re.findall(r'href="([^"]+)"', start):
        assert link.startswith("#") and link[1:] in ids
    assert ' src="' not in start and "default-src 'none'" in start
    for kind in ("style", "script"):
        body, = re.findall(rf"<{kind}>(.+?)</{kind}>", start, re.S)
        digest = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{kind}-src 'sha256-{digest}'" in start


def test_forward_commands_and_optional_rollback_are_separate():
    start = ops.render("START.html")
    commands = blocks(start)
    assert tuple(commands) == (
        "verify", "plan", "stop", "backup", "apply", "recover", "google", "start", "finish",
        "return-plan", "return-backup", "return-apply", "return-check", "return-save",
    )
    original = guide.render("START.html").replace("R10.49.46", "R10.49.50").replace("R10.49.47", "R10.49.51")
    assert blocks(start.split('<section class="card" id="rollback"')[0]) == blocks(original)
    assert all("rollback" not in code for k, code in commands.items() if not k.startswith("return-"))


@pytest.mark.skipif(sys.platform == "win32" or not shutil.which("bash"), reason="POSIX institution installer")
def test_rollback_argv_without_running_python_or_touching_real_data(tmp_path):
    # Only execute the exact reviewed HTML's shell snippets, never a changed guide.
    start = ops.render("START.html")
    assert sha256(start.encode()).hexdigest() == "9142f7aedf72aa23e4490582ce72faab93f1d2b85b9f1d74b2270557a942e68a"
    commands = blocks(start)
    root = str(tmp_path / "설치 위치")
    vault, saved = str(tmp_path / "복귀 직전"), str(tmp_path / "복귀 후")
    snapshot, digest = "20260122T192715Z-123456abc123", "b" * 64
    archive = vault + "/autograde-backup-" + snapshot + ".tar.gz"
    stub = tmp_path / "설치 위치/.venv/bin/python"
    stub.parent.mkdir(parents=True)
    stub.write_text('#!/bin/sh\nprintf "%s\\0" "$@"\nprintf "\\0"\n')
    stub.chmod(0o700)
    shell = shutil.which("bash")
    simulated = 'python3.12() { printf "%s\\0" "$@"; printf "\\0"; }\n'

    def run(src, *responses):
        return subprocess.run([shell, "--noprofile", "--norc", "-c", simulated + src], env={"PATH": "/usr/bin:/bin"},
                              input="\n".join(responses) + "\n", text=True, capture_output=True, cwd=tmp_path)

    for snippet in commands.values():
        subprocess.run([shell, "-n"], input=snippet, text=True, check=True, env={"PATH": "/usr/bin:/bin"})
    reverse = "\n".join(cmd for key, cmd in commands.items() if key.startswith("return-"))
    result = run(reverse, root, vault, snapshot, digest, saved)
    assert result.returncode == 0, result.stderr
    assert [part.split("\0") for part in result.stdout.split("\0\0")[:-1]] == [
        ["-ISB", "maintain.py", "--root", root, "rollback-plan"],
        ["-ISB", "classroom.py", "backup", "--root", root, "--vault", vault],
        ["-ISB", "maintain.py", "--root", root, "rollback", "--backup", archive, "--backup-sha256", digest],
        ["-ISB", "maintain.py", "--root", root, "upgrade-plan"],
        ["-IB", "-m", "autograde.operations_cli", "rehearse-restore", archive,
         "--sha256", digest, "--compare-data-root", root + "/data"],
        ["-ISB", "classroom.py", "prepare", "--root", root, "--vault", saved],
    ]
    for ident, pin in (("", digest), ("../" + snapshot, digest), (snapshot, ""), (snapshot, digest[:-1])):
        failed = run("root=/example\nrevault=/backup\n" + commands["return-apply"], ident, pin)
        assert failed.returncode != 0 and not failed.stdout
