"""Offline operator package checks. Run only the real planner against synthetic paths."""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

from scripts import pack_fast_setup as kit

ZIP_SHA256 = "96d9f1452e0caeb653e962e4b0eec23762c69e2dc8e7ae7f29b79be753202a49"


def test_operator_uses_prepared_version_and_identical_commands():
    markdown, page = kit.operator()
    for text in (markdown, page):
        assert kit.BOUNDARY.encode() in text
        assert b"R10.49.46" in text and b"R10.49.45" not in text and b"R10.49.44" not in text
        assert b"assignment_history_compared=true" in text
    assert page.count(b'<pre class="bash" tabindex="0">') == 9
    if shutil.which("bash"):
        for block in re.findall(rb"\x60{3}bash\n(.*?)\n\x60{3}", markdown, re.S):
            subprocess.run(["bash", "-n"], input=block, check=True, timeout=5)


def test_changed_inputs_refused_before_new_file(tmp_path):
    temporary = tmp_path.resolve()
    source = temporary / "server-input"
    source.mkdir()
    guide = source / "README.md"
    guide.write_bytes(b"unreviewed")
    output = temporary / (kit.NAME + ".zip")
    with pytest.raises(ValueError, match="Unreviewed"):
        kit.pack(source, output)
    assert not output.exists()


@pytest.fixture(scope="module")
def handoff(tmp_path_factory):
    default = kit.ROOT.parent / "output"
    root = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", default))
    source = root / "Autograde-Python-Institution-R10.49.46"
    if not source.exists() and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Supply the reviewed .46 server pair to run setup tests.")
    work = tmp_path_factory.mktemp("setup46").resolve()
    output = work / (kit.NAME + ".zip")
    assert kit.pack(source, output) == ZIP_SHA256 == sha256(output.read_bytes()).hexdigest()
    second = work / "second" / output.name
    second.parent.mkdir()
    assert kit.pack(source, second) == ZIP_SHA256
    with pytest.raises(ValueError):
        kit.pack(source, output)
    return output


def test_exact_setup_inventory_scripts_and_new_release(handoff):
    with ZipFile(handoff) as archive:
        assert all(m.external_attr >> 16 == 0o100600 and m.filename.startswith(kit.NAME + "/")
                   for m in archive.infolist())
        files = {name.split("/", 1)[1]: archive.read(name) for name in archive.namelist()}
        assert len(files) == len(archive.infolist())
    manifest = files.pop("SHA256SUMS")
    assert set(files) == set(kit.SERVER) | {
        "START.html", "Python-Class.html", "BACKUP.html", "BACKUP.md", "CHECK.html",
        "prepare.sh", "recovery/RECOVER.md", *("recovery/" + name for name in kit.RECOVERY)}
    assert manifest == "".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())).encode()
    for name in ("START.html", "CHECK.html", "README.md", "recovery/RECOVER.md", "BACKUP.md", "BACKUP.html"):
        assert b"R10.49.46" in files[name] and b"R10.49.45" not in files[name] and b"R10.49.44" not in files[name]
    assert b"R10.49.44" in files["Python-Class.html"]  # Historical screenshots are explicitly labelled.
    assert kit.release.BASE.encode() in files["recovery/RECOVER.md"]
    for name in ("START.html", "Python-Class.html", "CHECK.html"):
        code, = re.findall(b"<script>(.*?)</script>", files[name], re.S)
        assert b"script-src 'sha256-" + b64encode(sha256(code).digest()) + b"'" in files[name]
    for name in ("BACKUP.html", "CHECK.html", "Python-Class.html"):
        assert f'href="{name}"'.encode() in files["START.html"]


@pytest.mark.skipif(os.name != "posix" or not shutil.which("bash"), reason="Bash is required for prepare.sh")
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_preparation_and_planning_never_install_or_replace(handoff, edition):
    with TemporaryDirectory(dir=handoff.parent) as scratch:
        base = Path(scratch)
        with ZipFile(handoff) as archive:
            archive.extractall(base / "실습 준비")
        work = base / "실습 준비" / kit.NAME

        def prepare(flag):
            return subprocess.run(["bash", "prepare.sh", flag], cwd=work, capture_output=True, timeout=40)

        assert prepare("unknown").returncode == 2
        assert prepare(edition).returncode == 0
        extracted = work / "installation" / "Autograde-Institution-Python"
        meta = json.loads((extracted / "RELEASE.json").read_bytes())
        assert meta["source_commit"] == kit.release.BASE
        assert meta.get("google_client_available", False) is (edition == "google")
        assert (extracted / "START-HERE.md").is_file()
        source = extracted / "source"
        profile = json.loads((source / "config/deployment/institution-ubuntu.example.json").read_bytes())
        profile["runner_image"] = "registry.example.edu/autograde/fixed-stdio@sha256:" + "a" * 64
        profile["install_dir"] = str(base / "unused")
        if edition == "google":
            profile["google_client_enabled"] = True
        profile_path = base / "classroom.local"
        profile_path.write_text(json.dumps(profile))
        code = ("import runpy,sys; sys.path.insert(0,'scripts/deploy');"
                "runpy.run_path('scripts/deploy/deploy.py',run_name='__main__')")
        proc = subprocess.run([sys.executable, "-IB", "-c", code, "plan", "--profile", profile_path],
                              cwd=source, capture_output=True, timeout=30)
        assert proc.returncode == 0, (proc.stdout, proc.stderr)
        result = json.loads(proc.stdout)["result"]
        assert result["will_change"] is False and result["target_platform"] == "ubuntu"
        assert result["http_server"] == "uvicorn-asgi"
        assert ("google_setup" in result) is (edition == "google")
        if edition == "google":
            assert result["google_setup"]["plugins_enabled"] == []
        assert not Path(profile["install_dir"]).exists()

        sentinel = extracted / "keep"
        sentinel.write_bytes(b"preserve")
        assert prepare(edition).returncode != 0 and sentinel.read_bytes() == b"preserve"
        (work / "installation").rename(base / "saved")
        name = f"server/{edition}.tar.gz"
        path = work / name
        original = base / "archive"
        path.rename(original)
        path.symlink_to(original)
        assert prepare(edition).returncode != 0 and not (work / "installation").exists()
        path.unlink()
        other = "standard" if edition == "google" else "google"
        path.write_bytes((work / f"server/{other}.tar.gz").read_bytes())
        sums = work / "SHA256SUMS"
        sums.write_text(sums.read_text().replace(kit.SERVER[name], sha256(path.read_bytes()).hexdigest()))
        assert prepare(edition).returncode != 0 and not (work / "installation").exists()
