"""Offline handover invariants. Never start a guest or read live classroom data."""
from hashlib import sha256
import html
import json
import os
import re
import sys

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu relocation is verified on a POSIX host", allow_module_level=True)

original = sys.path[:]
try:
    from scripts import build_relocation_kit as kit
finally:
    sys.path[:] = original

trial = kit.trial


def _record(edition="standard"):
    return json.loads((kit.RESULTS / (edition + ".json")).read_text())


@pytest.mark.parametrize("case", ["ready", "replacement", "changed", "alias", "busy", "missing"])
def test_release_cloned_disks_leaves_held_scripts(tmp_path, monkeypatch, case):
    base = tmp_path.resolve()
    directory = base / "autograde-classroom.Abc123"
    directory.mkdir()
    (base / "path").write_text(str(directory) + "\n")
    script = base / "assemble"
    script.write_text("still held")
    assets = [directory / name for name in trial.vm.arm.run.ASSETS]
    for path in assets:
        path.write_bytes(b"image")
    before = {p: (p.stat().st_ino, p.stat().st_size, p.stat().st_mtime_ns) for p in (directory, *assets)}
    last = assets[-1]
    if case == "replacement":
        last.rename(base / "preserved")
        last.write_bytes(b"image")
    elif case == "changed":
        last.write_bytes(b"other image")
    elif case == "alias":
        last.unlink()
        last.symlink_to(script)
    elif case == "missing":
        last.unlink()

    def idle(path):
        assert path in assets
        if case == "busy" and path == last:
            raise trial.verified_builds.StillOpen("held")

    monkeypatch.setattr(trial.verified_builds, "idle", idle)
    if case == "ready":
        assert trial.release_disks(base, before) == 5 * len(assets)
        assert not list(directory.iterdir())
    else:
        with pytest.raises((ValueError, FileNotFoundError)):
            trial.release_disks(base, before)
        assert all(path.is_file() for path in assets[:-1])
    assert script.read_text() == "still held"


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_evidence_corresponds_to_the_exact_release_and_current_validator(edition):
    evidence = _record(edition)
    listing = trial.vm.arm.run.sums(trial.vm._pins("source", edition))
    expected = trial.receipt(evidence["source"], evidence["target"], edition, listing)
    assert (kit.RESULTS / (edition + ".json")).read_bytes() == trial.encode(expected)


@pytest.mark.parametrize("case", [
    "boot", "cert", "transfer", "confirmation", "more_fields", "login", "student", "new_score",
    "previous_best", "backup", "source_zip", "foreign_source", "aliases", "rubric", "physical_host",
    "window", "p95", "internal_https", "bool_int", "rolled_back", "no_interruption", "approval",
])
def test_receipt_rejects_fabricated_results_or_extra_private_fields(case):
    row = _record()
    a, b = row["source"], row["target"]
    replace = b["trial"]["replacement"]
    if case in {"boot", "cert", "transfer", "confirmation"}:
        field = dict(boot="boot_id", cert="issuer_sha256", transfer="transfer_sha256",
                     confirmation="source_check")[case]
        b[field] = a[field] if case in ("boot", "cert") else "a" * 64
    elif case in {"login", "student", "new_score", "previous_best", "backup",
                  "foreign_source", "aliases", "physical_host"}:
        field, value = dict(login=("restored_owner_mfa_login", False), student=("student_sessions_denied", 39),
                            new_score=("resubmission_score", 100), previous_best=("previous_best", 60),
                            backup=("replacement_backup_receipts", 80), foreign_source=("foreign_source_denials", 0),
                            aliases=("separate_database", False), physical_host=("separate_physical_host", True))[case]
        replace[field] = value
    elif case == "more_fields":
        a["trial"]["credentials"] = {"cookie": "synthetic"}
    elif case == "source_zip":
        replace["original"]["sha256"] = "b" * 64
    elif case == "rubric":
        b["trial"]["rubric_enabled"] = True
    elif case == "p95":
        a["trial"]["setup_seconds"]["p95"] = a["trial"]["setup_seconds"]["max"] + 1
    elif case == "window":
        a["trial"]["second"]["max_remaining_seconds"] = 30
    elif case == "internal_https":
        del b["trial"]["routes"][0]["https"]["student_portal"]
    elif case == "bool_int":
        a["trial"]["admission_check_passed"] = 1
    elif case == "rolled_back":
        b["trial"]["source_commit"] = trial.COMMITS[1]
    elif case == "no_interruption":
        a["trial"]["unpublished_on_restart"] = 0
    elif case == "approval":
        b["production_approved"] = True
    with pytest.raises(ValueError):
        trial.validate(a, b, "standard")


def test_guide_has_the_exact_commands_and_only_local_anchors():
    doc = kit.DOC.read_text()
    content = kit.render(doc, kit.WEB.read_text()).decode()
    commands = [html.unescape(item) for item in re.findall(r'<pre[^>]*><code>(.*?)</code></pre>', content, re.S)]
    assert commands == re.findall(r'```bash\n(.*?)\n```', doc, re.S)
    assert len(commands) == 12 and "<script" not in content
    ids = re.findall(r' id="([^"]+)"', content)
    links = re.findall(r' href="([^"]+)"', content)
    assert len(ids) == len(set(ids)) == len(links) == len(kit.STEPS) + 1
    assert set(links) == {"#" + k for k in ids}
    assert "<script" not in kit.render(doc.replace("Ubuntu", "<script>"), kit.WEB.read_text()).decode()


@pytest.mark.parametrize("extra", ["Additional guidance", "```bash\ntrue\n```"])
def test_unexpected_content_before_step_one_is_a_guide_error(extra):
    body = kit.DOC.read_text().replace("## 1. ", extra + "\n\n## 1. ", 1)
    with pytest.raises(ValueError, match="Expected step 1"):
        kit.render(body, kit.WEB.read_text())


def test_issued_offline_files_stay_pinned_when_online_guide_changes(tmp_path, monkeypatch):
    monkeypatch.setattr(trial, "verify", lambda m, k, edition, path: _record(edition))
    content = kit.files(None, None)
    assert b"login-update.md" in (kit.ROOT / "docs/operations/relocation.md").read_bytes()
    assert b"login-update.md" not in content["README.ko.md"]
    assert {name: sha256(raw).hexdigest() for name, raw in content.items()} == _record("delivery")["files"]
    changed = tmp_path.resolve() / "changed.md"
    changed.write_bytes(content["README.ko.md"] + b"\nAdditional guidance\n")
    monkeypatch.setattr(kit, "DOC", changed)
    with pytest.raises(ValueError, match="issued 98d4db2c0858"):
        kit.files(None, None)


def test_delivery_contains_no_scratch_and_rejects_existing_or_changed_files(tmp_path, monkeypatch):
    monkeypatch.setattr(trial, "verify", lambda m, k, edition, path: _record(edition))
    content = kit.files(None, None)
    assert set(content) == {"README.ko.md", "START.html", "relocation.py", "SHA256SUMS"}
    assert content["relocation.py"] == (kit.ROOT / "scripts/portal_installer/relocation.py").read_bytes()
    assert content["README.ko.md"] == kit.DOC.read_bytes()
    for line in content["SHA256SUMS"].decode().splitlines():
        pin, path = line.split("  ")
        assert sha256(content[path]).hexdigest() == pin
    dest = tmp_path.resolve() / "delivery"
    kit.deliver(dest, content, False)
    kit.deliver(dest, content, True)
    with pytest.raises(FileExistsError):
        kit.deliver(dest, content, False)
    extra = dest / "scratch"
    extra.touch()
    with pytest.raises(ValueError):
        kit.deliver(dest, content, True)
    extra.unlink()
    (dest / "README.ko.md").write_bytes(b"changed")
    with pytest.raises(ValueError):
        kit.deliver(dest, content, True)
