"""Guest-only, read-only observations for the institution's unmodified package CLI."""
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import re
import subprocess
import tempfile

TOOL = "Installed-Pack.pyz"
PIN = "18c6cb2684bdcb311b3834559c2c38cc5f3cea5c7314b524012b3486de14af74"
VERSION = "3405e7cc80d5"
FALLBACKS = {"@img/sharp-wasm32", "@emnapi/runtime"}


def _tree(root):
    # Package payload only. Never inspect student, account, submission or backup paths.
    result = {}
    for base in (root / "source/web/node_modules", root / ".venv/lib/python3.12/site-packages"):
        assert base.resolve(strict=True) == base and base.is_dir()
        for path in base.rglob("*"):
            s = path.lstat()
            result[str(path.relative_to(root))] = (s.st_mode, s.st_dev, s.st_ino, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    return result


def _run(root, tool, cdx=False):
    with tempfile.TemporaryDirectory() as scratch:
        proc = subprocess.run(["/usr/bin/python3.12", "-ISB", tool, "--root", root,
                               *(["--cyclonedx"] if cdx else [])], cwd=scratch,
                              env=dict(HOME=scratch, TMPDIR=scratch, PATH="/usr/bin:/bin", LANG="C.UTF-8"),
                              stdin=subprocess.DEVNULL, capture_output=True, timeout=200)
        assert not os.listdir(scratch)
    if proc.returncode or proc.stderr:
        code = "difference" if proc.returncode == 1 else "unavailable"
        if not cdx and proc.returncode == 1:
            for item in json.loads(proc.stdout)["components"]:
                if item["status"] not in ("present", "tool", "optional_absent"):
                    print("package", item["ecosystem"], item["status"], flush=True)
        raise ValueError("inventory " + code)
    assert 0 < len(proc.stdout) < 256 << 10 and str(root).encode() not in proc.stdout
    return json.loads(proc.stdout), sha256(proc.stdout).hexdigest()


def observe(root, tool, edition, target):
    assert __debug__ and os.getuid() == os.geteuid() == 1000
    assert root.resolve(strict=True) == root and tool.resolve(strict=True) == tool and not tool.is_relative_to(root)
    assert sha256(tool.read_bytes()).hexdigest() == PIN
    assert target == {"aarch64": "ubuntu-arm64", "x86_64": "ubuntu-amd64"}[platform.machine()]
    os_release = platform.freedesktop_os_release()
    assert os_release["ID"] == "ubuntu" and os_release["VERSION_ID"] == "24.04"
    before = _tree(root)
    report, summary_hash = _run(root, tool)
    assert report["code"] == "ok" and report["production_approved"] is False
    assert (report["schema"], report["release"], report["edition"], report["target"]) == (
        "autograde.installed-pack.v1", VERSION, edition, target)
    rows = report["components"]
    python = {"standard": 12, "google": 20}[edition]
    assert len(rows) == python + 100
    assert len([r for r in rows if r["ecosystem"] == "python" and r["status"] == "present"]) == python + 1
    assert [r["name"] for r in rows if r["status"] == "tool"] == ["pip"]
    npm = [r for r in rows if r["ecosystem"] == "npm" and r["status"] == "present"]
    fallback = sorted({r["name"] for r in npm} & FALLBACKS)
    assert len(npm) == 66 + len(fallback)
    gaps = sorted(r["name"] for r in rows if r["status"] == "present" and r["direct_notice"] is False)
    assert len(gaps) == 5 and "client-only" in gaps
    doc, cdx_hash = _run(root, tool, True)
    assert doc["bomFormat"] == "CycloneDX" and doc["specVersion"] == "1.6"
    assert len(doc["components"]) == python + len(npm) + 1
    props = {p["name"].removeprefix("autograde:"): p["value"] for p in doc["metadata"]["properties"]}
    assert (props["release"], props["target"], props["edition"]) == (VERSION, target, edition)
    assert props["production-approved"] == props["license-review-complete"] == "false"
    pip, = (c for c in doc["components"] if c.get("purl", "").startswith("pkg:pypi/pip@"))
    assert re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", pip["version"])
    assert before == _tree(root) and len(before) > 1000 and sha256(tool.read_bytes()).hexdigest() == PIN
    return dict(edition=edition, target=target, release=VERSION, checker_sha256=PIN,
                checked_at=report["checked_at"], summary_sha256=summary_hash, cdx_sha256=cdx_hash,
                input_bom_sha256=props["input-bom-sha256"], installer_sha256=props["kit-sha256"],
                python_dependencies=python, npm_present=len(npm), fallback_present=fallback, pip=pip,
                entries_unchanged=len(before), missing_direct_notice=gaps, production_approved=False)
