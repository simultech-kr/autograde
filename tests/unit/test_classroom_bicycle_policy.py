"""Offline policy checks, plus both real editions when the issued kits are available."""
from hashlib import sha256
from importlib.util import module_from_spec, spec_from_file_location
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts import classroom_bicycle_policy as policy
    from scripts.deploy import upgrade_compatibility as core
finally:
    sys.path.pop(0)


OUT = ROOT.parent / "output"
KIT = OUT / "Autograde-Python-Classroom-R10.49.32/Autograde-Python-Update-R10.49.32.zip"
EDITIONS = ("standard", "google")
ARCHIVES = {
    32: ("40285f928d02b6c24572b6e6d729290734903171d36cf5c8759a3e4a9326a2ab",
         "563e7ab99547f68d9a57d9320a06da6ade25074a849f60af1298ac585d29d5da"),
    33: ("6751b745b737d85be46f7a982f4589ea7228bcd7571d2dd7007f67e5b58e4d98",
         "00913f22add0948de57e4cd3e84ca3d9a9fe887684aa17c22dee24d186e34e03"),
    34: ("02b8cb9ee6f32a3cd2b2f6141ba3c2f08e9ddcedf97fb3d7ec3738ef852b702c",
         "7a8ad0250ce2dbe311a405d4b018cd8456d114246b80fb03ef1c121b1296b4d1"),
    35: ("12f2be9ab3bf1c73bab688c0d2dd525b95132989f02284f48f11989b2d41578d",
         "bd0b44da68e82333d9cce7ae0f4e30cfdfa4688dcf149941773008c87b99048e"),
    36: ("66ca31be089478b4b0a36db47f71b83ae8431fcd62f36918d2d779edc5a39ebf",
         "7a22c9cc2fa82b675193226d376016119d4cb93ddac70496a270c1cb707ec7ed"),
}


def test_policy_is_pinned_to_two_editions_and_four_forward_steps():
    pairs = {(edition, v) for v in ARCHIVES for edition in EDITIONS}
    assert len(policy.RELEASES) == len(pairs)
    assert set(policy.RELEASES.values()) == set(policy.PAYLOADS) == pairs
    assert policy.BICYCLE == dict(zip(EDITIONS, ARCHIVES[36]))
    assert all(re.fullmatch("[0-9a-f]{64}", h) for h in [*policy.RELEASES, *policy.PAYLOADS.values()])
    for start in range(32, 36):
        assert policy.transition(start) == f"bicycle-r10.49.{start}-r10.49.36"
    for start in (None, True, 31, 36, 37, "32", 32.0):
        with pytest.raises(ValueError):
            policy.transition(start)
    for operation in ("rollback", "rollback-plan", "recover-upgrade", "unknown", None):
        with pytest.raises(ValueError, match="복귀 불가"):
            policy.check_compatibility(None, None, operation)


@pytest.fixture
def check(monkeypatch):
    monkeypatch.setitem(sys.modules, "upgrade_compatibility", core)
    return policy.check_compatibility


@pytest.mark.parametrize("raw", [b'{"a":1,"a":2}', b'{', b'{}', b'[]', b'null', b'{"../unknown":"x"}'])
def test_malformed_or_unknown_manifest_stops_before_inspecting_wheels(tmp_path, check, monkeypatch, raw):
    monkeypatch.setattr(core, "_inspect", lambda _: pytest.fail("unknown source"))
    (tmp_path / policy._MANIFEST).write_bytes(raw)
    with pytest.raises(ValueError):
        check(tmp_path.resolve(), tmp_path.resolve())


def test_generated_web_build_is_allowed_only_in_the_installed_tree(tmp_path):
    root = tmp_path.resolve()
    (root / "module.py").write_bytes(b"body")
    files = {"module.py": core._sha(b"body")}
    for generated in ("web/.next/BUILD_ID", "web/node_modules/next/index.js"):
        path = root / generated
        path.parent.mkdir(parents=True)
        path.write_bytes(b"generated")
    policy._check_tree(core, root, files, "standard", True)
    with pytest.raises(ValueError):
        policy._check_tree(core, root, files, "standard", False)
    (root / "untracked.py").write_bytes(b"other")
    with pytest.raises(ValueError, match="목록에 없는"):
        policy._check_tree(core, root, files, "standard", True)


@pytest.fixture(scope="module")
def trees(tmp_path_factory):
    candidates = {(edition, v): OUT / f"Autograde-Python-Institution-R10.49.{v}/server/{edition}.tar.gz"
                  for v in range(33, 37) for edition in EDITIONS}
    if not KIT.is_file() or not all(p.is_file() for p in candidates.values()):
        pytest.skip("Requires issued R10.49.32 update ZIP and R10.49.33–36 institutional archives")
    assert sha256(KIT.read_bytes()).hexdigest() == "68c14dd6eb7600a9269922c3b268c359da1bb585ed5505e3a643c338c2474c00"
    trees = {}
    with TemporaryDirectory(dir=tmp_path_factory.mktemp("bicycle-policy")) as tmp, ZipFile(KIT) as kit:
        assert (ROOT / "scripts/deploy/upgrade_compatibility.py").read_bytes() == kit.read(
            "scripts/deploy/upgrade_compatibility.py")
        for v, pins in ARCHIVES.items():
            for edition, pin in zip(EDITIONS, pins):
                data = (kit.read(f"server/{edition}.tar.gz") if v == 32
                        else candidates[edition, v].read_bytes())
                assert sha256(data).hexdigest() == pin
                dest = Path(tmp).resolve() / edition / str(v)
                with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
                    archive.extractall(dest, filter="data")
                trees[edition, v] = dest / "Autograde-Institution-Python/source"
        yield trees


def _load(name, path, monkeypatch):
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    monkeypatch.setitem(sys.modules, name, module)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("edition", EDITIONS)
def test_all_issued_routes_verify_both_sources_and_wheels(trees, check, edition, monkeypatch):
    target = trees[edition, 36]
    # Use the actual .36 deployment code, isolated from any other cache in this pytest process.
    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    for name in ("deployment_config", "supervisor", "deploy"):
        tool = _load(name, target / f"scripts/deploy/{name}.py", monkeypatch)
    current = core._inspect(target)
    for v in ARCHIVES:
        source = trees[edition, v]
        manifest = json.loads((source / policy._MANIFEST).read_bytes())
        assert tool.source_files(source, installed_snapshot=True) == manifest
        payload = core._inspect(source)
        for name in ("release/server-requirements.txt", "release/Autograde-Python-Lab.zip", "uv.lock",
                     "scripts/deploy/deployment_config.py", "config/nginx-autograde-next.locations.conf.example",
                     "METADATA", "entry_points.txt", "WHEEL", "top_level.txt"):
            assert payload[name] == current[name]
        for name in ("pyproject.toml", "scripts/deploy/upgrade_schema.py", "web/package.json", "web/package-lock.json"):
            assert (source / name).read_bytes() == (target / name).read_bytes()
        plan = check(source, target, "upgrade-plan")
        assert plan == check(source, target)
        assert plan["edition"] == edition
        assert plan["source_platform_schema"] == plan["platform_schema"] == 28
        assert plan["migration_required"] is plan["rollback_supported"] is False
        assert plan["storage_sha256"] == core._fingerprint(payload)
        assert (plan.get("practice_draft_initialization") == "first-start") == (v == 32)
        assert (plan.get("proxy_policy") == "manual-review-required") == (v in (32, 33))
        if v == 36:
            assert not {"target_sha256", "source_manifest_sha256", "reviewed_transition"} & plan.keys()
        else:
            assert plan["reviewed_transition"] == policy.transition(v)
            assert plan["target_sha256"] == core._fingerprint(current) != plan["storage_sha256"]
            assert plan["source_manifest_sha256"] == core._fingerprint(manifest)
            assert policy.RELEASES[plan["target_manifest_sha256"]] == (edition, 36)


@pytest.mark.parametrize("edition,other", [EDITIONS, EDITIONS[::-1]])
def test_swaps_and_downgrades_are_rejected(trees, check, edition, other):
    old, new = trees[edition, 32], trees[edition, 36]
    for source, target in ((old, trees[other, 36]), (new, trees[other, 36]),
                           (new, trees[edition, 35]), (old, trees[edition, 33]), (old, old)):
        with pytest.raises(ValueError, match="같은 판"):
            check(source, target)


def test_snapshot_without_examples_and_unreviewed_drift(trees, check, tmp_path, monkeypatch):
    original, new = trees["standard", 32], trees["standard", 36]
    snapshot = tmp_path.resolve() / "source"
    files = json.loads((original / policy._MANIFEST).read_bytes())
    for name in files:
        (snapshot / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original / name, snapshot / name)
    manifest = snapshot / policy._MANIFEST
    manifest.write_text(json.dumps(files, indent=2), encoding="utf-8")
    assert check(snapshot, new) == check(original, new)
    prior = core._inspect(snapshot)
    with monkeypatch.context() as patch:
        patch.setattr(core, "_inspect", lambda _: prior)
        with pytest.raises(ValueError, match="서버 패키지"):
            check(snapshot, new)
    key = "web/package-lock.json"
    item = snapshot / key
    item.write_bytes(item.read_bytes() + b" ")
    with pytest.raises(ValueError, match="실제 파일"):
        check(snapshot, new)
    files[key] = core._sha(item.read_bytes())
    manifest.write_text(json.dumps(files), encoding="utf-8")
    with pytest.raises(ValueError, match="설치 목록"):
        check(snapshot, new)
    if os.name == "posix":
        shutil.copyfile(original / policy._MANIFEST, manifest)
        item.unlink()
        item.symlink_to(original / key)
        with pytest.raises(ValueError, match="링크"):
            check(snapshot, new)


@pytest.mark.skipif(os.name != "posix", reason="Institutional SQLite startup uses POSIX file locking")
def test_first_start_adds_drafts_without_rewriting_numbered_migrations(trees, tmp_path):
    # Use only the hash-verified Python packages and a new synthetic DB. No server or network.
    db = tmp_path.resolve() / "synthetic.sqlite3"
    code = """
from pathlib import Path
import sys
sys.path.insert(0, sys.argv[1])
from autograde.platform_state import PlatformStateStore
from autograde.course_admin import CourseAdminService
state = PlatformStateStore(Path(sys.argv[2]), initialize=False)
assert state.migrate() == 28
CourseAdminService(state)
"""
    observed = []
    for v in (32, 36, 36):
        source = trees["standard", v] / "src"
        subprocess.run([sys.executable, "-IB", "-c", code, str(source), str(db)], check=True,
                       timeout=30, cwd=tmp_path)
        connection = sqlite3.connect(db)
        try:
            assert connection.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert connection.execute("PRAGMA foreign_key_check").fetchall() == []
            observed.append((connection.execute("SELECT * FROM platform_schema_migrations ORDER BY version").fetchall(),
                             connection.execute("SELECT * FROM admin_courses ORDER BY course_key").fetchall(),
                             connection.execute("SELECT name FROM sqlite_master WHERE name LIKE '%python_practice%' "
                                                "ORDER BY name").fetchall()))
        finally:
            connection.close()
    assert observed[0][:2] == observed[1][:2] and observed[0][1] and observed[1] == observed[2]
    assert not observed[0][2]
    assert ("python_practice_drafts",) in observed[1][2]
    assert ("erase_deleted_python_practice",) in observed[1][2]
