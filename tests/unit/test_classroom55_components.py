import json
import os
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock

import pytest

from scripts import check_classroom55_components as check
from scripts.delivery_signature.verify import _stamp
from scripts.institution_receiving.receive import _directory


@pytest.mark.parametrize("number", [55, 56, 57])
def test_wrong_outer_list_stops_before_reading_any_components(tmp_path, monkeypatch, number):
    build = Mock(return_value={"sums_sha256": "b" * 64})
    monkeypatch.setattr(check.kits, "build", build)
    with pytest.raises(ValueError, match="목록"):
        check.examine(tmp_path, tmp_path, "a" * 64, number=number)
    build.assert_called_once_with(tmp_path, tmp_path, with_update=True, check=True, number=number)


def test_cache_never_substitutes_for_each_copy():
    f = Mock()
    f.read.return_value = b"changed"
    with pytest.raises(ValueError, match="채점기"):
        check._grader(f, "arm64", {"arm64": {}})


@pytest.mark.parametrize(
    "changed",
    [
        {"full_sbom": True},
        {"signed": True},
        {"redistribution_approved": True},
        {"production_approved": True},
        {"license_review_complete": True},
        {"profile": "google/macos-arm64"},
        {"rows": []},
        {"rows": [{"id": "x"}, {"id": "x"}]},
    ],
)
def test_server_profile_and_review_cannot_be_overstated(changed):
    f = Mock()
    profile = "standard/ubuntu-amd64"
    report = {
        "release": check.kits.VERSION,
        "profile": profile,
        "rows": [{"id": "item"}],
        "signed": False,
        "full_sbom": False,
        "license_review_complete": False,
        "production_approved": False,
        "redistribution_approved": False,
    }
    f.read.return_value = json.dumps(report)
    assert check._server(f, profile) == ["item"]
    f.read.return_value = json.dumps({**report, **changed})
    with pytest.raises(ValueError, match="서버"):
        check._server(f, profile)


def test_recorded_installation_components_match_catalog_and_both_images():
    root = Path(__file__).resolve().parents[2] / "docs/testing/assets/classroom55"
    report = json.loads((root / "components.json").read_bytes())
    build = json.loads((root / "compared.json").read_bytes())
    assert report["sums_sha256"] == build["sums_sha256"]
    assert not any(
        report[k]
        for k in (
            "full_sbom",
            "signed",
            "production_approved",
            "license_review_complete",
            "redistribution_approved",
        )
    )
    assert len(report["packages"]) == 6
    assert len({r for p in report["packages"].values() for r in p["review_ids"]}) == 43
    for name, facts in report["packages"].items():
        expected = build["files"][name]
        assert facts["zip_sha256"] == expected["sha256"]
        assert facts["source_server_sha256"] == expected["source"]
        image = report["graders"][facts["grader_cpu"]]
        assert (
            len(facts["files"]) == 18
            and facts["files"][image["path"]] == expected["grader"] == image["sha256"]
        )
        assert len(image["notices"]) == image["notice_count"] == 124
        assert len(image["debian_packages"]) == image["debian_package_count"] == 105
        assert len(image["pip_vendored"]) == image["pip_vendored_count"] == 18


@contextmanager
def verified_test_copies(tmp_path, files):
    """Keep failed checks intact. Remove only the exact test-created leaves."""
    folder = tmp_path.resolve() / "kits"
    names = set(files) | {"START.html", "manifest.json", "SHA256SUMS"}
    identity = _directory(folder, names)
    yield
    if _directory(folder, names) != identity or set(os.listdir(folder)) != names:
        raise ValueError("Installer changed during verification")
    for name in sorted(names):
        if _stamp((folder / name).lstat()) != identity[1][name]:
            raise ValueError("Installer changed after verification")
        (folder / name).unlink()
    folder.rmdir()


@pytest.mark.parametrize("reason", ["failure", "updated", "added", "replaced"])
def test_keep_diagnostic_copies_when_check_or_files_change(tmp_path, reason):
    folder = tmp_path.resolve() / "kits"
    folder.mkdir()
    for name in ("START.html", "manifest.json", "SHA256SUMS", "trial.zip"):
        (folder / name).write_bytes(b"original")
    with pytest.raises(ValueError):
        with verified_test_copies(tmp_path, ["trial.zip"]):
            if reason == "failure":
                raise ValueError("failed")
            if reason == "updated":
                (folder / "trial.zip").write_bytes(b"updated")
            if reason == "added":
                (folder / ".keep").touch()
            if reason == "replaced":
                (folder / "trial.zip").rename(tmp_path / "old")
                (folder / "trial.zip").write_bytes(b"original")
    assert (folder / "trial.zip").exists() and (folder / "SHA256SUMS").exists()


@pytest.mark.skipif(
    not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"),
    reason="needs reviewed .55 source packages",
)
def test_rebuilds_oci_inventories_without_docker(tmp_path):
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"])
    folder = tmp_path.resolve() / "kits"
    root = Path(__file__).resolve().parents[2] / "docs/testing/assets/classroom55"
    expected = json.loads((root / "components.json").read_bytes())
    built = check.kits.build(media, folder, with_update=True)
    with verified_test_copies(tmp_path, built["files"]):
        assert check.examine(media, folder, expected["sums_sha256"]) == expected
    assert not folder.exists()
