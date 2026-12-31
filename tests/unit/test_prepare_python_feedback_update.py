"""Exercise the operator's read-only version check with disposable kit archives."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import runpy
import tarfile
from types import SimpleNamespace

import pytest


@pytest.fixture
def kit(tmp_path):
    ns = SimpleNamespace(**runpy.run_path(str(
        Path(__file__).resolve().parents[2] / "scripts/prepare_python_feedback_update.py")))
    base = tmp_path.resolve()
    root = base / "school"
    (root / "source").mkdir(parents=True)
    (root / "deployment.json").write_text(json.dumps({"install_dir": str(root)}))
    ns.MANIFESTS.clear()
    ns.PACKAGES.clear()

    def manifest(edition, release):
        raw = json.dumps({"school": edition, "v": release}, separators=(",", ":")).encode()
        ns.MANIFESTS[sha256(raw).hexdigest()] = edition, release
        return raw

    def installed(edition="standard", release=11):
        (root / "source/.autograde-source-manifest.json").write_bytes(manifest(edition, release))

    def archive(edition="standard", member=None, contents=None, release=12):
        dest = base / edition / (ns.KIT + ".tar.gz")
        dest.parent.mkdir(exist_ok=True)
        with tarfile.open(dest, "w:gz") as tf:
            data = manifest(contents or edition, release)
            entry = tarfile.TarInfo(member or ns.KIT + "/source/.autograde-source-manifest.json")
            entry.size = len(data)
            tf.addfile(entry, BytesIO(data))
        packages = ns.TARGETS[release]
        packages[edition] = sha256(dest.read_bytes()).hexdigest()
        return dest

    installed()
    archive()
    return ns, root, base, base / "prepared", installed, archive


def response(edition="standard", migrate=True):
    return dict(will_change=False, started=False, backup_required=migrate,
                status="upgrade-available" if migrate else "up-to-date",
                compatibility=dict(edition=edition, migration_required=migrate,
                                   platform_schema=28, rollback_supported=False))


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_selects_only_matching_program_and_only_prepares_an_upgrade(kit, monkeypatch, edition):
    ns, root, base, dest, install, archive = kit
    install(edition)
    archive(edition)
    original = (root / "source/.autograde-source-manifest.json").read_bytes()
    report = response(edition)
    calls = []

    def check(command, *, capture_output, timeout):
        calls.append(command[3])
        assert command[3:] == ["upgrade-plan", "--profile", str(root / "deployment.json"),
                               "--source-root", str(Path(command[2]).parents[2])]
        return SimpleNamespace(returncode=0, stdout=json.dumps({"result": report}))

    monkeypatch.setattr(ns.subprocess, "run", check)
    assert ns.prepare(root, base) == (edition, 11, report)
    assert not dest.exists()
    assert ns.prepare(root, base, dest) == (edition, 11, report)
    assert ns.identify(dest / ns.KIT) == (edition, 12)
    assert (root / "source/.autograde-source-manifest.json").read_bytes() == original
    with pytest.raises(ValueError):
        ns.prepare(root, base, dest)
    report = response(edition, False)
    install(edition, 12)
    assert ns.prepare(root, base, base / "unused") == (edition, 12, report)
    assert not (base / "unused").exists()
    assert calls == ["upgrade-plan"] * 3


@pytest.mark.parametrize("case", ["copy", "pending", "bad_source", "bad_digest", "link", "nested",
                                  "outside", "mixed", "ancestor_link"])
def test_invalid_input_never_runs_or_exports_a_program(kit, monkeypatch, case):
    ns, root, base, dest, _, archive = kit
    monkeypatch.setattr(ns.subprocess, "run", lambda *a, **k: pytest.fail("unverified program"))
    if case == "copy":
        (root / "deployment.json").write_text(json.dumps({"install_dir": str(base)}))
    elif case == "pending":
        (root / "run").mkdir()
        (root / "run/upgrade.json").write_text("{}")
    elif case == "bad_source":
        (root / "source/.autograde-source-manifest.json").write_text("{}")
    elif case == "bad_digest":
        archive().write_bytes(b"bad")
    elif case == "link":
        path = archive()
        saved = path.rename(base / "saved")
        path.symlink_to(saved)
    elif case == "nested":
        dest = root / "prepared"
    elif case == "outside":
        archive(member=ns.KIT + "/../../untrusted")
    elif case == "mixed":
        archive(contents="google")
    else:
        (base / "alias").symlink_to(root, target_is_directory=True)
        dest = base / "alias/prepared"
    with pytest.raises(ValueError):
        ns.prepare(root, base, dest)
    assert not dest.exists()
    assert not (base / "untrusted").exists()


@pytest.mark.parametrize("field", ["will_change", "started", "backup_required", "rollback_supported"])
def test_unexpected_plan_does_not_export(kit, monkeypatch, field):
    ns, root, base, dest, *_ = kit
    report = response()
    obj = report if field in report else report["compatibility"]
    obj[field] = not obj[field]
    monkeypatch.setitem(ns.prepare.__globals__, "plan", lambda *_: report)
    with pytest.raises(ValueError, match="전환 계획"):
        ns.prepare(root, base, dest)
    assert not dest.exists()



def test_external_parent_must_not_be_another_spelling_of_school(kit, monkeypatch):
    ns, root, base, _, *_ = kit
    alias = base / "SCHOOL"
    if not alias.exists():
        # Simulate an equivalent directory identity on case-sensitive test runners.
        alias.mkdir()
        original = Path.samefile
        monkeypatch.setattr(Path, "samefile",
                            lambda path, other: (path == alias and other == root) or original(path, other))
    with pytest.raises(ValueError, match="설치 폴더 외부"):
        ns.prepare(root, base, alias / "prepared")
    assert not (root / "prepared").exists()


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_dashboard_preparation_requires_the_exact_one_step_transition(kit, monkeypatch, edition):
    ns, root, base, dest, install, archive = kit
    archive(edition, release=13)
    install(edition, 11)
    with pytest.raises(ValueError, match="먼저 R10.49.12"):
        ns.prepare(root, base)
    install(edition, 12)
    report = response(edition)
    report["compatibility"].update(source_platform_schema=28, migration_required=False,
                                   reviewed_transition="unreviewed")
    monkeypatch.setitem(ns.prepare.__globals__, "plan", lambda *_: report)
    with pytest.raises(ValueError, match="전환 계획"):
        ns.prepare(root, base, dest)
    assert not dest.exists()
    report["compatibility"]["reviewed_transition"] = "dashboard-r10.49.12-r10.49.13"
    assert ns.prepare(root, base, dest)[:2] == (edition, 12)
    assert ns.identify(dest / ns.KIT) == (edition, 13)
    install(edition, 13)
    report = response(edition, False)
    report["compatibility"].update(source_platform_schema=28)
    assert ns.prepare(root, base, base / "noop")[:2] == (edition, 13)
    assert not (base / "noop").exists()
    archive(edition)
    with pytest.raises(ValueError, match="이전 버전"):
        ns.prepare(root, base)


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize(("old", "release", "transition"), [
    (13, 14, "seat-r10.49.13-r10.49.14"),
    (14, 15, "batch-r10.49.14-r10.49.15"),
    (15, 16, "followup-r10.49.15-r10.49.16"),
    (16, 17, "guided-r10.49.16-r10.49.17"),
    (17, 18, "maintenance-r10.49.17-r10.49.18"),
    (18, 19, "web-vendor-r10.49.18-r10.49.19"),
    (19, 20, "learner-save-r10.49.19-r10.49.20"),
    (20, 21, "first-course-r10.49.20-r10.49.21"),
])
def test_forward_update_requires_current_edition_and_exact_reviewed_plan(kit, monkeypatch, edition, old, release, transition):
    ns, root, base, dest, install, archive = kit
    archive(edition, release=release)
    monkeypatch.setattr(ns.subprocess, "run", lambda *a, **k: pytest.fail("unexpected upgrade plan"))
    for current in range(11, old):
        install(edition, current)
        with pytest.raises(ValueError, match=rf"먼저 R10\.49\.{current+1}"):
            ns.prepare(root, base, dest)
        assert not dest.exists()

    install(edition, old)
    report = response(edition)
    report["compatibility"].update(source_platform_schema=28, migration_required=False,
                                   reviewed_transition=transition)
    monkeypatch.setitem(ns.prepare.__globals__, "plan", lambda *_: report)
    for key, wrong in (("reviewed_transition", "dashboard-r10.49.12-r10.49.13"),
                       ("reviewed_transition", None), ("migration_required", True),
                       ("source_platform_schema", 27), ("edition", "google" if edition == "standard" else "standard")):
        saved = report["compatibility"][key]
        report["compatibility"][key] = wrong
        with pytest.raises(ValueError, match="전환 계획"):
            ns.prepare(root, base, dest)
        assert not dest.exists()
        report["compatibility"][key] = saved

    assert ns.prepare(root, base, dest) == (edition, old, report)
    assert ns.identify(dest / ns.KIT) == (edition, release)
    assert ns.identify(root) == (edition, old)
    install(edition, release)
    report = response(edition, False)
    report["compatibility"].update(source_platform_schema=28)
    assert ns.prepare(root, base, base / "noop") == (edition, release, report)
    assert not (base / "noop").exists()
    archive(edition, release=old)
    with pytest.raises(ValueError, match="이전 버전"):
        ns.prepare(root, base)
