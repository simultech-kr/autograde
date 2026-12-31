"""Check the customer's offline tool ZIP against the three reviewed source ZIPs."""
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

if sys.platform not in ("darwin", "linux"):
    pytest.skip("The institution desk requires macOS or Ubuntu.", allow_module_level=True)

from scripts import build_portal_desk as desk


VERSION = "e0d6c0c18db4"
FOLDER = f"Autograde-Portal-Desk-{VERSION}"
INTAKE = f"Autograde-Portal-Intake-{VERSION}.zip"
SITE = f"Autograde-Portal-Site-Check-{VERSION}-r2.zip"
HELP = f"Autograde-Portal-Install-Check-{VERSION}.zip"
# Independent member allowlist and pins from the grade180–182 media receipts.
COPIED = {
    "intake/Update-Intake.pyz": "d24d9066c728c5f663c42a800a0b228cf19b0bad293b4b532b4e84bf6ddea4ad",
    "intake/delivery.json": "aec7d8654af5fc36fcad4dbc9cee9ec167cff05874a1782d92b9d262c7bea39e",
    "site/check_readiness_site.py": "e8416281173351ab4a537378f6781a28c43e0353fd06105953d5f3cc8dfeab39",
    "help/Install-Check.pyz": "c54fedab17c950edf036f5e2226e3497b60a37bef480e1e366fc4fe9671bec25",
    "help/START-HERE.md": "372cc39664874a34cdfdd49cb2474bec0bbea6d7494c4b0228c6646866015eed",
}
MEMBERS = set(COPIED) | {"Start.py", "START.html", "site/START.html", "SHA256SUMS"}


@pytest.fixture(scope="module")
def media():
    supplied = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    path = Path(supplied or Path(__file__).resolve().parents[3] / "output")
    if not supplied and not (path / INTAKE).is_file():
        pytest.skip("Supply the reviewed portal kits to check the offline desk.")
    return path.resolve(strict=True)


@pytest.fixture
def work():
    with TemporaryDirectory(prefix="ag-desk-") as temp:
        yield Path(temp).resolve()
    assert not os.path.lexists(temp)


def _run(media, folder, *options):
    return subprocess.run(
        [sys.executable, "-ISB", desk.__file__, "--media", media, "--output", folder, *options],
        cwd=folder.parent, capture_output=True, timeout=15,
    )


def test_published_package_is_reproducible_and_only_contains_review_tools(media, work):
    folder = work / FOLDER
    bundle = folder.with_suffix(".zip")
    run = _run(media, folder)
    assert run.returncode == 0, run.stderr
    assert set(work.iterdir()) == {folder, bundle}
    with ZipFile(bundle) as package:
        assert sorted(package.namelist()) == sorted(f"{FOLDER}/{name}" for name in MEMBERS)
        assert all(item.external_attr >> 16 == 0o100600 for item in package.infolist())
        files = {name: package.read(f"{FOLDER}/{name}") for name in MEMBERS}
    assert files == {name: (folder / name).read_bytes() for name in MEMBERS}
    assert {name: sha256(files[name]).hexdigest() for name in COPIED} == COPIED
    assert files["Start.py"] == (desk.ASSETS / "start.py").read_bytes()
    assert b'href="../START.html"' in files["site/START.html"]
    assert files["SHA256SUMS"] == "".join(
        f"{sha256(files[name]).hexdigest()}  {name}\n" for name in sorted(MEMBERS - {"SHA256SUMS"})
    ).encode()
    assert json.loads(run.stdout) == dict(
        verified=True, release=VERSION, tool_files=9, includes_server=False, production_approved=False,
        delivery_signature_checked=False, installed=False, zip_sha256=sha256(bundle.read_bytes()).hexdigest(),
        sums_sha256=sha256(files["SHA256SUMS"]).hexdigest(),
    )
    check = _run(media, folder, "--check")
    assert check.returncode == 0 and check.stdout == run.stdout
    other = work / "다른 경로"
    other.mkdir()
    desk.build(media, other / FOLDER)
    assert (other / bundle.name).read_bytes() == bundle.read_bytes()


def test_offline_entry_page_pins_the_actual_embedded_commands_and_style():
    page = desk.start().decode()
    policy, = re.findall(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page)
    directives = {item.strip() for item in policy.split(";")}
    assert {"default-src 'none'", "base-uri 'none'", "form-action 'none'"} <= directives
    for tag in ("style", "script"):
        text, = re.findall(fr"<{tag}>(.*?)</{tag}>", page, re.S)
        pin = b64encode(sha256(text.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in directives
    assert VERSION in page and not re.search(r"@[A-Z_]+@", page)
    assert json.dumps(desk.commands(), ensure_ascii=False, sort_keys=True) in page


@pytest.mark.parametrize("problem", [INTAKE, SITE, HELP, "missing", "r1", "linked"])
def test_refuses_changed_sources_before_publication(media, work, problem):
    inputs = work / "sources"
    inputs.mkdir()
    for item in (INTAKE, SITE, HELP):
        shutil.copyfile(media / item, inputs / item)
    site = inputs / SITE
    if problem == "missing":
        site.unlink()
    elif problem == "r1":
        shutil.copyfile(media / SITE.replace("-r2.zip", ".zip"), site)
    elif problem == "linked":
        site.unlink()
        site.symlink_to(media / SITE)
    else:
        with ZipFile(inputs / problem, "a") as package:
            package.writestr("unexpected.txt", b"extra")
    run = _run(inputs, work / FOLDER)
    assert run.returncode == 2 and not run.stdout and b"Traceback" not in run.stderr
    assert set(work.iterdir()) == {inputs}


@pytest.mark.parametrize("occupied", ["folder", "archive", "dangling"])
def test_never_replaces_existing_output(media, work, occupied):
    folder = work / FOLDER
    bundle = folder.with_suffix(".zip")
    if occupied == "folder":
        folder.mkdir()
        (folder / "keep").write_bytes(b"before")
    elif occupied == "archive":
        bundle.write_bytes(b"before")
    else:
        bundle.symlink_to(work / "missing")
    with pytest.raises(ValueError):
        desk.build(media, folder)
    assert list(work.iterdir()) == [folder if occupied == "folder" else bundle]
    if occupied == "dangling":
        assert bundle.is_symlink()
    else:
        assert (folder / "keep" if occupied == "folder" else bundle).read_bytes() == b"before"


@pytest.mark.parametrize("change", ["added", "nested", "changed", "archive", "linked"])
def test_read_only_check_rejects_changed_package_without_repair(media, work, change):
    folder = work / FOLDER
    desk.build(media, folder)
    if change == "linked":
        site = folder / "site"
        site.rename(work / "other")
        site.symlink_to(work / "other", target_is_directory=True)
    else:
        target = {"added": folder / "extra", "nested": folder / "help/extra",
                  "changed": folder / "Start.py", "archive": folder.with_suffix(".zip")}[change]
        target.write_bytes(b"changed")
    run = _run(media, folder, "--check")
    assert run.returncode == 2 and not run.stdout and b"Traceback" not in run.stderr
    if change == "linked":
        assert site.is_symlink()
    else:
        assert target.read_bytes() == b"changed"
