"""Exercise the commands in the distributed installation desk. No account, service or order needed."""
from base64 import b64encode
from hashlib import sha256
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
    pytest.skip("Institution server uses macOS or Ubuntu", allow_module_level=True)

from scripts import build_inspection_desk as kit
from test_gradebook_site import _snapshot
from test_history_delivery import media  # noqa: F401
from test_portal_desk_flow import _run


@pytest.fixture(scope="module")
def unpacked(media):
    with TemporaryDirectory(prefix="desk-r2-") as temp:
        path = Path(temp).resolve()
        source = path / kit.FOLDER
        proof = kit.build(media, source)
        assert proof == kit.build(media, source, check=True)
        assert proof["revision"] == 2 and proof["orders_created"] == 0
        assert not any(proof[x] for x in ("installed", "includes_server", "production_approved"))
        raw = source.with_suffix(".zip").read_bytes()
        assert kit.digest(raw) == proof["zip_sha256"] and len(raw) == proof["zip_bytes"]
        with ZipFile(source.with_suffix(".zip")) as bundle:
            assert len(bundle.namelist()) == len(set(bundle.namelist())) == 9
            bundle.extractall(path / "검토 파일")
        folder = path / "검토 파일" / kit.FOLDER
        received = _snapshot(folder)
        with pytest.raises(ValueError):
            kit.build(media, source)
        yield folder, proof
        assert _snapshot(folder) == received
        assert proof == kit.build(media, source, check=True)
    assert not os.path.lexists(temp)


def test_first_desk_preserved_and_only_site_check_replaced(unpacked, media):
    folder, proof = unpacked
    original = media / kit.desk.FOLDER
    for child in original.rglob("*"):
        if child.is_file() and child.name not in ("START.html", "SHA256SUMS", "check_history_site.py"):
            assert child.read_bytes() == (folder / child.relative_to(original)).read_bytes()
    assert set(p.name for p in (folder / "site").iterdir()) == {"Inspect.pyz", "START.html"}
    assert (folder / "site/Inspect.pyz").read_bytes() == kit.application(media)
    assert proof["inspector_sha256"] in (folder / "site/START.html").read_text()
    assert kit.digest(original.with_suffix(".zip").read_bytes()) == kit.PINS["desk"]
    with ZipFile(folder / "site/Inspect.pyz") as bundle:
        assert len(bundle.namelist()) == len(set(bundle.namelist()))
        assert not {"previous_site.py", "scripts/portal_health/cli.py"} & set(bundle.namelist())


@pytest.mark.parametrize("name", ["START.html", "site/START.html"])
def test_opened_pages_have_exact_styles_and_logic(unpacked, name):
    folder, _ = unpacked
    html = (folder / name).read_text()
    assert not re.search(r"@[A-Z_]+@", html)
    policy, = re.findall(r'http-equiv="Content-Security-Policy" content="([^"]+)"', html)
    assert "default-src 'none'" in policy
    for tag in ("style", "script"):
        text, = re.findall(fr"<{tag}>(.*?)</{tag}>", html, re.S)
        digest = b64encode(sha256(text.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in policy


@pytest.mark.parametrize("key", ["site", "desk", "health", "pack"])
def test_mixed_inputs_stop_before_creating_folder(key, media, tmp_path, monkeypatch):
    dest = tmp_path.resolve() / kit.FOLDER
    monkeypatch.setitem(kit.PINS, key, "0" * 64)
    with pytest.raises(ValueError):
        kit.build(media, dest)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("platform", ["mac", "ubuntu"])
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_bash_check_rejects_first_edition_manifest(unpacked, tmp_path, media, platform, edition):
    folder, proof = unpacked
    old = kit.digest((media / kit.desk.FOLDER / "SHA256SUMS").read_bytes())
    assert old != proof["sums_sha256"]
    for pin in (proof["sums_sha256"], old):
        proc = _run(folder, tmp_path.resolve(), "site", edition, platform, pin)
        assert (proc.returncode == 0) is (pin == proof["sums_sha256"])
    assert not list(tmp_path.iterdir())


def _check(folder, target, dest):
    return subprocess.run([sys.executable, "-ISB", "./Inspect.pyz", "--expect", "standard",
                           "--ticket", "ac" * 16, "--save"], cwd=folder / "site",
                          input=f"{target}\n{dest}\n".encode(), capture_output=True, timeout=15)


def test_interactive_paths_with_spaces_and_no_overwrite(unpacked, tmp_path):
    folder, _ = unpacked
    base = tmp_path.resolve()
    target = base / "설치 폴더"
    target.mkdir()
    dest = base / "시험 결과"
    proc = _check(folder, target, dest)
    assert proc.returncode == 1 and os.fsencode(target) not in proc.stdout + proc.stderr
    assert proc.stdout == (dest / "report.json").read_bytes()
    assert [p.name for p in dest.iterdir()] == ["report.json"]
    result = json.loads(proc.stdout)
    assert not result["ok"] and result["ticket"] == "ac" * 16
    assert result["routes"] == result["packages"] == "not_checked"
    before = _snapshot(base)
    for output in (dest, folder / "reports", folder / "site/tmp", folder / "help/tmp", target / "new"):
        again = _check(folder, target, output)
        assert again.returncode == 2 and not again.stdout
    assert _snapshot(base) == before
