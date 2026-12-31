"""Offline receiving evidence must preserve both upstream identities and the full review scope."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("Publishing runs on macOS or Ubuntu", allow_module_level=True)

from scripts.portal_intake import notices


MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", Path(__file__).resolve().parents[3] / "output")).resolve()
SERVERS = MEDIA / "Autograde-Server-R10.49.52"
UPDATE = MEDIA / "Autograde-Portal-Update-R10.49.52/Autograde-Portal-Update-R10.49.52.zip"


def test_originals_are_unchanged_and_six_profiles_match_updater():
    if not (SERVERS.is_dir() and UPDATE.is_file()) and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Supply the .52 combined installers and updater in AUTOGRADE_SOURCE_TEST_KITS")
    payload = notices.build(SERVERS, UPDATE)
    assert payload == notices.build(SERVERS, UPDATE)
    with ZipFile(UPDATE) as kit, ZipFile(BytesIO(payload)) as evidence:
        result = json.loads(evidence.read("index.json"))
        assert result["release"] == "R10.49.52" and result["trial"] is True
        for key in ("production_approved", "redistribution_approved", "signed", "license_review_complete", "full_sbom"):
            assert result[key] is False
        assert result["update_sha256"] == sha256(UPDATE.read_bytes()).hexdigest()
        assert "packages.zip" in evidence.read("README.md").decode()
        names, cases = ["index.json", "README.md"], []
        assert len(result["profiles"]) == 6
        for row in result["profiles"]:
            edition, target = row["profile"].split("/")
            path = SERVERS / f"Autograde-Server-R10.49.52-{edition}-{target}.zip"
            assert path.name == row["installer"] and sha256(path.read_bytes()).hexdigest() == row["installer_sha256"]
            with ZipFile(path) as original:
                raw = original.read(f"Autograde-Compact-{edition}-{target}.zip")
                with ZipFile(BytesIO(raw)) as compact:
                    server = kit.read(f"server/{edition}.tar.gz")
                    assert server == compact.read("server.tar.gz")
                    assert row["server_sha256"] == sha256(server).hexdigest()
                    assert row["packages_sha256"] == sha256(compact.read("packages.zip")).hexdigest()
                    for name in ("review.json", "NOTICES.txt"):
                        recorded = f"notices/{edition}/{target}/{name}"
                        names.append(recorded)
                        body = evidence.read(recorded)
                        assert body == compact.read(name) == original.read(name)
                        assert row["files"][recorded] == sha256(body).hexdigest()
                review = json.loads(original.read("review.json"))
                assert row["notice_count"] == review["notice_count"]
                ids = {r["id"] for r in review["rows"]}
                assert row["review_ids"] == sorted(ids)
                cases.append(ids)
        assert len(names) == len(set(names)) == 14 and sorted(names) == evidence.namelist()
        assert all(item.external_attr >> 16 == 0o100600 for item in evidence.infolist())
        assert result["review_ids"] == sorted(set.union(*cases)) and len(result["review_ids"]) == 43
        assert result["common_ids"] == sorted(set.intersection(*cases)) and len(result["common_ids"]) == 29


@pytest.mark.parametrize("fault", ["extra", "missing", "symlink", "hardlink", "changed-index",
                                    "wrong-zip", "wrong-name", "linked-update", "changed-sums"])
def test_unknown_or_unsafe_sources_fail_before_unpacking(tmp_path, fault, monkeypatch):
    root = tmp_path.resolve()
    media = root / "server"
    media.mkdir()
    names = [r.split("  ")[1] for r in notices.INDEX.read_text().splitlines() if r.endswith(".zip")]
    for name in names:
        (media / name).write_bytes(b"dummy")
    update = root / notices.UPDATE
    update.write_bytes(b"dummy")
    fake = root / "other"
    fake.write_bytes(b"x")
    first = media / names[0]
    if fault in ("missing", "symlink", "hardlink"):
        first.unlink()
        if fault == "symlink":
            first.symlink_to(fake)
        elif fault == "hardlink":
            first.hardlink_to(fake)
    elif fault == "extra":
        (media / "other.zip").write_bytes(b"x")
    elif fault == "changed-index":
        monkeypatch.setattr(notices, "INDEX", fake)
    elif fault == "changed-sums":
        (media / "SHA256SUMS").write_bytes(b"x")
    elif fault == "wrong-name":
        update = fake
    elif fault == "linked-update":
        update.unlink()
        update.symlink_to(fake)
    with pytest.raises(ValueError) as exc:
        notices.build(media, update)
    if fault == "wrong-zip":
        assert notices.UPDATE in str(exc.value)
    else:
        assert notices.UPDATE not in str(exc.value)


def test_resolving_installer_bytes_does_not_trust_a_changed_file_or_link(tmp_path):
    root = tmp_path.resolve()
    source = root / "installer.zip"
    source.write_bytes(b"abc")
    pin = sha256(b"abc").hexdigest()
    assert notices._checked(source, pin, 3) == b"abc"
    with pytest.raises(ValueError, match="크기"):
        notices._checked(source, pin, 2)
    source.write_bytes(b"abd")
    with pytest.raises(ValueError, match="지문"):
        notices._checked(source, pin, 3)
    source.write_bytes(b"abc")
    link = root / "alias"
    link.symlink_to(source)
    with pytest.raises(ValueError):
        notices._checked(link, pin, 3)
