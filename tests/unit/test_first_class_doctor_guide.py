"""Offline guide and the exact Bash commands offered to an institution."""
from base64 import b64encode
from hashlib import sha256
import json
import re
import shutil
import subprocess

import pytest

from scripts.portal_installer.first_class_doctor_guide import render


TOOL = "Autograde-Build-Check.pyz"
CONTENT = b"stand-in for the approved tool\n"
PIN = sha256(CONTENT).hexdigest()
TARGETS = ("standard-amd64", "standard-arm64", "google-amd64", "google-arm64")


def commands():
    return json.loads(re.search(r"^const commands = (.+);$", render(PIN).decode(), re.M)[1])


def test_fixed_release_and_offline_policy():
    page = render(PIN).decode()
    assert page.encode() == render(PIN)
    assert "7b9bba1fb0d4" in page and "AMD64 출하 보류" in page and "운영용으로 사용할 수 없습니다" in page
    assert f'<code id="pin">{PIN}</code>' in page
    assert 'id="confirm" type="checkbox"' in page and 'id="copy" disabled' in page
    policy = re.search(r'Content-Security-Policy" content="([^"]+)"', page)[1]
    assert "default-src 'none'" in policy and "connect-src 'none'" in policy
    for tag in ("script", "style"):
        [body] = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        digest = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in policy
    assert not re.search(r'unsafe-inline|\b(?:src|href)=|type="file"|@@', page)
    assert set(commands()) == set(TARGETS)


@pytest.mark.parametrize("bad", [None, PIN.upper(), PIN + "\n", PIN[:-1], "g" * 64, "</script>"])
def test_pin_must_be_a_complete_lowercase_digest(bad):
    with pytest.raises(ValueError):
        render(bad)


@pytest.mark.skipif(not shutil.which("bash") or not shutil.which("sha256sum"), reason="Bash and SHA-256 required")
@pytest.mark.parametrize("target", TARGETS)
def test_verify_before_launch_and_preserve_literal_absolute_path(tmp_path, target):
    folder = tmp_path / "준비 $HOME * '"
    folder.mkdir()
    tool = tmp_path / TOOL
    tool.write_bytes(CONTENT)
    # Print the arguments without running Python or starting any actual build.
    script = r"""python3.12() { printf '%s\n' "$@"; }
""" + commands()[target]

    def run(path):
        return subprocess.run(["bash", "--noprofile", "--norc", "-c", script], cwd=tmp_path,
                              input=str(path) + "\n", capture_output=True, text=True, timeout=5)

    result = run(folder)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == ["-ISB", "./" + TOOL, "--kit", str(folder), "--expect", target, "--json"]
    relative = run(folder.name)
    assert relative.returncode and not relative.stdout
    tool.write_bytes(b"changed")
    changed = run(folder)
    assert changed.returncode and not changed.stdout
