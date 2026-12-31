"""Check the .54/.55 switch, faculty history, recovered accounts and actual server trees."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import sys
import tarfile
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("Institution server maintenance runs on POSIX", allow_module_level=True)

import test_fast_update_recovery as recovery
import test_ops_transaction_recovery as transactions
from test_portal_ux_update import populated, verify_class
from scripts import build_operations_update as pack
from scripts.classroom_maintenance import checked
from scripts.portal_update import account_guide, fit_guide, fit_release


def test_operator_instructions_and_handoff_cover_the_cookie_transition():
    for name in fit_guide.PINS:
        page = account_guide.render(name)
        assert "R10.49.54 → R10.49.55" in page and ".53" not in page
        assert page.count(account_guide.MENU) == 1 and fit_guide.MENU not in page
        if name == "handoff.html":
            assert "__EDITION__" in page and "maintain.py" not in page and "Set-Cookie" not in page
        else:
            assert page.count(account_guide.PROBE) == 1 and account_guide.ARCHIVE in page
            assert "갱신 중에는 R10.49.54, 복귀 중에는 R10.49.55" in page
    assert ".54 백업을 .55에 직접 복원하지 마세요." in account_guide.render("README.md")
    # The new guidance must not change the executable commands, styles, or CSP.
    original = fit_guide.render("START.html").replace("R10.49.54용 새 보호 폴더", "R10.49.55용 새 보호 폴더")
    for pattern in (r"<pre>.*?</pre>", r"<meta [^>]+>", r"<style>.*?</style>", r"<script>.*?</script>"):
        expected = re.findall(pattern, original, re.S)
        assert expected and re.findall(pattern, account_guide.render("START.html"), re.S) == expected


def test_update_requires_reviewed_releases_and_backups(tmp_path, monkeypatch):
    updater = pack.UPDATES[55]
    release = updater.release
    assert release.UPDATE == account_guide.ARCHIVE and release.WHEEL != fit_release.WHEEL
    kit = tmp_path.resolve() / "kit"
    updater.install_tool(kit)
    launch, _, policy = recovery._load(kit, monkeypatch)
    assert launch["MANIFESTS"] == policy.RELEASES == release.RELEASES
    assert policy.PAYLOADS == release.PAYLOADS
    assert policy.TRANSITION == "portal-r10.49.54-r10.49.55"
    assert policy.REVERSE == "portal-r10.49.55-r10.49.54"
    assert set(policy.RELEASES.values()) == {(ed, n) for ed in ("standard", "google") for n in (54, 55)}
    for pin, pair in fit_release.RELEASES.items():
        if pair[1] == 54:
            assert policy.RELEASES[pin] == pair and policy.PAYLOADS[pair] == fit_release.PAYLOADS[pair]
        else:
            assert pin not in policy.RELEASES
    for version, action in ((54, "upgrade"), (55, "rollback")):
        launch["check_route"](version, 55, action + "-plan", False)
        with pytest.raises(ValueError, match="--backup"):
            launch["check_route"](version, 55, action, False)
        launch["check_route"](version, 55, action, True)
    for version, target, action in ((53, 55, "upgrade"), (54, 54, "upgrade"), (54, 55, "rollback")):
        with pytest.raises(ValueError):
            launch["check_route"](version, target, action, True)


def test_rollback_preserves_grant_revocation_and_new_student_work(tmp_path, monkeypatch, populated):
    from autograde.instructor_identity import InstructorIdentityStore

    # Only the transaction engine is under test here. Use synthetic servers,
    # real SQLite writes, and the shared fixture's mocked build and backup stages.
    trial = recovery._campus(tmp_path, monkeypatch, pack.UPDATES[55])
    for path, version in ((trial.root / "source", 54), (trial.root.parent / "new-release", 55)):
        digest = trial.ops._manifest_digest(trial.ops._wheel_payload(path))
        monkeypatch.setitem(trial.policy.PAYLOADS, ("standard", version), digest)
    (trial.root / "data/state.sqlite3").write_bytes(populated)
    trial.original = recovery._private(trial.root)
    db = trial.root / "data/instructor-identities.sqlite3"
    store = InstructorIdentityStore(db, browser_auth=True)
    store.initialize()
    store.create("owner", "기관 관리자", "admin", "synthetic-password")
    store.create("teacher", "담당 교수", "instructor", "synthetic-password")
    store.set_grant("teacher", "cs101", allowed=True)
    store.check_ready()
    key = store.browser.key_path
    key_digest = sha256(key.read_bytes()).digest()
    assert trial.run("upgrade-plan")["status"] == "upgrade-available"
    assert trial.run("upgrade")["status"] == "upgraded"
    assert trial.installed(trial.root, "upgrade-plan") == ("standard", 55)
    verify_class(trial)
    transactions._save_new_work(trial)
    store.set_grant("teacher", "cs101", allowed=False)
    history = store.browser.audit_page(account="teacher", group="grants")["events"]
    assert [item["action"] for item in history] == ["course_revoked", "course_granted"]
    plan = trial.run("rollback-plan")
    assert plan["compatibility"]["reviewed_transition"] == pack.UPDATES[55].release.REVERSE
    assert plan["backup_required"] and not plan["backup_verified"]
    result = trial.run("rollback")
    assert result["status"] == "rolled-back" and not result["data_restored"]
    assert trial.installed(trial.root, "upgrade-plan") == ("standard", 54)
    transactions._verify_new_work(trial)
    assert sha256(key.read_bytes()).digest() == key_digest
    reopened = InstructorIdentityStore(db, browser_auth=True)
    reopened.check_ready()
    assert next(a for a in reopened.list_accounts() if a["username"] == "teacher")["courses"] == []
    assert reopened.browser.audit_page(account="teacher", group="grants")["events"] == history
    with pytest.raises(ValueError):
        trial.run("rollback-plan")


def _issued(release):
    key = "AUTOGRADE_SOURCE_TEST_KITS"
    if release.VERSION == "R10.49.62" and "AUTOGRADE_RECEIPT_TEST_KITS" in os.environ:
        key = "AUTOGRADE_RECEIPT_TEST_KITS"
    if release.VERSION == "R10.49.63" and "AUTOGRADE_LOOKUP_TEST_KITS" in os.environ:
        key = "AUTOGRADE_LOOKUP_TEST_KITS"
    media = Path(os.environ.get(key, pack.ROOT.parent / "output")).resolve()
    path = media / Path(release.UPDATE).stem / release.UPDATE
    if not path.exists() and key not in os.environ:
        pytest.skip(f"Provide the {release.VERSION} update in AUTOGRADE_SOURCE_TEST_KITS")
    return checked(path, release.DELIVERIES[release.UPDATE], 24 << 20)


@pytest.mark.parametrize("version", [54, 55])
def test_update_rebuild_identical_to_verified_package(tmp_path, version):
    builder = pack.UPDATES[version]
    spec = builder.release
    raw = _issued(spec)
    root = tmp_path.resolve()
    with ZipFile(BytesIO(raw)) as z:
        for ed, digest in spec.ARCHIVES.items():
            blob = z.read(f"server/{ed}.tar.gz")
            assert sha256(blob).hexdigest() == digest
            (root / f"Autograde-Operations-{ed}-trial.tar.gz").write_bytes(blob)
    assert builder.build(root, root / spec.UPDATE) == spec.DELIVERIES[spec.UPDATE]
    assert (root / spec.UPDATE).read_bytes() == raw


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_issued_update_binds_both_login_probes_and_source_to_the_edition(tmp_path, monkeypatch, edition, other):
    base = tmp_path.resolve()
    release = pack.UPDATES[55].release
    kit = base / "kit"
    with ZipFile(BytesIO(_issued(fit_release))) as issued:
        payload = issued.read(f"server/{edition}.tar.gz")
        assert sha256(payload).hexdigest() == fit_release.ARCHIVES[edition]
        with tarfile.open(fileobj=BytesIO(payload), mode="r:gz") as tree:
            tree.extractall(base / "old", filter="data")
    old = base / "old/Autograde-Institution-Python/source"
    with ZipFile(BytesIO(_issued(release))) as issued:
        issued.extractall(kit)
    launch, _, policy = recovery._load(kit, monkeypatch)
    deploy, new, version = launch["stage"](kit, edition, base / "new")
    _, wrong, _ = launch["stage"](kit, other, base / "other")
    assert version == 55 and deploy.read_bytes() == (new / "scripts/deploy/deploy.py").read_bytes()
    for origin, target, action, start, end in ((old, new, "upgrade", 54, 55), (new, old, "rollback", 55, 54)):
        info = policy.check_compatibility(origin, target, action)
        assert info["storage_sha256"] == release.PAYLOADS[edition, start]
        assert info["target_sha256"] == release.PAYLOADS[edition, end]
        assert not info["migration_required"]
    for origin, target, action in ((old, wrong, "upgrade"), (wrong, old, "rollback"),
                                   (old, new, "rollback"), (new, old, "upgrade")):
        with pytest.raises(ValueError):
            policy.check_compatibility(origin, target, action)
    for relative in ("scripts/deploy/deploy.py", "src/autograde/operations_portal.py",
                     "src/autograde/instructor_account_web.py"):
        original = (new / relative).read_bytes()
        earlier = (old / relative).read_bytes()
        assert b"autograde_instructor_entry" in original and b"autograde_instructor_entry" not in earlier
        (new / relative).write_bytes(earlier)
        with pytest.raises(ValueError):
            policy.check_compatibility(old, new, "upgrade-plan")
        with pytest.raises(ValueError):
            policy.check_compatibility(new, old, "rollback-plan")
        (new / relative).write_bytes(original)
