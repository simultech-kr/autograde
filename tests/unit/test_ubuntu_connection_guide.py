"""Check the Ubuntu instructions without starting services or assembling a kit."""
from hashlib import sha256
from html import unescape
import json
import os
from pathlib import Path
import re
import subprocess
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu operator commands use Bash and POSIX paths", allow_module_level=True)

from scripts import build_connection_update as kit
from scripts.portal_update import ubuntu_connection_guide as guide


def commands(page):
    return [unescape(s) for s in re.findall(r"<pre><code>(.*?)</code></pre>", page, re.S)]


def test_offline_guide_matches_approved_actions_and_pins():
    base = kit.connection_guide.render(kit.PIN, kit.connection_release)
    page = guide.render()
    assert guide.DEFAULT.read_bytes() == page.encode()
    assert "default-src 'none'" in page and not re.search(r"<(script|link|img|iframe|form)\b", page)
    assert not any(s in page for s in ("Mac", "shasum", "sudo", "systemctl"))
    for phrase in ("Ubuntu 24.04", "학교 운영 배포는 승인되지 않았습니다", "ARM64", "Node.js 26.15.1",
                   "AMD64", "Node.js 24.18.0", "x86-64 에뮬레이션 시험 환경"):
        assert phrase in page
    links = re.findall(r'href="([^"]+)"', page)
    assert len(links) == 17 and links == re.findall(r'href="([^"]+)"', base)
    for link in links:
        assert link.startswith("#") and page.count(f'id="{link[1:]}"') == 1
    assert re.findall(r"<input [^>]+>", page) == re.findall(r"<input [^>]+>", base)
    assert page.count("systemd 관리 서버") == page.count("수동 실행 서버만") == 3
    assert page.count("자동 재시작을 보류") == 2
    assert page.count(kit.PIN) == 2
    for edition in ("standard", "google"):
        assert kit.connection_release.INSTALLERS[edition, 2] in page
        assert kit.connection_release.INSTALLERS[edition, 1] not in page
    blocks = commands(page)
    assert len(blocks) == 12 and blocks[3:] == commands(base)[3:]
    assert blocks[2].endswith(commands(base)[2]) and "classroom_server stop" not in blocks[2]
    for block in blocks:
        subprocess.run(["/bin/bash", "-n"], text=True, input=block, check=True, env={})


@pytest.mark.parametrize("index,edition", [(0, "standard"), (1, "google")])
def test_preview_uses_offline_cache_and_runs_only_plan(tmp_path, index, edition):
    home = tmp_path.resolve() / "test lab"
    root, cache, media = home / "autograde-server", home / "autograde-cache", home / "Autograde"
    root.mkdir(parents=True)
    for name in ("installation.json", "deployment.json"):
        (root / name).write_text("{}")
    (cache / "wheels").mkdir(parents=True)
    (cache / "npm/_cacache").mkdir(parents=True)
    blocks = commands(guide.render())
    # Only run the path-to-URI conversion. A child process observes the
    # exported cache variables and arguments in place of the updater.
    shim = r"""set -eu
sha256sum() { printf '%s\n' "$@"; }
dpkg() { :; }
node() { :; }
npm() { :; }
git() { :; }
docker() { :; }
df() { :; }
python3.12() {
  if [[ "$2" == "-c" ]]; then
    [[ "$3" == "import ensurepip,"* ]] && return 0
    "$PYTHON" "$@"
  else
    "$PYTHON" -ISB -c 'import json, os, sys
print(json.dumps([sys.argv[1:], {k:v for k,v in os.environ.items()
    if k.startswith(("PIP_", "npm_config_", "NEXT_"))}]))' "$@"
  fi
}
"""
    preview = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", shim + blocks[index] + "\n" + blocks[2]],
                             cwd=home, env={"HOME": str(home), "PATH": str(home), "PYTHON": sys.executable},
                             check=True, text=True, capture_output=True)
    tool = str(media / "Autograde-Portal-Update-6927bcf50145" / kit.NAME)
    package = str(media / "Autograde-Portal-Review-6927bcf50145/candidate/portal" / f"Autograde-Portal-{edition}.zip")
    paths = preview.stdout.splitlines()
    assert paths[:-1] == [tool, package, "설치 기록과 캐시 경로 확인 완료"]
    args, env = json.loads(paths[-1])
    assert args == ["-ISB", tool, "--root", str(root), "--installer", package, "upgrade-plan"]
    assert env == {"PIP_CONFIG_FILE": "/dev/null", "PIP_NO_INDEX": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1",
                   "PIP_FIND_LINKS": (cache / "wheels").as_uri(), "PIP_NO_CACHE_DIR": "1",
                   "npm_config_cache": str(cache / "npm"), "npm_config_offline": "true",
                   "npm_config_userconfig": "/dev/null", "NEXT_TELEMETRY_DISABLED": "1"}


def test_changed_base_guide_rejected_before_writing(tmp_path, monkeypatch):
    dest = tmp_path.resolve() / "draft.html"
    monkeypatch.setattr(kit.connection_guide, "render", lambda *_: "changed")
    with pytest.raises(ValueError, match="지문"):
        guide.build(dest)
    assert not dest.exists()


def test_cli_only_creates_new_guide_and_checks_without_writing(tmp_path):
    dest = tmp_path.resolve() / "draft guide.html"
    cmd = [sys.executable, "-ISB", Path(guide.__file__).resolve()]

    def run(*options):
        return subprocess.run([*cmd, *options], cwd=tmp_path, capture_output=True, text=True)

    assert run("--check").returncode == 0
    assert run("--output", dest, "--check").returncode != 0 and not dest.exists()
    result = run("--output", dest)
    before = dest.stat()
    assert result.returncode == 0 and result.stdout.startswith(sha256(dest.read_bytes()).hexdigest())
    assert run("--output", dest, "--check").returncode == 0
    assert run("--output", dest).returncode != 0 and dest.stat().st_mtime_ns == before.st_mtime_ns
    dest.write_bytes(b"changed")
    assert run("--output", dest, "--check").returncode != 0
    assert run("--output", dest).returncode != 0 and dest.read_bytes() == b"changed"
    assert list(dest.parent.iterdir()) == [dest]
