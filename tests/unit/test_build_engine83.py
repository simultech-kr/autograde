"""Published helper matches the guide, configuration and pyz, with no grader copy."""
from hashlib import sha256
from io import BytesIO
import json
import os
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("POSIX-only Ubuntu tool builder", allow_module_level=True)

from scripts import build_engine83 as build


def test_offline_distribution_reproducible_without_shipping_classroom_data(tmp_path):
    out = tmp_path.resolve()
    info = build.publish(out, check=False)
    folder = out / build.NAME
    assert build.publish(out, check=True) == info
    assert info["production_approved"] is False and info["bytes"] < 100_000
    names = {"README.md", "START.html", "daemon.json", "SHA256SUMS", build.TOOL, build.SERVICE}
    assert set(info["files"]) == names
    assert sha256((folder / "daemon.json").read_bytes()).hexdigest() == build.engine83.CONFIG_SHA
    assert (folder / "README.md").read_bytes() == build.GUIDE.read_bytes()
    lines = (folder / "SHA256SUMS").read_text().splitlines()
    assert lines == [info["files"][n] + "  " + n for n in sorted(names-{"SHA256SUMS"})]
    with ZipFile(BytesIO((folder / build.TOOL).read_bytes())) as bundle:
        assert len(bundle.infolist()) == 7 and all(n.endswith(".py") for n in bundle.namelist())
    child = subprocess.run([sys.executable, "-ISB", folder / build.TOOL, "--help"], capture_output=True,
                           text=True, cwd=out, check=True)
    assert not child.stderr and "status,prepare,probe,run" in child.stdout
    with pytest.raises(FileExistsError):
        build.publish(out, check=False)
    assert build.publish(out, check=True) == info


@pytest.mark.parametrize("problem", ["extra", "tamper", "missing", "symlink", "hardlink", "output"])
def test_no_implicit_repair(tmp_path, problem):
    parent = tmp_path.resolve()
    dest = parent / build.NAME
    build.publish(parent, check=False)
    guide = dest / "START.html"
    original = guide.read_bytes()
    keep = parent / "keep"
    keep.write_bytes(original)
    if problem == "extra":
        (dest / "course.txt").write_text("private")
    elif problem == "tamper":
        guide.write_bytes(original + b"x")
    elif problem == "output":
        real = parent / "other"
        dest.rename(real)
        dest.symlink_to(real, target_is_directory=True)
    else:
        guide.unlink()
        if problem == "symlink":
            guide.symlink_to(keep)
        elif problem == "hardlink":
            os.link(keep, guide)
    with pytest.raises((ValueError, OSError)):
        build.publish(parent, check=True)
    assert keep.read_bytes() == original
    assert guide.exists() == (problem != "missing")
    if problem == "tamper":
        assert guide.read_bytes() == original + b"x"


def test_service_keeps_private_transient_image_store_separate():
    kit = build.package()
    config = json.loads(kit["daemon.json"])
    unit = kit[build.SERVICE].decode()
    assert config["hosts"] == [build.engine83.HOST]
    assert config["group"] == "autograde-engine"
    assert config["labels"] == ["io.autograde.engine=classroom-62"]
    assert config["data-root"] == "/run/autograde-grader/data/docker"
    assert config["features"] == {"containerd-snapshotter": True}
    assert "containerd" not in config
    assert config["bridge"] == "none" and config["log-driver"] == "none"
    assert not any(config[key] for key in ("iptables", "ip6tables", "ip-forward", "ip-masq", "userland-proxy"))
    for path in ("/run/docker.sock", "/run/docker.pid", "/run/autograde-grader"):
        assert f"AssertPathExists=!{path}\n" in unit
    assert "RuntimeDirectoryPreserve=no\n" in unit
    assert "TemporaryFileSystem=/run/autograde-grader/data:rw,nosuid,nodev,size=1536M,mode=0700\n" in unit
    assert "ExecStart=/usr/bin/dockerd --config-file=/etc/autograde-grader/daemon.json\n" in unit
    assert "PrivateTmp=" not in unit and "ExecStop=" not in unit and "[Install]" not in unit
    assert "containerd/daemon" in unit and "/var/lib/" not in unit


def test_manual_shell_syntax_and_html_match():
    import html
    items = build.package()
    page, raw = (items[name].decode() for name in ("START.html", "README.md"))
    blocks = re.findall("```sh\n(.*?)\n```", raw, re.S)
    assert len(blocks) >= 10
    assert blocks == [html.unescape(b) for b in re.findall('<pre tabindex="0">(.*?)</pre>', page, re.S)]
    for block in blocks:
        subprocess.run(["/bin/sh", "-n"], input=block, text=True, check=True)
        if "<<'PY'" in block:
            compile(block.split("<<'PY'\n")[1].split("\nPY\n")[0], "operator-guide", "exec")
    assert all(page.count(f'id="{step}"') == 1 and f'href="#{step}"' in page for step in build.STEPS)
    assert "@@" not in page and "`" not in page and "default-src 'none'" in page
    assert page.count("<script>") == 1 and 'src="' not in page
    assert any('run -- python3.12 -ESB "$deploy" start' in b for b in blocks)
    assert not any("run --" in b and " stop --profile" in b for b in blocks)
    assert "docker system prune" not in raw


@pytest.mark.parametrize("file", ["daemon.json", build.SERVICE])
def test_changed_system_configuration_is_not_published(file, monkeypatch, tmp_path):
    orig = build._read
    monkeypatch.setattr(build, "_read", lambda path, limit: orig(path, limit) + (b"\n" if path.name == file else b""))
    with pytest.raises(ValueError):
        build.publish(tmp_path.resolve(), check=False)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("failed", ("validate", "mkdir", "python3.12", "cmp", "systemd-analyze", "groupadd", "none"))
def test_operator_example_does_not_grant_access_after_an_error(failed, tmp_path):
    # Run only the shell control flow. No real administrative commands or host files.
    block, = (part for part in re.findall("```sh\\n(.*?)\\n```", build.GUIDE.read_text(), re.S)
              if "groupadd" in part)
    block = block.replace("/usr/bin/dockerd --validate", "simulate validate").replace("sudo ", "simulate ")
    assert "sudo" not in block and block.count("simulate ") == 8
    stub = """simulate() {
    printf '%s\\n' "${1##*/}"
    test "${1##*/}" != "$failed"
}
"""
    result = subprocess.run(["/bin/sh"], input=stub + block, cwd=tmp_path,
                            env={"PATH": str(tmp_path), "failed": failed}, text=True, capture_output=True)
    assert (result.returncode == 0) == (failed == "none")
    assert ("usermod" in result.stdout.splitlines()) == (failed == "none")
    assert not result.stderr and not list(tmp_path.iterdir())
