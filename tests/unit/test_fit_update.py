"""R10.49.53 ↔ .54 operator documents, reviewed source pairs and offline data retention."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import runpy
import sys
import tarfile
from types import SimpleNamespace
from zipfile import ZipFile

import pytest

if sys.platform == "win32":
    pytest.skip("Institution updates run on POSIX", allow_module_level=True)

import test_fast_update_recovery as recovery
import test_ops_transaction_recovery as transactions
from test_portal_ux_update import populated, verify_class
from scripts.build_operations_update import PORTAL_54 as updater, ROOT
from scripts.classroom_maintenance import checked
from scripts.portal_update import access_guide, access_release, fit_guide, fit_release


def test_guide_binds_directions_and_preserves_reviewed_commands():
    for name in ("README.md", "START.html", "handoff.html"):
        text = fit_guide.render(name)
        assert "R10.49.53 → R10.49.54" in text and ".52" not in text
        assert text.count(fit_guide.MENU) == 1 and access_guide.MENU not in text
        if name == "handoff.html":
            assert "__EDITION__" in text and "maintain.py" not in text and "backup_sha256" not in text
        else:
            assert fit_guide.ARCHIVE == fit_release.UPDATE and fit_release.UPDATE in text
            assert "표준판 · Google 연동판 / Mac ARM64 · Ubuntu AMD64 · Ubuntu ARM64" in text
            assert "갱신 중에는 R10.49.53, 복귀 중에는 R10.49.54" in text
    assert ".53 백업을 .54에 직접 복원하지 마세요." in fit_guide.render("README.md")
    original = access_guide.render("START.html").replace("R10.49.53용 새 보호 폴더", "R10.49.54용 새 보호 폴더")
    for pattern in (r"<pre>.*?</pre>", r"<meta [^>]+>", r"<style>.*?</style>", r"<script>.*?</script>"):
        expected = re.findall(pattern, original, re.S)
        assert expected and re.findall(pattern, fit_guide.render("START.html"), re.S) == expected


def test_next_guide_needs_only_version_scope_and_copy(monkeypatch):
    guide = fit_guide.UpdateGuide(55, "성적 확인 절차를 개선합니다.", editions=("standard",), targets=("ubuntu-amd64",))
    for name in fit_guide.PINS:
        text = guide.render(name)
        assert "R10.49.54 → R10.49.55" in text and ".53" not in text and guide.checkpoint in text
        if name != "handoff.html":
            assert guide.ARCHIVE in text and guide.summary in text
            assert "표준판 / Ubuntu AMD64" in text and "Google 연동판" not in text and "Mac ARM64" not in text
    assert ".54 백업을 .55에 직접 복원하지 마세요." in guide.render("README.md")
    monkeypatch.setattr(access_guide, "render", lambda _: "altered instructions")
    with pytest.raises(ValueError, match="원본"):
        guide.render("README.md")


@pytest.mark.parametrize("change", [
    dict(end=53), dict(end=100), dict(end=54.0), dict(editions=()), dict(editions=("standard", "standard")),
    dict(targets=("unknown",)), dict(summary=" "), dict(summary="두\n줄"), dict(summary="<script>"),
    dict(summary="[링크](url)"), dict(summary="a" * 221), dict(checkpoint="__EDITION__"),
])
def test_guide_rejects_ambiguous_scope_and_instructions(change):
    with pytest.raises(ValueError):
        fit_guide.UpdateGuide(**{"end": 54, "summary": "포털 개선", **change})


def test_installer_review_is_scoped_and_both_mutations_require_backup(tmp_path, monkeypatch):
    kit = tmp_path.resolve() / "kit"
    updater.install_tool(kit)
    launch, _, policy = recovery._load(kit, monkeypatch)
    guided = runpy.run_path(str(kit / "classroom.py"))
    assert (guided["PREVIOUS"], guided["CURRENT"]) == (access_release.VERSION, fit_release.VERSION)
    assert guided["PINNED"]["maintain.py"] == sha256((kit / "maintain.py").read_bytes()).hexdigest()
    assert launch["TARGET"] == fit_release.ARCHIVES
    assert launch["MANIFESTS"] == policy.RELEASES == fit_release.RELEASES
    assert policy.PAYLOADS == fit_release.PAYLOADS
    assert fit_release.WHEEL != access_release.WHEEL
    assert set(policy.RELEASES.values()) == {(ed, v) for ed in ("standard", "google") for v in (53, 54)}
    for pin, pair in access_release.RELEASES.items():
        if pair[1] == 53:
            assert policy.RELEASES[pin] == pair and policy.PAYLOADS[pair] == access_release.PAYLOADS[pair]
        else:
            assert pin not in policy.RELEASES
    for version, action in ((53, "upgrade"), (54, "rollback")):
        launch["check_route"](version, 54, action + "-plan", False)
        with pytest.raises(ValueError, match="--backup"):
            launch["check_route"](version, 54, action, False)
        launch["check_route"](version, 54, action, True)
    for version, target, action in ((52, 54, "upgrade"), (53, 53, "upgrade"), (53, 54, "rollback")):
        with pytest.raises(ValueError):
            launch["check_route"](version, target, action, True)


def test_synthetic_rollback_keeps_new_student_work(tmp_path, monkeypatch, populated):
    trial = recovery._campus(tmp_path, monkeypatch, updater)
    # Substitute fixture payloads as well as fixture manifests. Keep the real
    # plan validation, transaction, retained release and SQLite data checks.
    for path, version in ((trial.root / "source", 53), (trial.root.parent / "new-release", 54)):
        digest = trial.ops._manifest_digest(trial.ops._wheel_payload(path))
        monkeypatch.setitem(trial.policy.PAYLOADS, ("standard", version), digest)
    (trial.root / "data/state.sqlite3").write_bytes(populated)
    trial.original = recovery._private(trial.root)
    assert trial.run("upgrade-plan")["status"] == "upgrade-available"
    assert trial.run("upgrade")["status"] == "upgraded"
    assert trial.installed(trial.root, "upgrade-plan") == ("standard", 54)
    verify_class(trial)
    transactions._save_new_work(trial)
    plan = trial.run("rollback-plan")
    assert plan["compatibility"]["reviewed_transition"] == fit_release.REVERSE
    assert plan["backup_required"] and not plan["backup_verified"]
    result = trial.run("rollback")
    assert result["status"] == "rolled-back" and not result["data_restored"]
    assert trial.installed(trial.root, "upgrade-plan") == ("standard", 53)
    transactions._verify_new_work(trial)
    with pytest.raises(ValueError):
        trial.run("rollback-plan")


@pytest.fixture(scope="module")
def issued(tmp_path_factory):
    """Check both issued ZIPs in a temporary directory, without rebuilding either."""
    media = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()
    packages = [media / Path(r.UPDATE).stem / r.UPDATE for r in (access_release, fit_release)]
    if not all(p.exists() for p in packages) and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Provide the issued .53 and .54 update directories in AUTOGRADE_SOURCE_TEST_KITS")
    base = tmp_path_factory.mktemp("fit-update").resolve()
    kit = base / "kit"
    old = {}
    with ZipFile(BytesIO(checked(packages[0], access_release.DELIVERIES[access_release.UPDATE], 24 << 20))) as z:
        for edition, pin in access_release.ARCHIVES.items():
            raw = z.read(f"server/{edition}.tar.gz")
            assert sha256(raw).hexdigest() == pin
            with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
                archive.extractall(base / edition, filter="data")
            old[edition] = base / edition / "Autograde-Institution-Python/source"
    with ZipFile(BytesIO(checked(packages[1], fit_release.DELIVERIES[fit_release.UPDATE], 24 << 20))) as z:
        z.extractall(kit)
    return kit, old


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_issued_python_and_web_sources_verified_in_both_directions(issued, edition, other, tmp_path, monkeypatch):
    kit, old = issued
    launch, switch, policy = recovery._load(kit, monkeypatch)
    _, new, version = launch["stage"](kit, edition, tmp_path.resolve())
    assert version == 54
    for origin, target, action, start, end in ((old[edition], new, "upgrade", 53, 54),
                                                (new, old[edition], "rollback", 54, 53)):
        info = policy.check_compatibility(origin, target, action)
        assert info["storage_sha256"] == fit_release.PAYLOADS[edition, start]
        assert info["target_sha256"] == fit_release.PAYLOADS[edition, end]
        assert info["storage_sha256"] != info["target_sha256"] and not info["migration_required"]
        state = dict(source_manifest=switch._read(origin / policy.tree._MANIFEST),
                     reviewed_transition=policy.TRANSITION, rollback_supported=True,
                     previous={"slot": "saved"}, last_switch="saved")
        manifest = switch._read(target / policy.tree._MANIFEST)
        for command in (action, action + "-plan"):
            args = SimpleNamespace(command=command)
            switch.verify_plan(args, state, manifest, info, False)
            for key, value in (("edition", other), ("storage_sha256", info["target_sha256"]),
                               ("target_sha256", info["storage_sha256"]),
                               ("source_manifest_sha256", info["target_manifest_sha256"]),
                               ("target_manifest_sha256", info["source_manifest_sha256"])):
                with pytest.raises(ValueError):
                    switch.verify_plan(args, state, manifest, {**info, key: value}, False)
    for origin, target, command in ((old[other], new, "upgrade"), (new, old[other], "rollback"),
                                    (new, old[edition], "upgrade"), (old[edition], new, "rollback")):
        with pytest.raises(ValueError):
            policy.check_compatibility(origin, target, command)
    for relative in ("src/autograde/instructor_browser.py", "web/src/app/layout.tsx"):
        path = new / relative
        original = path.read_bytes()
        path.write_bytes(original + b"\n")
        with pytest.raises(ValueError):
            policy.check_compatibility(old[edition], new, "upgrade-plan")
        with pytest.raises(ValueError):
            policy.check_compatibility(new, old[edition], "rollback-plan")
        path.write_bytes(original)
