"""Synthetic operator ZIPs. The verification command must never start a server."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import pack_portal_trial as pack
    from scripts.pack_portal_trial import operator_zip
    from scripts.portal_installer.prepare import ROOT, verified_server
finally:
    sys.path.pop(0)


def sample(edition, *, changed=False, extra=None):
    data = BytesIO()
    files = {"START-HERE.md": b"operator",
             "source/scripts/deploy/deploy.py": b"raise SystemExit(87)",
             "RELEASE.json": json.dumps({"trial": True, "production_approved": False,
                                          "google_client_available": edition == "google"}).encode()}
    files["SHA256SUMS"] = "".join(
        sha256(files[name]).hexdigest() + "  " + name + "\n" for name in sorted(files)).encode()
    if changed:
        files["START-HERE.md"] = b"new"
    with tarfile.open(fileobj=data, mode="w:gz") as archive:
        for name, raw in files.items():
            member = tarfile.TarInfo(f"{ROOT}/{name}")
            member.size = len(raw)
            archive.addfile(member, BytesIO(raw))
        if extra:
            archive.addfile(extra)
    return data.getvalue()


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_operator_zip_is_repeatable_checks_only_by_default_and_never_overwrites(tmp_path, edition):
    server = sample(edition)
    digest = sha256(server).hexdigest()
    package = tmp_path / "시험 설치본.zip"
    package.write_bytes(operator_zip(server, edition, digest))
    assert package.read_bytes() == operator_zip(server, edition, digest)
    with ZipFile(package) as zipped:
        assert zipped.namelist() == ["__main__.py", edition + ".tar.gz"]
    command = [sys.executable, "-ISB", package]
    subprocess.run(command, cwd=tmp_path, check=True)
    assert list(tmp_path.iterdir()) == [package]
    destination = tmp_path / "수업 준비"
    subprocess.run([*command, "--prepare", destination], cwd=tmp_path, check=True)
    guide = destination / ROOT / "START-HERE.md"
    assert guide.read_bytes() == b"operator"
    guide.write_bytes(b"preserve")
    assert subprocess.run([*command, "--prepare", destination], cwd=tmp_path).returncode == 2
    assert guide.read_bytes() == b"preserve"
    if sys.platform != "win32":
        alias = tmp_path / "alias"
        alias.symlink_to(destination, target_is_directory=True)
        assert subprocess.run([*command, "--prepare", alias / "other"], cwd=tmp_path).returncode == 2
        assert not (destination / "other").exists()


def test_mixed_edition_changed_payload_and_broken_inner_checksum_never_stage():
    data = sample("standard")
    pin = sha256(data).hexdigest()
    with pytest.raises(ValueError):
        operator_zip(data, "standard", "0" * 64)
    with pytest.raises(ValueError):
        operator_zip(data, "google", pin)
    bad = sample("standard", changed=True)
    with pytest.raises(ValueError):
        operator_zip(bad, "standard", sha256(bad).hexdigest())
    with pytest.raises(ValueError):
        verified_server(BytesIO(operator_zip(data, "standard", pin)), "standard", "0" * 64)


def test_start_page_lists_each_edition_once_with_the_private_option():
    records = {name: {"zip_sha256": sha256(name.encode()).hexdigest()} for name in ("google", "standard")}
    html = pack._start_page(records)
    assert html.count('name="purpose"') == 2 and html.count('name="edition"') == 2
    assert 'class="replacement"' in html and 'class="fresh"' in html
    assert 'install --for-restore' in html and '원래 ZIP' in html
    assert '"instructor_rubric_web_enabled": true' in html and "기본값은 꺼짐" in html
    for name, item in records.items():
        assert html.count(item["zip_sha256"]) == 1
        assert f'href="Autograde-Portal-{name}.zip"' in html
        assert "@" + name.upper() + "@" not in html
    records["google"]["zip_sha256"] = "missing"
    with pytest.raises(ValueError):
        pack._start_page(records)


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("fault", ["count", "manifest", "lock", "guide", "example", None])
def test_operator_verification_checks_generated_docs_while_preserving_the_old_inventory(
        tmp_path, monkeypatch, edition, fault):
    # The legacy gate already checks each server file and wheel. Simulate a
    # valid inner manifest so only the delivery-level checks are exercised.
    original = {name: "source" for name in pack.kit.installation_guides()}
    docs = {"START-HERE.md": b"approved",
            "source/docs/operations/rubric-workflow.md": b"private review",
            "source/config/deployment/institution-macos.example.json": b"{}"}
    manifest = b'{"README.md":"test"}'
    receipt = {"source_files": 1, "manifest_sha256": sha256(manifest).hexdigest(),
               "requirements_sha256": pack.review.REQUIREMENTS[edition]}

    def gate(layout, archive, label, expected):
        assert label == edition
        assert layout.GUIDES == pack.kit.CURRENT_GUIDES
        assert "rubric-workflow" in layout.GUIDES and "rubric-workflow" not in pack.kit.GUIDES
        assert expected == {k: sha256(v.encode()).hexdigest() for k, v in pack.kit.installation_guides().items()}
        return receipt

    def render(root, folder, *, with_google, source_names):
        assert with_google is (edition == "google") and set(source_names) == set(original)
        for name, text in docs.items():
            path = folder / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(text)

    monkeypatch.setattr(pack.review, "verify_archive", gate)
    monkeypatch.setattr(pack.kit, "instructions", render)
    path = tmp_path / "trial.tar.gz"
    if fault in ("count", "manifest", "lock"):
        receipt[{"count": "source_files", "manifest": "manifest_sha256", "lock": "requirements_sha256"}[fault]] = 0
    with tarfile.open(path, "w:gz") as tar:
        for name, raw in {**docs, "source/" + pack.kit.deploy.EXPORT_MANIFEST: manifest}.items():
            if (fault == "guide" and "rubric-workflow" in name) or (fault == "example" and "example.json" in name):
                raw = b"changed"
            entry = tarfile.TarInfo(ROOT + "/" + name)
            entry.size = len(raw)
            tar.addfile(entry, BytesIO(raw))
    if fault is None:
        assert pack._review_current(path, edition, original) == receipt
    else:
        with pytest.raises(ValueError):
            pack._review_current(path, edition, original)
    assert set(original.values()) == {"source"}


@pytest.mark.parametrize("name,kind", [("../outside", tarfile.REGTYPE), ("link", tarfile.SYMTYPE),
                                       ("link", tarfile.LNKTYPE), ("START-HERE.md", tarfile.REGTYPE)])
def test_unsafe_or_repeated_member_rejected_before_writing(name, kind):
    member = tarfile.TarInfo(f"{ROOT}/{name}")
    member.type = kind
    data = sample("standard", extra=member)
    with pytest.raises(ValueError):
        operator_zip(data, "standard", sha256(data).hexdigest())
