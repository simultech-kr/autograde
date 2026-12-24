"""R10.28 review pins, inclusion boundaries, OCI identity and reproducibility."""
from hashlib import sha256
import io
import json
from pathlib import Path
import runpy
from types import SimpleNamespace
from zipfile import ZipFile

import pytest


ROOT = Path(__file__).resolve().parents[2]
kit = SimpleNamespace(**runpy.run_path(str(ROOT / "scripts/build_python_kit_notices.py")))


@pytest.mark.parametrize("role", sorted(kit.PINS))
def test_unreviewed_bytes_cannot_supply_their_own_hash(role, tmp_path, monkeypatch):
    path = tmp_path / "source"
    path.write_bytes(b"approved")
    monkeypatch.setitem(kit.PINS, role, (8, sha256(b"approved").hexdigest()))
    assert kit._load(path, role) == b"approved"
    path.write_bytes(b"attacker")
    with pytest.raises(ValueError, match="SHA-256"):
        kit._load(path, role)
    path.write_bytes(b"")
    with pytest.raises(ValueError, match="크기"):
        kit._load(path, role)


@pytest.mark.parametrize("key", ["path", "identical", "sha256", "baseline_sha256"])
def test_evidence_needs_exact_path_and_both_hashes(key):
    row = dict(path="archive", identical=True, sha256="digest", baseline_sha256="digest")
    kit._check_anchor({"component": row}, "component", "archive", "digest")
    row[key] = "changed"
    with pytest.raises(ValueError, match="불일치"):
        kit._check_anchor({"component": row}, "component", "archive", "digest")


@pytest.mark.parametrize("field", ["Id", "Os", "Architecture", "RepoDigests", "RootFS"])
def test_local_image_verifies_both_manifest_and_uncompressed_layers(monkeypatch, field):
    manifest = kit.GRADERS["arm64"][0]
    name = "autograde-kit-python-312-457e0286fc132c45@sha256:" + manifest
    image = dict(Os="linux", Architecture="arm64", Id="sha256:" + manifest, RepoDigests=[name],
                 RootFS={"Layers": ["one", "two"]})

    def inspect(cmd, **kwargs):
        assert cmd == ["docker", "image", "inspect", "docker.io/library/" + name]
        return json.dumps([image]).encode()

    monkeypatch.setattr(kit.subprocess, "check_output", inspect)
    kit._local_image("config", ["one", "two"])
    image[field] = {"Layers": ["two", "one"]} if field == "RootFS" else "wrong"
    with pytest.raises(ValueError, match="arm64"):
        kit._local_image("config", ["one", "two"])


def test_review_selects_only_shipped_rows_and_requires_matching_originals():
    notices = {f"notices/wheels/{i}.txt": b"text" for i in range(228)}
    rows = [dict(group=group, status="검토", links=[["text", "notices/wheels/0.txt"]], evidence="ref")
            for group, n in kit.SCOPE.items() for _ in range(n)]
    rows[0]["links"] = [["text", k] for k in notices]
    rows.extend([dict(group="Mac 학생 IDE"), dict(group="교수자 서버", status="자체 제품")])
    report = dict(components=rows, notices={k: sha256(v).hexdigest() for k, v in notices.items()})
    archive = SimpleNamespace(read=lambda name: notices[name.removeprefix(kit.PRIOR)])
    selected, files = kit._select(report, archive, {"ref": "archive"}, notices)
    assert files == notices and len(selected) == 201
    assert all(r["group"] != "Mac 학생 IDE" and r["status"] != "자체 제품" for r in selected)
    with pytest.raises(ValueError, match="동봉"):
        kit._select(report, archive, {"ref": "archive"}, {"notices/wheels/0.txt": b"changed"})
    notices["notices/wheels/0.txt"] = b"other"
    with pytest.raises(ValueError, match="해시"):
        kit._select(report, archive, {"ref": "archive"}, {})


@pytest.mark.parametrize("name", ["notices/ides/a.txt", "notices/wheels/../x.txt", r"notices/wheels/a\b.txt"])
def test_foreign_or_unsafe_path_never_read(name):
    row = dict(group="교수자 서버", status="검토", links=[["x", name]])
    with pytest.raises(ValueError, match="경로"):
        kit._select(dict(components=[row]), None, {}, {})


def test_review_zip_is_deterministic_and_no_overwrite(tmp_path):
    dest = tmp_path / "output.zip"
    digest = kit._write({"text.txt": b"one"}, dest)
    assert kit._write({"text.txt": b"one"}, tmp_path / "other.zip") == digest
    with pytest.raises(ValueError):
        kit._write({"text.txt": b"two"}, dest)
    with ZipFile(io.BytesIO(dest.read_bytes())) as z:
        assert z.read(kit.REPORT + "/text.txt") == b"one"
        assert z.read(kit.REPORT + "/SHA256SUMS") == (sha256(b"one").hexdigest() + "  text.txt\n").encode()
