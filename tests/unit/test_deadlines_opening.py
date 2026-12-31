"""A school receipt must retain the desktop, installed inventory and current edition checks."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("The institution receiver requires POSIX", allow_module_level=True)

from scripts import build_deadlines_opening as kit, build_deadlines_order as supplier
from scripts import build_opening_desk as previous_school
from test_deadlines_delivery import media  # noqa: F401

ARCH = "mac" if sys.platform == "darwin" else "ubuntu"


@pytest.fixture(scope="module")
def desk(media):
    with TemporaryDirectory(prefix="ag-opening-") as tmp:
        folder = Path(tmp).resolve() / kit.FOLDER
        record = kit.build(media, folder)
        assert record == kit.build(media, folder, check=True)
        assert record["orders_created"] == 0 and record["release"] == kit.RELEASE
        assert not any(record[k] for k in ("includes_server", "installed", "production_approved",
                                           "delivery_signature_checked"))
        archive = folder.with_suffix(".zip")
        assert record["zip_bytes"] == archive.stat().st_size <= 512 << 10
        assert record["zip_sha256"] == kit.ARCHIVE == sha256(archive.read_bytes()).hexdigest()
        with ZipFile(archive) as package:
            assert len(package.infolist()) == record["tool_files"] == 12
            for name, digest in record["entries"].items():
                body = package.read(kit.FOLDER + "/" + name)
                assert body == (folder / name).read_bytes() and sha256(body).hexdigest() == digest
        with pytest.raises(ValueError):
            kit.build(media, folder)
        yield folder, record
        assert kit.build(media, folder, check=True) == record
    assert not os.path.lexists(tmp)


def test_profiles_stay_independent_and_preserve_approved_source_bytes(media, desk):
    folder, record = desk
    assert kit.FOLDER != previous_school.FOLDER
    assert kit.RELEASE == supplier.intake.RELEASE and kit.previous.PREVIOUS == previous_school.RELEASE
    assert record["previous"] == kit.previous.ARCHIVE
    assert record["entries"]["site/Inspect.pyz"] == kit.INSPECTOR
    assert record["entries"]["intake/Offline-Intake.pyz"] == kit.RECEIVER
    assert record["sums_sha256"] == record["entries"]["SHA256SUMS"]
    assert (folder / "SHA256SUMS").read_text() == "".join(
        f"{digest}  {name}\n" for name, digest in sorted(record["entries"].items()) if name != "SHA256SUMS")
    for name in ("Start.py", "help/START-HERE.md", "help/Install-Check.pyz", "intake/delivery.json", "intake/Update-Intake.pyz"):
        assert (folder / name).read_bytes() == (media / kit.previous.FOLDER / name).read_bytes()
    assert (folder / "intake/Offline-Intake.pyz").read_bytes() == (media / supplier.FOLDER / supplier.TOOL).read_bytes()
    page = (folder / "START.html").read_text()
    assert "표준판은 503개, Google 연동판은 504개" in page and 'edition === "standard" ? 505 : 506' in page
    assert "DB가 28에서 29" in page and "구판에서 열 수 없습니다." in page and "첫 학생만 45분" in page
    assert "e0d6c0c18db4" not in page and "복귀" not in page
    assert "order" in page and "support" in page and "상태를 먼저 확인" in page
    assert "recover-upgrade" in (folder / "prepare.html").read_text()


@pytest.mark.parametrize("name", ["START.html", "prepare.html", "site/START.html"])
def test_three_pages_pin_both_script_and_css(desk, name):
    page = (desk[0] / name).read_text()
    assert kit.RELEASE in page and not re.search(r"@[A-Z_]+@", page)
    policy, = re.findall(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page)
    assert "default-src 'none'" in policy
    for key in ("style", "script"):
        text, = re.findall(fr"<{key}>(.*?)</{key}>", page, re.S)
        digest = b64encode(sha256(text.encode()).digest()).decode()
        assert f"{key}-src 'sha256-{digest}'" in policy


def test_current_site_program_and_all_six_platform_inventories_match(desk, media):
    folder, _ = desk
    field = (folder / "site/START.html").read_text()
    assert kit.INSPECTOR in field and kit.previous.PREVIOUS not in field and "e0d6c0c18db4" not in field
    assert all(label in field for label, _ in kit.previous.site.TASKS)
    index = kit.components.inventory(media)
    with ZipFile(folder / "site/Inspect.pyz") as app:
        with ZipFile(BytesIO(kit.previous.site._command())) as approved:
            assert app.read("current_site.py") == approved.read("__main__.py")
        assert all(kit.previous.PREVIOUS.encode() not in app.read(name) for name in app.namelist())
        spec = app.read("selections.py")
        assert len(index["profiles"]) == 6
        for key, row in index["profiles"].items():
            assert key.encode() in spec and row["bom_sha256"].encode() in spec and row["installer_sha256"].encode() in spec
            assert kit.previous.site.MANIFESTS[row["edition"]][:16] in field


@pytest.mark.parametrize("constant", ["REVIEWED", "RECEIVER", "INSPECTOR", "ARCHIVE"])
def test_changed_input_or_output_never_published(media, tmp_path, monkeypatch, constant):
    monkeypatch.setattr(kit, constant, "0" * 64)
    with pytest.raises(ValueError):
        kit.build(media, tmp_path.resolve() / kit.FOLDER)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_command_rejects_old_pin_and_incomplete_delivery_before_output(desk, edition, tmp_path):
    folder, record = desk
    root = tmp_path.resolve()
    source, destination = root / "empty", root / "new"
    source.mkdir()
    command = kit.entry.offline_command(edition, ARCH)
    assert command in json.loads(re.search('const commands = (.*);', (folder / "START.html").read_text()).group(1)).values()
    for pin, prompt in (("0" * 64, False), (record["sums_sha256"], True)):
        fingerprint = "SHA256:" + "C" * 43
        run = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", command], cwd=folder, text=True,
                             input=f"{pin}\n{source}\n{fingerprint}\nyes\n{destination}\n", timeout=30, capture_output=True)
        assert run.returncode == 1 and ("공급사 공개키" in run.stdout) == prompt
        assert "yes >" not in run.stdout and fingerprint not in run.stdout + run.stderr
        assert not destination.exists() and not list(source.iterdir())


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_uninstalled_path_cannot_pass_inspection(desk, edition, tmp_path):
    tool = desk[0] / "site/Inspect.pyz"
    run = subprocess.run([sys.executable, "-ISB", tool, "--expect", edition, "--root", tmp_path.resolve(),
                          "--ticket", "2" * 32], capture_output=True, timeout=15)
    assert run.returncode == 1 and not run.stderr and not list(tmp_path.iterdir())
    state = json.loads(run.stdout)
    assert state["release"] == kit.RELEASE and state["edition"] == edition and not state["ok"]
    assert state["ticket"] == "2" * 32 and state["packages"] == state["portal"] == state["routes"] == "not_checked"
