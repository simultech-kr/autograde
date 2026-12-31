"""An offline evaluation report is scoped to its exact packaged inputs."""
from hashlib import sha256
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

if os.name != "posix":
    pytest.skip("Institutional media verification uses POSIX file descriptors", allow_module_level=True)

from scripts import check_institution_release as audit


def manifests():
    source = {"web/app/page.tsx": "a" * 64, "src/autograde/operations_web.py": "b" * 64,
              "README.md": "c" * 64, "web/README.md": "d" * 64}
    published = dict(source)
    for name, text in audit.builder.installation_guides().items():
        published[name] = sha256(text.encode()).hexdigest()
    for name in ("release/Autograde-Python-Lab.zip", "release/server-requirements.txt",
                 "release/school_autograde-0.1.0-py3-none-any.whl"):
        published[name] = "e" * 64
    return source, published


def test_packaged_readme_is_generated_and_must_be_checked():
    source, published = manifests()
    assert audit.compare_sources(source, published) == 4
    assert source["README.md"] == "c" * 64
    published["README.md"] = source["README.md"]
    with pytest.raises(ValueError):
        audit.compare_sources(source, published)


@pytest.mark.parametrize("fault", ["web", "python", "extra", "missing", "wrong_artifact", "absent_readme"])
def test_changed_checkout_or_undeclared_content_rejected(fault):
    source, published = manifests()
    if fault == "web":
        source["web/app/page.tsx"] = "0" * 64
    elif fault == "python":
        published["src/autograde/operations_web.py"] = "0" * 64
    elif fault == "extra":
        published["release/private.csv"] = "0" * 64
    elif fault == "missing":
        del published["web/app/page.tsx"]
    elif fault == "wrong_artifact":
        del published["release/Autograde-Python-Lab.zip"]
    else:
        del source["web/README.md"]
    with pytest.raises(ValueError):
        audit.compare_sources(source, published)


def test_audit_does_not_report_untrusted_text_or_sensitive_paths(tmp_path, monkeypatch):
    def damaged(*args, **kwargs):
        raise ValueError("sensitive contents")

    monkeypatch.setattr(audit.home, "build", damaged)
    with pytest.raises(audit.ReleaseError, match="시작 화면") as error:
        audit.verify(tmp_path, 58, compare=True, rebuild=True)
    assert "sensitive" not in str(error.value) and str(tmp_path) not in str(error.value)


def test_source_drift_counts_all_changes_but_only_identifies_known_modules():
    source, published = manifests()
    published["src/autograde/operations_web.py"] = "0" * 64
    for path in ("private/students.csv", "web/tests/../private.test.ts", "web/src/\nprivate.ts", "/tmp/secrets.py"):
        source[path], published[path] = "b" * 64, "f" * 64
    with pytest.raises(audit.SourceDrift) as caught, audit.stage("검사"):
        audit.compare_sources(source, published)
    assert caught.value.count == 5 and caught.value.modules == ("src/autograde/operations_web.py",)


def test_wrong_delivery_manifest_blocks_classroom_before_install(tmp_path, monkeypatch):
    board = audit.for_number(61)
    monkeypatch.setattr(audit.home, "build", lambda *a, **kw: {})
    root = tmp_path.resolve()
    folder = root / f"Autograde-Receipt-{board.version}" / "manifests" / "classroom"
    folder.mkdir(parents=True)
    (folder / "delivery.json").write_bytes(b"wrong")
    with pytest.raises(audit.ReleaseError, match="통합 설치 ZIP"):
        audit.verify(root, 61)


def test_institutional_rehearsal_on_verified_media():
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Optional release media")
    result = audit.verify(Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]), 61)
    assert result["server_review_pending"] == 43 and result["internal_media_verified"]
    assert result["classroom_archives_present"] == 1 and result["classroom_variants_reproduced"] == 0
    assert not result["signed"] and not result["production_approved"] and not result["redistribution_approved"]
    assert result["runtime"]["server_installers"] == 6 and not result["runtime"]["checkout_compared"]


@pytest.mark.parametrize("fault", ["report", "contents"])
def test_reassembly_must_match_every_folder_and_removes_scratch(tmp_path, monkeypatch, fault):
    board = SimpleNamespace(number=58, release=SimpleNamespace(UPDATE="update.zip"))
    media = tmp_path.resolve() / "original"
    media.mkdir()
    generated = []

    def assemble(original, root, **kwargs):
        generated.append(root)
        for kind in ("Guide", "Server", "Portal-Update", "Review", "Intake"):
            for base in (original, root):
                folder = audit.trial.folder(base, kind, 58)
                folder.mkdir(parents=True)
                content = "modified" if kind == "Guide" and base == root and fault == "contents" else "issued"
                (folder / "file").write_text(content)
        return {"expected": fault != "report"}

    monkeypatch.setattr(audit.trial, "assemble", assemble)
    with pytest.raises(ValueError, match="Reassembled"):
        audit.reproduce(media, board, {"expected": True})
    assert not generated[0].parent.exists()
    assert (audit.trial.folder(media, "Guide", 58) / "file").read_text() == "issued"


@pytest.mark.parametrize("number", [57, 58, 59, 60])
def test_actual_media_cannot_imply_approval(number):
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Requires original evaluation media")
    result = audit.verify(Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]), number)
    assert result["internal_media_verified"] and result["kits"] == (10 if number == 60 else 11)
    assert result["artifacts"] == 7 and result["archive_review_pending"] == 43
    assert result["runtime"]["python_modules"] == {57: 243, 58: 245, 59: 245, 60: 248}[number]
    assert result["runtime"]["checkout_compared"] is False and result["core_folders_reproduced"] == 0
    assert not any(result[key] for key in ("signed", "production_approved", "redistribution_approved"))
