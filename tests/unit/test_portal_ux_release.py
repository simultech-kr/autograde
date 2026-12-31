"""R10.49.50 operator kit and the offline Ubuntu host admission checks.

All negative cases construct their own inputs. Never unpack or write into
the issued directories, start a guest, or open a network connection.
"""
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
from runpy import run_path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

from scripts import assemble_ux_delivery as delivery
from scripts.portal_update import lab_release, ux_release


vm = SimpleNamespace(**run_path(str(delivery.ROOT / "tests/isolated/classroom_vm/fast_update.py")))
KITS = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", delivery.ROOT.parent / "output")).resolve()
FOLDER = "Autograde-Portal-R10.49.50"
OPERATOR = FOLDER + "-Operator.zip"
OPERATOR_SHA = "2c5eb71ea88b62a63ad5d04d3d1acc092c3e4af8c46e207aacb3b582f1ac17f7"
UPDATE = "Autograde-Portal-Update-R10.49.50.zip"
UPDATE_SHA = "f6e795cee63a19c1d595705fac12c85cd6d88d383d9450210a18acaa38d3663c"
INSTALL = {"Autograde-Portal-standard.zip", "Autograde-Portal-google.zip"}
FILES = INSTALL | {UPDATE, "Autograde-Portal-Check.zip", "index.html", "START.html", "release.json", "SHA256SUMS"}
EDITIONS = ("standard", "google")


def digest(data):
    return sha256(data).hexdigest()


def assemble(source, dest):
    delivery.assemble(source, source / UPDATE, source / delivery.CHECK, dest)


@pytest.fixture(scope="module")
def issued():
    folder = KITS / FOLDER
    if "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ and not (folder.exists() or (KITS / OPERATOR).exists()):
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the parent of the issued .50 folder and operator ZIP")
    assert {path.name for path in folder.iterdir()} == FILES
    assert delivery.FOLDER == FOLDER and delivery.PINS[UPDATE] == UPDATE_SHA
    return folder


def test_rebuild_matches_all_issued_bytes_and_archive_permissions(issued, tmp_path):
    work = tmp_path.resolve()
    folder, operator = work / FOLDER, work / OPERATOR
    assemble(issued, folder)
    assert set(delivery.verified_files(folder)) == FILES
    for name in FILES:
        assert (folder / name).read_bytes() == (issued / name).read_bytes()
    assert delivery.archive(folder, operator) == OPERATOR_SHA
    assert digest(operator.read_bytes()) == OPERATOR_SHA
    assert operator.read_bytes() == (KITS / OPERATOR).read_bytes()
    with ZipFile(operator) as archive:
        assert archive.namelist() == [f"{FOLDER}/{name}" for name in sorted(FILES)]
        assert all(entry.external_attr >> 16 == 0o100600 for entry in archive.infolist())
        assert archive.testzip() is None


class OfflineLinks(HTMLParser):
    """The entry pages require only inline styles and links to local siblings."""

    def __init__(self):
        super().__init__()
        self.links = []
        self.policies = []

    def handle_starttag(self, tag, attrs):
        assert tag not in {"script", "link", "iframe", "form", "base", "object", "embed"}
        for key, value in attrs:
            assert not key.startswith("on")
            assert key not in {"src", "srcset", "xlink:href", "action", "formaction", "ping", "poster"}
            if key == "href":
                assert tag == "a"
                self.links.append(value)
        if tag == "meta":
            values = dict(attrs)
            kind = values.get("http-equiv", "").lower()
            assert kind != "refresh"
            if kind == "content-security-policy":
                self.policies.append({s.strip() for s in values["content"].split(";") if s.strip()})


def test_checked_pages_offer_only_local_downloads_and_no_external_resources():
    landing = delivery.landing().decode()
    start = (delivery.ROOT / "scripts/portal_installer/start.html").read_text(encoding="utf-8")
    for edition in EDITIONS:
        start = start.replace(f"@{edition.upper()}@", delivery.PINS[f"Autograde-Portal-{edition}.zip"])
    assert digest(start.encode()) == delivery.PINS["START.html"]
    assert "{{CHECKSUMS}}" not in landing and "R10.49.50" in landing
    for page, allowed in [(landing, {"START.html", UPDATE, delivery.CHECK, "SHA256SUMS"}), (start, INSTALL)]:
        parsed = OfflineLinks()
        parsed.feed(page)
        parsed.close()
        assert sorted(parsed.links) == sorted(allowed)
        assert parsed.policies == [{"default-src 'none'", "style-src 'unsafe-inline'", "form-action 'none'", "base-uri 'none'"}]
        assert not re.search(r"@import|url\s*\(", page, flags=re.I)
    for name in FILES:
        if name.endswith(".zip"):
            assert landing.count(f"{name}<code>{delivery.PINS[name]}</code>") == 1


@pytest.mark.parametrize("extra", ['<a href="https://outside.invalid/">외부</a>', '<img src="//outside.invalid/a">'])
def test_reject_source_template_injection_even_with_required_links_present(tmp_path, monkeypatch, extra):
    template = Path("scripts/portal_installer/ux.html")
    original = (delivery.ROOT / template).read_text(encoding="utf-8")
    work = tmp_path.resolve()
    (work / template).parent.mkdir(parents=True)
    (work / template).write_text(original + extra, encoding="utf-8")
    monkeypatch.setattr(delivery, "ROOT", work)
    with pytest.raises(ValueError):
        delivery.landing()


@pytest.fixture
def synthetic(tmp_path, monkeypatch):
    work = tmp_path.resolve()
    source = work / "input"
    source.mkdir()
    pins = {}
    for name in delivery.PINS:
        data = name.encode()
        (source / name).write_bytes(data)
        pins[name] = digest(data)
    monkeypatch.setattr(delivery, "PINS", pins)
    return source, work / FOLDER, work / OPERATOR


@pytest.mark.parametrize("name", [UPDATE, delivery.CHECK, *sorted(INSTALL), "START.html", "release.json"])
def test_assembly_does_not_publish_partial_folder(synthetic, name):
    source, folder, _ = synthetic
    (source / name).write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        assemble(source, folder)
    assert not folder.exists()


@pytest.mark.parametrize("name", ["index.html", "release.json", "SHA256SUMS", "extra.txt", UPDATE, "missing"])
def test_archive_rechecks_inputs_before_publication(synthetic, name):
    source, folder, target = synthetic
    assemble(source, folder)
    if name == "missing":
        (folder / delivery.CHECK).unlink()
    elif name == "index.html":
        page = folder / name
        page.write_bytes(page.read_bytes() + b'<a href="https://outside.invalid/">extra</a>')
    else:
        (folder / name).write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        delivery.archive(folder, target)
    assert not target.exists()


def test_nested_target_and_competing_publisher_leave_outputs_untouched(synthetic, monkeypatch):
    source, folder, target = synthetic
    assemble(source, folder)
    with pytest.raises(ValueError):
        assemble(source, folder)
    with pytest.raises(ValueError):
        delivery.archive(folder, folder / target.name)

    def competing_writer(staged, destination):
        assert destination == target and not target.exists()
        with ZipFile(staged) as bundle:
            assert bundle.testzip() is None
        destination.write_bytes(b"reserved")
        raise FileExistsError

    with monkeypatch.context() as patch:
        patch.setattr(delivery.os, "link", competing_writer)
        with pytest.raises(FileExistsError):
            delivery.archive(folder, target)
    with pytest.raises(ValueError):
        delivery.archive(folder, target)
    assert target.read_bytes() == b"reserved"
    assert {item.name for item in target.parent.iterdir()} == {source.name, folder.name, target.name}


def expected():
    return {edition: dict(before=lab_release.ARCHIVES[edition], after=ux_release.ARCHIVES[edition],
                          transition="portal-r10.49.49-r10.49.50",
                          classroom_sha256="d85c2428565e24711929ecd9c06daa2e9105f15263acd49167c2ab16ee0b7efe",
                          maintenance_sha256="510165784e8baf355ae84647f3c812fce6021fcf5459cbc946a9657db5867ddd")
            for edition in EDITIONS}


def test_host_binds_both_editions_to_only_the_reviewed_upgrade(issued):
    name = issued / UPDATE
    data, receipts = vm.portal_upgrade(name, UPDATE_SHA, portal50=True)
    assert digest(data) == UPDATE_SHA
    assert receipts == expected()
    with pytest.raises(ValueError, match="archive mismatch"):
        vm.portal_upgrade(name, UPDATE_SHA, portal49=True)


@pytest.mark.parametrize("wrong", EDITIONS)
def test_host_rejects_mixed_release_even_if_the_supplied_outer_digest_matches(tmp_path, monkeypatch, wrong):
    path = tmp_path / "test.zip"
    servers = {edition: b"50-" + edition.encode() for edition in EDITIONS}
    monkeypatch.setattr(ux_release, "ARCHIVES", {name: digest(data) for name, data in servers.items()})
    with ZipFile(path, "x") as archive:
        for tool in ("classroom.py", "maintain.py"):
            archive.writestr(tool, b"sample")
        for name, data in servers.items():
            archive.writestr(f"server/{name}.tar.gz", b"49-" + name.encode() if name == wrong else data)
    with pytest.raises(ValueError, match=f"archive mismatch for {wrong}"):
        vm.portal_upgrade(path, digest(path.read_bytes()), portal50=True)


def test_ambiguous_vm_selection_fails_before_unpacking(tmp_path):
    path = tmp_path / "test.zip"
    path.write_bytes(b"not a ZIP")
    for options in ({"portal48": True}, {"portal49": True}, {"portal48": True, "portal49": True}):
        with pytest.raises(ValueError, match="Choose one"):
            vm.portal_upgrade(path, UPDATE_SHA, portal50=True, **options)
    with pytest.raises(ValueError, match="R10.49.50"):
        vm.portal_upgrade(path, "invalid", portal50=True)
    with pytest.raises(ValueError, match="hash mismatch"):
        vm.portal_upgrade(path, UPDATE_SHA, portal50=True)
    target = tmp_path / "input.tar"
    for previous, options in [(tmp_path, {}), (path, {"upgrade_sha": UPDATE_SHA}),
                              (tmp_path, {"before47": tmp_path, "upgrade_sha": UPDATE_SHA}),
                              (tmp_path, {"before48": tmp_path, "upgrade_sha": UPDATE_SHA})]:
        with pytest.raises(ValueError, match="portal50-upgrade"):
            vm.inputs(target, tmp_path, path, before49=previous, **options)
        assert not target.exists()
    with pytest.raises(ValueError, match="fresh portal"):
        vm.inputs(target, tmp_path, path, portal={}, before49=tmp_path, upgrade_sha=UPDATE_SHA)
    assert not target.exists()


@pytest.mark.parametrize("missing", ["grade_filters_retained", "source_parent_verified",
                                    "student_return_served", "existing_proxy_preserved", "wrong-transition"])
def test_host_declines_incomplete_guest_receipt_even_with_valid_checksums(tmp_path, missing):
    # Synthetic negative input only, never publish this as an Ubuntu run.
    report = dict(expected()["standard"], edition="standard", platform="linux", guided=True, ok=True,
                  post_submission_backup_receipts=3, production_approved=False, clean_stops=3,
                  prior_grades=[60, 100], resubmission=60, previous_best=100, submission_sources_verified=3,
                  instructor_semester_csv_preserved=True, student_private_source_restored=True,
                  private_material_and_history_verified=True, content_commit_preserved=True,
                  navigation=dict(catalog_served=True, readiness_restricted=True, same_course_menu=True,
                                  next_pages_verified=2, grade_filters_retained=True, source_parent_verified=True,
                                  student_return_served=True, existing_proxy_preserved=True))
    if missing == "wrong-transition":
        report["transition"] = lab_release.TRANSITION
    else:
        del report["navigation"][missing]
    raw = json.dumps(report).encode()
    (tmp_path / "guest.log").write_text(
        f"Ubuntu 24.04\n[VM] trial result 0\nFINISHED\nSTOP\n{digest(raw)}  standard.json\n", encoding="utf-8")
    with (tmp_path / "report.raw").open("wb") as log:
        log.seek(1 << 20)
        log.write(raw)
    error = "Incomplete portal upgrade" if missing == "wrong-transition" else "Incomplete .50 return"
    with pytest.raises(ValueError, match=error):
        vm.collect(tmp_path, upgrade_sha=UPDATE_SHA, expected=expected())
    assert not (tmp_path / "standard.json").exists() and not (tmp_path / "vm.txt").exists()
