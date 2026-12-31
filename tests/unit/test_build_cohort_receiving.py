"""Handoff assembly must not mix audiences or quietly bless different package bytes."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
import zipfile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_cohort_receiving as kit, cohort_notice_index
finally:
    sys.path.pop(0)


def _synthetic(tmp_path, monkeypatch, release):
    root = tmp_path.resolve() / "내부 시험"
    entries = {}
    for name, (role, subdir, _, _) in release.PACKAGES.items():
        dest = root / subdir / name
        dest.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        data = ("synthetic package " + name).encode()
        dest.write_bytes(data)
        entries[name] = role, subdir, len(data), sha256(data).hexdigest()
    monkeypatch.setattr(release, "PACKAGES", entries)
    return root


@pytest.fixture
def folder(tmp_path, monkeypatch):
    monkeypatch.setattr(cohort_notice_index, "index_bytes", lambda blob: b'{"status":"pending"}')
    return _synthetic(tmp_path, monkeypatch, kit)


@pytest.fixture
def studio(tmp_path, monkeypatch):
    monkeypatch.setattr(kit.studio, "index_bytes", lambda blob: b'{"status":"pending"}')
    return _synthetic(tmp_path, monkeypatch, kit.studio)


def test_reviewed_release_snapshot():
    assert sha256(kit.manifest()).hexdigest() == "a7eb0439644e0c58f6162a612b9bcaca867aa7d911b30c7ee9dc9a3c5ab6c55b"
    assert kit.hub.PORTABLE in kit.PACKAGES
    assert {name for name, row in kit.PACKAGES.items() if row[0] == "institution"} == {
        kit.COHORT, kit.COMPARE, kit.hub.TOOLKIT}


def test_bulk_release_snapshot_is_distinct_and_never_trusts_a_different_editor():
    raw = kit.manifest(bulk=True)
    assert sha256(raw).hexdigest() == "e359ada48fb43caf0d0d75651670bea28c4099bb58fa9a5c7a3481e3db7b626a"
    assert set(kit.studio.PACKAGES).isdisjoint(kit.PACKAGES)
    assert [item["audience"] for item in json.loads(raw)["artifacts"]] == ["instructor"] + ["institution"] * 3
    with pytest.raises(ValueError, match="검토한 교수자"):
        kit.studio.index_bytes(b"unreviewed")
    with pytest.raises(ValueError, match="기존 수령"):
        kit.studio.cli(b"unrelated template")


def test_bulk_handoff_contains_the_reviewed_role_names_and_one_page_notice_index(studio):
    dest = studio.parent / "independent"
    expected = kit.prepare(studio, dest, bulk=True)
    assert expected == kit.prepare(studio, dest, bulk=True, check=True)
    assert expected == kit.prepare(studio, studio.parent / "repeat", bulk=True)
    with zipfile.ZipFile(dest / kit.studio.TOOL) as bundle:
        assert set(bundle.namelist()) == set(expected) - {kit.studio.TOOL}
        assert not set(kit.studio.PACKAGES).intersection(bundle.namelist())
        assert "studio-notices.json" in bundle.namelist() and "portable-notices.json" not in bundle.namelist()
        assert bundle.read("check_studio_restore.py") == kit.studio.restore.render()
        for name in bundle.namelist():
            assert sha256(bundle.read(name)).hexdigest() == expected[name]
            assert b"R10.49.24" not in bundle.read(name)
        page = bundle.read("VERIFY.html").decode()
        assert "@@" not in page and "connect-src 'none'" in page
        for name in ("style", "script"):
            text, = re.findall(f"<{name}>(.*?)</{name}>", page, re.S)
            digest = b64encode(sha256(text.encode()).digest()).decode()
            assert f"{name}-src 'sha256-{digest}'" in page
        raw = kit.manifest(bulk=True)
        assert raw == bundle.read("delivery.json") and b64encode(raw).decode() in page
        with zipfile.ZipFile(BytesIO(bundle.read("Autograde-Verify.pyz"))) as cli:
            assert b64encode(raw) in cli.read("__main__.py")
            assert kit.studio.EDITOR.encode() in cli.read("cohort_receipt.py")
            assert b"Autograde-Python-Institution-" in cli.read("cohort_receipt.py")
            assert b"Autograde-Python-Portable-" not in cli.read("cohort_receipt.py")
    (dest / "VERIFY.html").write_bytes(b"changed")
    with pytest.raises(ValueError):
        kit.prepare(studio, dest, bulk=True, check=True)
    with pytest.raises(FileExistsError):
        kit.prepare(studio, dest, bulk=True)


@pytest.mark.parametrize("kind", ["changed", "omit", "link", "hardlink"])
@pytest.mark.parametrize("name", list(kit.studio.PACKAGES))
def test_different_bulk_zip_never_reissued(studio, kind, name):
    source = studio / kit.studio.PACKAGES[name][1] / name
    if kind == "omit":
        source.unlink()
    elif kind == "changed":
        source.write_bytes(b"X" + source.read_bytes()[1:])
    elif kind == "link":
        source.symlink_to(source.rename(studio.parent / "other"))
    else:
        (studio.parent / "other").hardlink_to(source)
    dest = studio.parent / "never"
    with pytest.raises(ValueError, match="검수한 원본"):
        kit.prepare(studio, dest, bulk=True)
    assert not dest.exists()


@pytest.mark.parametrize("audience", ["instructor", "institution"])
def test_demo_content_check_never_downgrades_a_signed_request_or_creates_receipts(studio, audience):
    dest = studio.parent / "tools"
    kit.prepare(studio, dest, bulk=True)
    with pytest.raises(ValueError, match="검수한 원본"):
        kit.prepare(studio, studio.parent / "wrong", bulk=False)
    files = studio.parent / "artifacts"
    files.mkdir()
    for name, content in kit._snapshot(studio, audience, bulk=True).items():
        (files / name).write_bytes(content)
    receipt = studio.parent / "receipt.json"
    cmd = [sys.executable, "-ISB", dest / "Autograde-Verify.pyz", "--audience", audience, "--directory", files]

    def run(code, *args):
        proc = subprocess.run([*cmd, *args], capture_output=True, timeout=10, cwd=studio)
        assert proc.returncode == code and not receipt.exists() and b"Traceback" not in proc.stderr, proc
        if code == 0:
            assert "발행자 미확인" in proc.stdout.decode()

    run(2)
    run(1, "--public-key", "missing.key", "--signature", "missing.sig", "--fingerprint", "x", "--receipt", receipt)
    flag = "--contents-only"
    for extra in ([flag], ["--signature", "fake"], ["--public-key", "fake"], ["--receipt", receipt],
                  ["--fingerprint", "fake"], ["--audience", audience], ["--directory", files]):
        run(2, flag, *extra)
    run(0, flag)
    file = next(files.iterdir())
    file.write_bytes(b"x" + file.read_bytes()[1:])
    run(1, flag)
    with pytest.raises(ValueError):
        kit.stage(studio, studio.parent / "never", audience=audience, fingerprint="", signature=file,
                  public_key=file, bulk=True)
    assert not (studio.parent / "never").exists()


def test_reproducible_and_offline(folder):
    prepared = folder.parent / "independent"
    expected = kit.prepare(folder, prepared)
    assert expected == kit.prepare(folder, prepared, check=True)
    assert expected == kit.prepare(folder, folder.parent / "repeat")
    page = (prepared / "VERIFY.html").read_text()
    assert "@@" not in page and "connect-src 'none'" in page
    for name in ("style", "script"):
        text, = re.findall(f"<{name}>(.*?)</{name}>", page, re.S)
        digest = b64encode(sha256(text.encode()).digest()).decode()
        assert f"{name}-src 'sha256-{digest}'" in page
    raw = (prepared / "delivery.json").read_bytes()
    assert b64encode(raw).decode() in page
    assert json.loads(raw)["production_approved"] is False
    assert len(json.loads(raw)["artifacts"]) == 4
    with zipfile.ZipFile(prepared / kit.TOOL) as bundle:
        assert set(bundle.namelist()) == set(expected) - {kit.TOOL}
        assert not set(kit.PACKAGES).intersection(bundle.namelist())
        for name in bundle.namelist():
            assert sha256(bundle.read(name)).hexdigest() == expected[name]
        with zipfile.ZipFile(BytesIO(bundle.read("Autograde-Verify.pyz"))) as cli:
            assert set(cli.namelist()) == {"__main__.py", "verifier.py", "cohort_receipt.py"}
            assert b64encode(raw) in cli.read("__main__.py")


@pytest.mark.parametrize("kind", ["append", "omit", "flip", "link", "hardlink"])
@pytest.mark.parametrize("name", list(kit.PACKAGES))
def test_bad_release_is_not_republished(folder, kind, name):
    dest = folder.parent / "never"
    original = folder / kit.PACKAGES[name][1] / name
    if kind == "append":
        original.write_bytes(original.read_bytes() + b"extra")
    elif kind == "omit":
        original.unlink()
    elif kind == "flip":
        original.write_bytes(b"X" + original.read_bytes()[1:])
    elif kind == "link":
        original.symlink_to(original.rename(folder.parent / "file"))
    else:
        (folder.parent / "file").hardlink_to(original)
    with pytest.raises(ValueError, match="검수한 원본"):
        kit.prepare(folder, dest)
    assert not dest.exists()


@pytest.mark.parametrize("name", [kit.TOOL, "VERIFY.html", "portable-notices.json", "unreviewed.py"])
def test_changed_verifier_and_extra_files_rejected_without_overwrite(folder, name):
    dest = folder.parent / "check"
    kit.prepare(folder, dest)
    (dest / name).write_bytes(b"preserve")
    with pytest.raises(ValueError):
        kit.prepare(folder, dest, check=True)
    with pytest.raises(FileExistsError):
        kit.prepare(folder, dest)
    assert (dest / name).read_bytes() == b"preserve"


@pytest.mark.parametrize("role", ["student", "instructor", "institution", None, ""])
def test_delivery_never_stages_without_valid_proof(folder, role):
    dest = folder.parent / "do-not-stage"
    bad = folder.parent / "wrong"
    bad.write_bytes(b"Not a public key")
    with pytest.raises(ValueError):
        kit.stage(folder, dest, audience=role, fingerprint="", signature=bad, public_key=bad)
    assert not dest.exists()


def test_partial_result_not_left_on_storage_failure(folder, monkeypatch):
    dest = folder.parent / "incomplete"
    real = kit.os.open

    def fail(path, flags, *args, **kwargs):
        if Path(path).name == "delivery.json" and flags & kit.os.O_EXCL:
            raise OSError("disk full")
        return real(path, flags, *args, **kwargs)

    monkeypatch.setattr(kit.os, "open", fail)
    with pytest.raises(OSError, match="disk full"):
        kit.prepare(folder, dest)
    assert not dest.exists()
