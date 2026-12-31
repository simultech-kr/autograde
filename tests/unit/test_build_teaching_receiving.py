"""The teaching pair has its own manifest and never releases an answer ZIP as a handout."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import sys
from unicodedata import normalize
from zipfile import ZipFile

import pytest

from scripts import build_teaching_receiving as delivery


def test_real_catalog_binds_two_fixed_recipients_and_is_distinct_from_studio():
    raw = delivery.manifest()
    assert sha256(raw).hexdigest() == delivery.hub.TEACHING_FILES["delivery.json"]
    assert raw != delivery.kit.manifest(bulk=True)
    data = json.loads(raw)
    assert data["production_approved"] is False
    assert [(r["audience"], r["name"]) for r in data["artifacts"]] == [
        ("instructor", delivery.hub.FACULTY), ("student", delivery.STUDENT)]
    assert set(delivery.PACKAGES).isdisjoint(delivery.kit.studio.PACKAGES)
    assert delivery.pack.INSTRUCTOR.split("/")[-1] not in delivery.PACKAGES
    assert delivery.kit.verifier._select(raw, delivery.STUDENT, "student")["sha256"] == (
        delivery.hub.LESSON[delivery.pack.STUDENT])
    with pytest.raises(ValueError):
        delivery.kit.verifier._select(raw, delivery.hub.FACULTY, "student")


@pytest.fixture()
def folder(tmp_path, monkeypatch):
    folder = tmp_path.resolve() / "실습"
    catalog = {}
    for name, (role, sub, *_) in delivery.PACKAGES.items():
        path = folder / sub / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = b"TEST-ANSWERS-PRIVATE" if role == "instructor" else b"TEST-LAB-PUBLIC"
        path.write_bytes(raw)
        catalog[name] = role, sub, len(raw), sha256(raw).hexdigest()
    monkeypatch.setattr(delivery, "PACKAGES", catalog)
    monkeypatch.setattr(delivery.teaching_notice_review, "review", lambda *_: b"pending")
    return folder


def test_verifier_is_self_contained_has_both_modes_and_contains_no_payloads(folder):
    dest = folder.parent / "verify"
    checks = delivery.prepare(folder, dest)
    assert checks == delivery.prepare(folder, dest, check=True)
    assert checks == delivery.prepare(folder, folder.parent / "again")
    with ZipFile(dest / delivery.TOOL) as archive:
        assert set(archive.namelist()) == set(checks) - {delivery.TOOL}
        assert not set(delivery.PACKAGES).intersection(archive.namelist())
        assert all(b"TEST-ANSWERS" not in archive.read(name) for name in archive.namelist())
        page = archive.read("VERIFY.html").decode()
        assert "@@" not in page and "connect-src 'none'" in page
        assert 'id="student"' in page and 'id="instructor"' in page and 'id="institution"' not in page
        encoded = b64encode(delivery.manifest())
        assert encoded.decode() in page
        for tag in ("style", "script"):
            text, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
            assert f"{tag}-src 'sha256-{b64encode(sha256(text.encode()).digest()).decode()}'" in page
        with ZipFile(BytesIO(archive.read("Autograde-Verify.pyz"))) as cli:
            assert encoded in cli.read("__main__.py")
            for name in ("studio_receipt.py", "cohort_receipt.py"):
                source = cli.read(name).decode()
                assert '"student"' in source and '"institution"' not in source
                assert "R10.49.24" not in source and "Autograde-Python-Studio" not in source
    (dest / "delivery.json").write_bytes(b"older")
    with pytest.raises(ValueError):
        delivery.prepare(folder, dest, check=True)
    with pytest.raises(FileExistsError):
        delivery.prepare(folder, dest)
    assert (dest / "delivery.json").read_bytes() == b"older"


def test_synced_korean_name_still_checks_bytes_and_rejects_ambiguous_copies(folder):
    target = folder.parent / "tools"
    expected = delivery.prepare(folder, target)
    name = "구성 검토.md"
    decomposed = target / normalize("NFD", name)
    (target / name).rename(target / "temp")
    (target / "temp").rename(decomposed)
    assert expected == delivery.prepare(folder, target, check=True)
    # Even if the host filesystem cannot store both forms, exercise duplicate detection.
    with pytest.raises(ValueError, match="파일 목록"):
        delivery.kit._check_names([target / name, decomposed], {name: b"pending"})
    decomposed.write_bytes(b"changed")
    with pytest.raises(ValueError, match="다릅니다"):
        delivery.prepare(folder, target, check=True)


@pytest.mark.parametrize("change", ["alter", "rename", "symlink", "hardlink", "parent", "missing"])
@pytest.mark.parametrize("rel", [delivery.pack.STUDENT, delivery.hub.FACULTY])
def test_replacement_is_rejected_before_writing(folder, rel, change):
    path = folder / rel
    if change == "alter":
        path.write_bytes(path.read_bytes()[:-1] + b"!")
    elif change == "rename":
        other = delivery.hub.FACULTY if rel == delivery.pack.STUDENT else delivery.pack.STUDENT
        path.write_bytes((folder / other).read_bytes())
    elif change == "symlink":
        path.symlink_to(path.rename(folder.parent / "real"))
    elif change == "hardlink":
        (folder.parent / "alias").hardlink_to(path)
    elif change == "parent":
        parent = path.parent
        parent.symlink_to(parent.rename(folder.parent / "real"), target_is_directory=True)
    else:
        path.unlink()
    target = folder.parent / "dest"
    with pytest.raises(ValueError, match="검수한 원본"):
        delivery.prepare(folder, target)
    assert not target.exists()


@pytest.mark.parametrize("args", [[], ["--audience", "instructor"], ["--output", "elsewhere"]])
def test_operator_cannot_mix_audiences_or_stage_without_signature(folder, args):
    target = folder.parent / "not-created"
    proof = folder.parent / "invalid"
    proof.write_bytes(b"unsigned")
    cli = Path(delivery.__file__).resolve()
    run = subprocess.run([sys.executable, "-ISB", cli, "stage", "--audience", "student",
                          "--folder", folder, "--output", target, "--signature", proof, "--public-key", proof,
                          "--fingerprint", "invalid", *args], capture_output=True, cwd=folder, timeout=15)
    assert run.returncode == (2 if args else 1)
    assert b"Traceback" not in run.stderr
    assert not target.exists() and not (folder / "elsewhere").exists()

