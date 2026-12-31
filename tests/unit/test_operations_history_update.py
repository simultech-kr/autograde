"""Check the sealed history updater against actual offline kits and disposable SQLite switches."""
import ast
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("The offline institution updater uses POSIX locks.", allow_module_level=True)

from scripts import build_operations_history_update as kit, build_portal_candidate, build_progress_update
from scripts.portal_installer.prepare import prepare, verified_server
import test_fast_update_recovery as recovery
import test_ops_transaction_recovery as transactions
import test_progress_update as switches
import test_readiness_update as previous_tests
from test_gradebook_update import school as school
from test_progress_update import populated as populated

CANDIDATES = {
    1: "8ace802cfd512ea53d153d081f3be16247d383f07d5c834dafd883bf7a792b2e",
    2: "d2d3d5ba48976f3e5da6998492efbe04291576ce3902dec3edf6d5e427296c3f",
}
DECLARATIONS = "910248bc45a934474325ab6fde86ede2d2d607aa46639d0b0fff0f4bf99e6262"


@pytest.fixture(scope="module")
def contents():
    return kit.files()


@pytest.fixture
def distribution(monkeypatch, contents):
    monkeypatch.setattr(build_progress_update, "package", lambda pair: {kit.release: contents[kit.NAME]}[pair])
    return switches.Distribution(kit.release)


def test_package_uses_only_our_transition_and_reuses_the_sealed_switcher(contents):
    old, new = kit.previous.release, kit.release
    assert new.COMMITS[1] == old.COMMITS[2]
    assert new.COMMITS[2][:12] == "3405e7cc80d5"
    for fingerprint, (edition, version) in old.RELEASES.items():
        assert new.RELEASES.get(fingerprint) == ((edition, 1) if version == 2 else None)
    assert set(contents) == {"START.html", "Mac.html", "SHA256SUMS", kit.NAME}
    assert contents["SHA256SUMS"] == "".join(
        f"{kit.digest(contents[k])}  {k}\n" for k in sorted(contents) if k != "SHA256SUMS").encode()
    assert kit.digest(contents[kit.NAME]) == kit.PIN
    with ZipFile(BytesIO(contents[kit.NAME])) as updated, ZipFile(BytesIO(kit.previous.package())) as before:
        assert updated.namelist() == before.namelist()
        assert updated.read("progress_release.py") == Path(new.__file__).read_bytes()
        for name in updated.namelist():
            if name not in ("__main__.py", "operator_checks.py", "assisted_diagnostics.py",
                            "engine/upgrade_release.py", "engine/upgrade_web.py", "progress_release.py"):
                assert updated.read(name) == before.read(name)
            assert old.COMMITS[1][:12].encode() not in updated.read(name)
    for name in ("START.html", "Mac.html"):
        page = contents[name].decode()
        for text in (kit.PIN, kit.NAME, kit.FOLDER, new.COMMITS[1][:12], new.COMMITS[2][:12],
                     new.INSTALLERS["standard", 2], new.INSTALLERS["google", 2], "점검 이력 저장 (TXT)",
                     "보고서 미저장", "코드 미제출", "갱신 전 백업은 재사용하지 마세요"):
            assert text in page
        assert old.COMMITS[1][:12] not in page and kit.previous.PIN not in page


@pytest.mark.parametrize("field", ["COMMITS", "PAYLOADS", "RELEASES", "EXAMPLES", "INSTALLERS", "ARCHIVES"])
def test_missing_or_edited_pins_cannot_silently_change_the_tool(monkeypatch, field):
    values = getattr(kit.release, field)
    first = next(iter(values))
    if field == "ARCHIVES":
        # The nested-server map lives only in progress_release.py, which the
        # builder seals from disk. Exercise that input without changing the file.
        original = kit._read

        def changed(path, limit):
            data = original(path, limit)
            if path == Path(kit.release.__file__):
                return data.replace(values[first].encode(), b"0" * 64)
            return data

        monkeypatch.setattr(kit, "_read", changed)
    else:
        monkeypatch.setitem(values, first, ("google", 2) if field == "RELEASES" else "0" * 64)
    with pytest.raises(ValueError):
        kit.package()


def test_sealed_packaging_and_recheck_never_overwrite(tmp_path, contents):
    folder = tmp_path.resolve() / kit.FOLDER
    kit.build(folder)
    digest, name = kit.pack(folder)
    assert kit.pack(folder, check=True) == (digest, name)
    archive = folder.parent / name
    assert sha256(archive.read_bytes()).hexdigest() == digest
    with ZipFile(archive) as zipped:
        assert zipped.namelist() == sorted(f"{kit.FOLDER}/{k}" for k in contents)
        for key, value in contents.items():
            assert zipped.read(f"{kit.FOLDER}/{key}") == value
    for method in (kit.build, kit.pack):
        with pytest.raises((ValueError, OSError)):
            method(folder)
    assert kit.pack(folder, check=True) == (digest, name)
    archive.write_bytes(b"older tool")
    with pytest.raises(ValueError):
        kit.pack(folder, check=True)
    assert archive.read_bytes() == b"older tool"
    archive.unlink()
    (folder / "Mac.html").write_bytes(kit.previous.files()["Mac.html"])
    with pytest.raises(ValueError):
        kit.pack(folder)
    assert not archive.exists()


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    base = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    output = Path(base or Path(__file__).resolve().parents[3] / "output").resolve()
    tmp = tmp_path_factory.mktemp("history_kits").resolve()
    roots = {}
    for version, revision in kit.release.COMMITS.items():
        folder = output / ("Autograde-Portal-Review-" + revision[:12]) / "candidate"
        if not base and not folder.exists():
            pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the two retained candidate folders' parent.")
        pins = build_portal_candidate.verify(folder, CANDIDATES[version])
        metadata = json.loads((folder / "portal/release.json").read_bytes())
        assert metadata["source_commit"] == revision and metadata["trial"] and not metadata["production_approved"]
        for edition in ("standard", "google"):
            row = metadata["editions"][edition]
            raw = (folder / "portal" / row["file"]).read_bytes()
            key = edition, version
            assert sha256(raw).hexdigest() == row["zip_sha256"] == kit.release.INSTALLERS[key]
            source = kit.previous.release if version == 1 else kit.release
            assert row["server_sha256"] == source.ARCHIVES[edition]
            files = verified_server(BytesIO(raw), edition, row["server_sha256"])
            roots[key] = prepare(files, tmp / f"{edition}-{version}").parent / "source"
        assert build_portal_candidate.verify(folder, CANDIDATES[version]) == pins
    return roots


def _functions(file):
    return {node.name: ast.dump(node) for node in ast.parse(file.read_bytes()).body if isinstance(node, ast.FunctionDef)}


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_each_real_pair_preserves_format_and_rejects_mixing(media, distribution, edition, other,
                                                           tmp_path, monkeypatch):
    folder = tmp_path.resolve() / "tool"
    distribution.install_tool(folder)
    launcher, _, policy = recovery._load(folder, monkeypatch)
    core = policy.core
    for version in (1, 2):
        key = edition, version
        root = media[key]
        manifest = json.loads((root / ".autograde-source-manifest.json").read_bytes())
        assert launcher["identify"](manifest) == kit.release.RELEASES[core._fingerprint(manifest)] == key
        payload = core._inspect(root)
        assert core._fingerprint(payload) == kit.release.PAYLOADS[key]
        assert core._fingerprint({k: payload[k] for k in core._DECLARATIONS}) == DECLARATIONS
        examples = {f.relative_to(root).as_posix(): kit.digest(f.read_bytes())
                    for sub in ("config/deployment", "docs/operations")
                    for f in (root / sub).rglob("*") if f.is_file() and f.relative_to(root).as_posix() not in manifest}
        assert core._fingerprint(examples) == kit.release.EXAMPLES[key]
    # The report query changed. Verify that initialization and every persistence function stayed identical.
    before, after = (_functions(media[edition, v] / "src/autograde/lab_reports.py") for v in (1, 2))
    assert before.keys() == after.keys()
    assert {k for k in before if before[k] != after[k]} == {"list_reports"}
    for action in ("upgrade-plan", "upgrade", "rollback-plan", "rollback"):
        undo = action.startswith("rollback")
        start, end = (2, 1) if undo else (1, 2)
        current, target = media[edition, start], media[edition, end]
        report = policy.check_compatibility(current, target, action)
        assert report["reviewed_transition"] == (kit.release.REVERSE if undo else kit.release.TRANSITION)
        assert report["platform_schema"] == report["source_platform_schema"] == 28
        assert report["edition"] == edition and report["migration_required"] is False
        assert report["storage_sha256"] == kit.release.PAYLOADS[edition, start]
        assert report["target_sha256"] == kit.release.PAYLOADS[edition, end]
        with pytest.raises(ValueError):
            policy.check_compatibility(current, media[other, end], action)
        with pytest.raises(ValueError):
            policy.check_compatibility(target, current, action)


@pytest.mark.parametrize("path", ["src/autograde/operations_history.py", "docs/operations/institution-operations.md",
                                  "config/deployment/institution-ubuntu.example.json"])
def test_changed_real_source_or_guide_blocks_plan(media, distribution, tmp_path, monkeypatch, path):
    folder = tmp_path.resolve() / "tool"
    distribution.install_tool(folder)
    _, _, policy = recovery._load(folder, monkeypatch)
    old, new = media["standard", 1], media["standard", 2]
    target = new / path
    original = target.read_bytes()
    try:
        target.write_bytes(original + b"\n")
        with pytest.raises(ValueError):
            policy.check_compatibility(old, new, "upgrade-plan")
    finally:
        target.write_bytes(original)


@pytest.mark.parametrize("before", [True, False])
def test_draft_survives_upgrade_and_rollback(school, before):
    previous_tests.test_pending_restoration_preserved_across_rollback_and_reupgrade(school, before)


@pytest.mark.parametrize("action,step", [(op, step) for op in ("upgrade", "rollback")
                                         for step in transactions._STEPS] + [("rollback", "place-.venv")])
def test_interrupted_switch_preserves_draft_and_all_student_records(school, action, step):
    previous_tests.test_interrupted_switch_preserves_draft_and_all_student_records(school, action, step)


@pytest.mark.parametrize("failure", ["build", "second-check", "portal"])
def test_unpublished_draft_is_retained_after_failure(school, monkeypatch, failure):
    previous_tests.test_failure_before_completion_keeps_the_unpublished_draft(school, monkeypatch, failure)


@pytest.mark.parametrize("fault", ["slot", "transition", "rollback", "payload", "edition"])
def test_rollback_cannot_use_changed_provenance(school, fault):
    switches.test_rollback_requires_exact_provenance(school, fault)
