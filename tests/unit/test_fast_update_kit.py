"""Packaged operator workflow. No real server, classroom or credentials in these tests."""
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import shutil
from types import SimpleNamespace
import zipfile

import pytest

from scripts import build_fast_update as pack
from scripts import build_portal_update
from scripts.fast_update import preservation as policy


@pytest.fixture(params=[pack, build_portal_update, build_portal_update.PORTAL_48, build_portal_update.PORTAL_49],
                ids=["grader-46", "portal-47", "portal-48", "portal-49"])
def operator(tmp_path, request):
    folder = tmp_path / "unpacked"
    request.param.install_tool(folder)
    return SimpleNamespace(**runpy.run_path(str(folder / "classroom.py")))


def sample():
    return {**{key: 2 for key in policy.COUNTS}, **{f"{k}_history_compared": True for k in policy.HISTORIES},
            "closure_history_source": "installation", "external_digest_checked": True}


@pytest.mark.parametrize("key", tuple(sample()))
def test_partial_receipt_is_not_a_comparison(key, operator):
    item = sample()
    item.pop(key)
    with pytest.raises(ValueError):
        operator.preservation(item)
    for bad in (None, -1, "true", 0.1, True if key in policy.COUNTS else 1, 2**53):
        item[key] = bad
        with pytest.raises(ValueError):
            operator.preservation(item)


def _record(op, folder):
    folder.mkdir(mode=0o700)
    pin = lambda data: sha256(data).hexdigest()
    item = dict(edition="standard", installed_version=op.PREVIOUS, current_release="before",
                target_release="now", snapshot_id="20261201T010203Z-abcdef123456", sha256=pin(b"archive"),
                closure_sha256=pin(b"ledger"), schema="autograde.classroom-update.v1", preservation=sample())
    archive = folder / ("autograde-backup-" + item["snapshot_id"] + ".tar.gz")
    archive.write_bytes(b"archive")
    (folder / "closure-history.json").write_bytes(b"ledger")
    return item, archive


def _command_result(op, item):
    return dict(status="upgraded", edition=item["edition"], installed_version=op.CURRENT,
                inspected_version=op.PREVIOUS, reviewed_transition=op.TRANSITION,
                snapshot_id=item["snapshot_id"], current_release=item["current_release"],
                target_release=item["target_release"], started=False, data_restored=False, migration_required=False,
                portal_assets_verified=True, backup_checks=2, preservation=sample(),
                schema_verification=dict(verified=True, from_schema=28, to_schema=28, data_changed=False))


@pytest.mark.parametrize("issue", ["bad-plan", "edited", "history", "archive", "linked", "outside", "overbroad",
                                    "other-class", "incomplete", "already-running", "late-change", "bad-switch",
                                    "after", "other-edition", "altered", "repeat", "none"])
def test_handoff_requires_matching_input_switch_and_final_rehearsal(tmp_path, operator, monkeypatch, issue):
    op = operator
    vault, root = tmp_path / "보호 폴더", tmp_path / "기관"
    root.mkdir(mode=0o700)
    item, archive = _record(op, vault)
    if issue == "outside":
        item["snapshot_id"] = "../other"
    result = _command_result(op, item)
    if issue == "incomplete":
        result["preservation"]["submission_history_compared"] = False
    if issue == "already-running":
        result["started"] = True
    if issue == "bad-switch":
        result["backup_checks"] = 1
    if issue == "altered":
        result["schema_verification"]["data_changed"] = 0
    if issue == "late-change":
        result["preservation"]["assignments"] += 1
    pin = op.write(vault / "plan.json", op.encode(item))
    if issue == "bad-plan":
        pin = "a" * 64
    if issue == "edited":
        (vault / "plan.json").write_text("{}")
    if issue == "history":
        (vault / "closure-history.json").write_bytes(b"another")
    if issue == "archive":
        archive.write_bytes(b"not verified")
    if issue == "linked":
        archive.rename(tmp_path / "outside")
        archive.symlink_to(tmp_path / "outside")
    if issue == "overbroad":
        vault.chmod(0o755)
    page = vault / "handoff.html"
    if issue == "repeat":
        page.write_text("preserve")
    called = []
    def probe(where, version):
        assert where == root
        before = version == op.PREVIOUS
        return dict(edition="google" if issue == "other-edition" and not before else "standard",
                    target_release="now", installed_version=version,
                    current_release="foreign" if issue == "other-class" else ("before" if before else "now"))

    def swap(*args):
        called.append(args)
        return result

    def comparison(where, path, data):
        assert where == root and path == archive and data == item
        return dict(sample(), assignments=3) if issue == "after" and called else sample()

    for name, func in [("plan", probe), ("maintain", swap), ("rehearsal", comparison)]:
        monkeypatch.setitem(op.apply.__globals__, name, func)

    args = SimpleNamespace(root=root, vault=vault, action="apply", plan_sha256=pin)
    if issue == "none":
        assert op.main(args)["class_reopened"] is False
        text = page.read_text()
        assert "표준판" in text and "제출 접수</dt><dd>2</dd>" in text and len(called) == 1
        assert not any(x in text for x in ("__", str(root), item["snapshot_id"], pin, "<script"))
        return
    with pytest.raises(op.Stop):
        op.main(args)
    if issue == "repeat":
        assert page.read_text() == "preserve"
    else:
        assert not page.exists()
    assert bool(called) == (issue in ("incomplete", "already-running", "bad-switch", "late-change",
                                      "after", "other-edition", "altered"))


def test_readiness_does_not_accept_partial_rehearsal(operator, monkeypatch):
    op = operator
    item = dict(snapshot_id="id", sha256="a" * 64)
    valid = dict(offline_checks_passed=True, snapshot_id="id", restored=False, services_started=False,
                 access_review_required=False, access_review_confirmed=False, checks=sample())
    for key in valid:
        result = {**valid, key: not valid[key]}
        monkeypatch.setitem(op.rehearsal.__globals__, "operations", lambda *_: result)
        with pytest.raises((ValueError, op.Stop)):
            op.rehearsal(Path("/unused"), None, item)


@pytest.mark.parametrize("issue", ["root", "bundle", "parent", "symlink", "existing", "cli"])
def test_vault_safety_checks_precede_backup(tmp_path, operator, issue):
    op = operator
    root = tmp_path / "server"
    root.mkdir(mode=0o700)
    alias = tmp_path / "link"
    alias.symlink_to(tmp_path)
    vault = {"root": root / "vault", "bundle": op.BUNDLE / "vault", "parent": tmp_path / "..",
             "existing": alias, "symlink": alias / "other"}.get(issue, tmp_path / "unused")
    if issue == "cli":
        (op.BUNDLE / "maintain.py").write_text("")
    with pytest.raises(op.Stop):
        op.main(SimpleNamespace(action="prepare", root=root, vault=vault, plan_sha256=None))


def test_zip_matches_both_issued_servers_and_no_private_files(tmp_path):
    out = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", pack.ROOT.parent / "output"))
    server = out / "Autograde-Python-Institution-R10.49.46/server"
    if not server.exists():
        pytest.skip("Requires the unmodified R10.49.46 archives")
    paths = [tmp_path / f"copy-{i}.zip" for i in range(2)]
    a, b = [pack.build(server, p) for p in paths]
    assert a == b == sha256(paths[0].read_bytes()).hexdigest()
    assert a == "fff68ba17f12cb91e7cd06648c288f364db5ed63d628f57bd33bbaa9311f2157"
    with zipfile.ZipFile(paths[0]) as z:
        assert len(z.infolist()) == 12
        assert all(entry.external_attr >> 16 == 0o100600 for entry in z.infolist())
        sums = {name: digest for digest, name in (l.split("  ") for l in z.read("SHA256SUMS").decode().splitlines())}
        assert set(sums) == set(z.namelist()) - {"SHA256SUMS"}
        assert all(sha256(z.read(name)).hexdigest() == digest for name, digest in sums.items())
        assert all(sums["server/" + ed + ".tar.gz"] == pin for ed, pin in pack.ARCHIVES.items())
        assert {"START.html", "README.md", "classroom.py", "maintain.py"} <= sums.keys()
    with pytest.raises(ValueError):
        pack.build(server, paths[0])
    copy = tmp_path / "bad"
    copy.mkdir()
    shutil.copyfile(server / "standard.tar.gz", copy / "standard.tar.gz")
    shutil.copyfile(server / "standard.tar.gz", copy / "google.tar.gz")
    with pytest.raises(ValueError):
        pack.build(copy, tmp_path / "bad.zip")
    assert not (tmp_path / "bad.zip").exists()
