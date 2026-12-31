"""A web-only release must not use the Python wheel as the installation identity."""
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
from scripts.build_operations_update import PORTAL_53 as updater, ROOT, _cli_path
from scripts.classroom_maintenance import checked
from scripts.portal_update import access_guide, access_release, menu_guide, menu_release


MEDIA = Path(os.environ.get("AUTOGRADE_SOURCE_TEST_KITS", ROOT.parent / "output")).resolve()
PIN = "6bbfbab22bc9372856997e8a7dfb5d37ab9ed4912fad5d236b3fd3c4be1526e7"
TARGETS = ("macos-arm64", "ubuntu-arm64", "ubuntu-amd64")


def test_cli_relative_paths_do_not_follow_a_supplied_alias(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    child = root / "scripts"
    child.mkdir()
    (root / "alias").symlink_to(child, target_is_directory=True)
    monkeypatch.chdir(child)
    assert _cli_path("preview") == child / "preview"
    assert _cli_path("../output") == root / "output"
    assert _cli_path("../alias") == root / "alias"
    assert _cli_path("../alias/../output") == root / "alias/../output"
    source = child / "SHA256SUMS"
    source.write_bytes(b"fixture")
    with pytest.raises(ValueError, match="링크"):
        checked(_cli_path("../alias/SHA256SUMS"), sha256(b"fixture").hexdigest())


def test_authentication_check_and_recovery_are_consistent_in_all_guides():
    for name in ("README.md", "START.html", "handoff.html"):
        text = access_guide.render(name)
        assert "R10.49.52 → R10.49.53" in text and ".51" not in text
        assert text.count(access_guide.MENU) == 1 and "이전 계정" in text and "좁은 화면" in text
        if name == "handoff.html":
            assert "maintain.py" not in text and "backup_sha256" not in text
        else:
            assert access_guide.ARCHIVE in text and "발행자 서명이 없" in text
            assert "갱신 중에는 R10.49.52, 복귀 중에는 R10.49.53" in text
    assert ".52 백업을 .53에 직접 복원하지 마세요." in access_guide.render("README.md")
    original = menu_guide.render("START.html").replace("R10.49.52용 새 보호 폴더", "R10.49.53용 새 보호 폴더")
    for pattern in (r"<pre>.*?</pre>", r"<meta [^>]+>", r"<style>.*?</style>", r"<script>.*?</script>"):
        expected = re.findall(pattern, original, re.S)
        assert expected and re.findall(pattern, access_guide.render("START.html"), re.S) == expected


def test_issued_launcher_selects_only_the_reviewed_pair_and_requires_backups(tmp_path):
    kit = tmp_path.resolve() / "kit"
    updater.install_tool(kit)
    tool = runpy.run_path(str(kit / "maintain.py"))
    guided = runpy.run_path(str(kit / "classroom.py"))
    assert guided["PINNED"]["maintain.py"] == sha256((kit / "maintain.py").read_bytes()).hexdigest()
    assert (guided["PREVIOUS"], guided["CURRENT"]) == (menu_release.VERSION, access_release.VERSION)
    assert tool["TARGET"] == access_release.ARCHIVES
    assert tool["MANIFESTS"] == access_release.RELEASES
    assert set(tool["MANIFESTS"].values()) == {(ed, ver) for ed in ("standard", "google") for ver in (52, 53)}
    for version, action in ((52, "upgrade"), (53, "rollback")):
        tool["check_route"](version, 53, action + "-plan", False)
        with pytest.raises(ValueError, match="--backup"):
            tool["check_route"](version, 53, action, False)
        tool["check_route"](version, 53, action, True)
    for version, target, action in ((51, 53, "upgrade"), (52, 52, "upgrade"), (52, 53, "rollback")):
        with pytest.raises(ValueError):
            tool["check_route"](version, target, action, True)


@pytest.fixture(scope="module")
def issued(tmp_path_factory):
    previous = MEDIA / ("Autograde-Compact-" + menu_release.VERSION)
    compact = MEDIA / ("Autograde-Compact-" + access_release.VERSION)
    if not (previous.exists() and compact.exists()) and "AUTOGRADE_SOURCE_TEST_KITS" not in os.environ:
        pytest.skip("Provide the .52/.53 compact media in AUTOGRADE_SOURCE_TEST_KITS")
    base = tmp_path_factory.mktemp("access-update").resolve()
    kit = base / "kit"
    for target in TARGETS:
        out = base / (target + ".zip")
        assert updater.build_from_compact(compact, out, target=target) == PIN
    with ZipFile(base / (TARGETS[0] + ".zip")) as z:
        z.extractall(kit)
    preview = base / "preview"
    preview.mkdir()
    sums = checked(previous / "SHA256SUMS", menu_release.SUMS_PIN, 4096)
    pins = {name: pin for pin, name in (line.split("  ") for line in sums.decode().splitlines())}
    sources = {}
    for edition in ("standard", "google"):
        name = f"Autograde-Compact-{edition}-macos-arm64.zip"
        with ZipFile(BytesIO(checked(previous / name, pins[name], 160 << 20))) as z:
            server = z.read("server.tar.gz")
        assert sha256(server).hexdigest() == menu_release.ARCHIVES[edition]
        with tarfile.open(fileobj=BytesIO(server), mode="r:gz") as archive:
            archive.extractall(base / edition, filter="data")
        sources[edition] = base / edition / "Autograde-Institution-Python/source"
        (preview / f"Autograde-Operations-{edition}-trial.tar.gz").write_bytes(
            (kit / "server" / (edition + ".tar.gz")).read_bytes())
    assert updater.build(preview, base / access_guide.ARCHIVE) == PIN
    return kit, sources


@pytest.mark.parametrize("edition,other", [("standard", "google"), ("google", "standard")])
def test_identical_payload_allowed_only_for_the_two_exact_manifests(issued, edition, other, tmp_path, monkeypatch):
    kit, old = issued
    launch, switch, policy = recovery._load(kit, monkeypatch)
    _, new, version = launch["stage"](kit, edition, tmp_path.resolve())
    assert version == 53
    for origin, target, command in [(old[edition], new, "upgrade"), (new, old[edition], "rollback")]:
        info = policy.check_compatibility(origin, target, command)
        assert info["storage_sha256"] == info["target_sha256"] == access_release.PAYLOADS[edition, 53]
        assert info["source_manifest_sha256"] != info["target_manifest_sha256"]
        state = dict(source_manifest=switch._read(origin / policy.tree._MANIFEST),
                     reviewed_transition=policy.TRANSITION, rollback_supported=True,
                     previous={"slot": "saved"}, last_switch="saved")
        manifest = switch._read(target / policy.tree._MANIFEST)
        for action in (command, command + "-plan"):
            args = SimpleNamespace(command=action)
            switch.verify_plan(args, state, manifest, info, False)
            for key, value in (("edition", other), ("storage_sha256", "1"*64), ("target_sha256", "2"*64),
                               ("source_manifest_sha256", info["target_manifest_sha256"]),
                               ("target_manifest_sha256", info["source_manifest_sha256"])):
                with pytest.raises(ValueError):
                    switch.verify_plan(args, state, manifest, {**info, key: value}, False)
            # Even a matching, recomputed manifest claim cannot authorize unreviewed web content.
            fake = {**manifest, "web/src/components/InstructorUI.tsx": "0"*64}
            with pytest.raises(ValueError):
                switch.verify_plan(args, state, fake, dict(info, target_manifest_sha256=switch._manifest_digest(fake)), False)
            with pytest.raises(ValueError):
                switch.verify_plan(args, state, manifest, info, True)
    for origin, target, command in [(old[other], new, "upgrade"), (new, old[other], "rollback"),
                                    (new, old[edition], "upgrade"), (old[edition], new, "rollback")]:
        with pytest.raises(ValueError):
            policy.check_compatibility(origin, target, command)
    path = new / "web/src/components/portal-location.module.css"
    path.write_bytes(path.read_bytes() + b"\n")
    with pytest.raises(ValueError):
        policy.check_compatibility(old[edition], new, "upgrade")
