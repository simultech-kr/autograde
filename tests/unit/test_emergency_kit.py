"""Inspect the issued, offline support pack without installing or running a VM."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu release tool requires POSIX", allow_module_level=True)

from scripts import build_ubuntu_emergency as kit


def test_one_current_product_and_no_credential_payloads():
    cli = kit.build()
    with ZipFile(BytesIO(cli)) as z:
        assert len(z.namelist()) == len(set(z.namelist())) == 8
        assert z.read("__main__.py") == (kit.FOLDER / "emergency.py").read_bytes()
        assert z.read("transfer_review.py") == (kit.FOLDER / "transfer_review.py").read_bytes()
        for n in ("portal_boot.py", "reboot_check.py"):
            doc = z.read(n).decode()
            profiles = re.findall(r'^    "([a-f0-9]{64})": \("([a-f0-9]{12})", "(standard|google)"\),$', doc, re.M)
            assert sorted(profiles) == sorted((v, kit.BOARD, k) for k, v in kit.resolve(kit.BOARD).manifests.items())
        for path in z.namelist():
            assert Path(path).name == path and path.endswith(".py")
            compile(z.read(path), path, "exec", dont_inherit=True)
    assert cli == kit.build()


def test_issued_cli_parses_help_and_redacts_unknown_parameters(tmp_path):
    f = tmp_path / kit.NAME
    f.write_bytes(kit.build())
    run = lambda *args: subprocess.run([sys.executable, "-ISB", f, *args], timeout=15, capture_output=True)
    help_result = run("--help")
    assert help_result.returncode == 0 and b"--confirm-changes-reviewed" in help_result.stdout
    response = run("restore", "--archive", "private-archive", "--extra", "private-parameter")
    assert response.returncode != 0 and not response.stderr
    assert b"private" not in response.stdout and b'"error": "input"' in response.stdout


@pytest.fixture(scope="module")
def bundle():
    media = os.getenv("AUTOGRADE_SOURCE_TEST_KITS")
    if not media:
        pytest.skip("Need the issued media for packaging checks")
    media = Path(media).resolve(strict=True)
    body = kit.package(media)
    assert body == kit.package(media)
    with ZipFile(BytesIO(body)) as z:
        folder = kit.BUNDLE + "/"
        entries = {name.removeprefix(folder): z.read(name) for name in z.namelist()}
        assert len(entries) == len(z.namelist())
        assert all(name.startswith(folder) and (z.getinfo(name).external_attr >> 16) == 0o100600 for name in z.namelist())
        return entries


def test_customer_files_only(bundle):
    assert set(bundle) == {kit.NAME, kit.preparation.NAME, kit.PAGE, kit.resolve(kit.BOARD).kit + ".zip",
                           "START.html", "SHA256SUMS", "REPLACEMENT.md", "INTAKE.md", "README.md",
                           "handover.html", "receive.html", "readiness.html", "restore.html"}
    lines = "".join(sha256(value).hexdigest()+"  "+name+"\n" for name, value in sorted(bundle.items())
                    if name != "SHA256SUMS")
    assert bundle["SHA256SUMS"] == lines.encode()
    assert bundle[kit.NAME] == kit.build() and bundle[kit.PAGE] == kit.render()
    assert bundle[kit.preparation.NAME] == kit.preparation.build()


@pytest.mark.parametrize("name", ["INTAKE.md", "REPLACEMENT.md", "README.md"])
def test_internal_links_and_bash(bundle, name):
    doc = bundle[name].decode()
    sections = re.findall(r'\[.*?\]\(([^)]+)\)', doc)
    assert sections
    for link in sections:
        path, _, fragment = link.partition("#")
        assert path in bundle
        if fragment:
            titles = re.findall(r'^#{1,3} (.*)$', bundle[path].decode(), re.M)
            assert fragment in {t.lower().replace(".", "").replace(" ", "-") for t in titles}
    snippets = re.findall(r"^ *\x60{3}bash\n(.*?)^ *\x60{3}", doc, re.M | re.S)
    assert len(snippets) == doc.count("\x60\x60\x60") // 2
    for block in snippets:
        subprocess.run(["bash", "-n"], input=block.encode(), check=True, timeout=5)


def test_unverified_attachments_rejected(tmp_path):
    with pytest.raises((ValueError, OSError)):
        kit.publish(tmp_path, tmp_path / "unrelated.pyz")
    assert not list(tmp_path.iterdir())
    with pytest.raises((ValueError, OSError)):
        kit.previous_page("seat139", "summary.json")
