"""Replacement operators must keep the pre-loss controls of the .61 final-backup tools."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Final backup records use POSIX file ownership and locks", allow_module_level=True)

from scripts import build_receipt_continuity as build
from scripts import build_lookup_continuity as lookup
from scripts.portal_setup import continuity, ide_recovery as ide
from scripts.receipt_source import institution


@pytest.fixture(scope="module")
def media():
    path = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    if not path:
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to the original .62 media")
    return Path(path).resolve(strict=True)


def _unpack(raw):
    with ZipFile(BytesIO(raw)) as z:
        assert len(z.namelist()) == len(set(z.namelist()))
        return {name: z.read(name) for name in z.namelist()}


def test_reject_untrusted_outer_before_parsing_or_writing(tmp_path):
    base = tmp_path.resolve()
    folder = base / build.REPLACEMENT
    folder.mkdir()
    source = folder / (build.REPLACEMENT + ".zip")
    source.write_bytes(b"invalid archive")
    with pytest.raises(ValueError):
        build.build(base, base / "new")
    assert not (base / "new").exists()
    assert source.read_bytes() == b"invalid archive"


@pytest.mark.parametrize("module", build.SOURCES)
def test_only_release_text_is_specialized_in_reviewed_modules(module):
    original = (build.ROOT / f"scripts/portal_setup/{module}.py").read_bytes()
    assert sha256(original).hexdigest() == build.SOURCES[module]
    assert original.count(b".61 ") == 1
    assert build._module(module) == original.replace(b".61 ", b".62 ")


def test_reject_changed_recovery_source(monkeypatch):
    read = build._read

    def changed(path, limit):
        return read(path, limit) + b"\n"

    monkeypatch.setattr(build, "_read", changed)
    with pytest.raises(ValueError):
        build._module("continuity")


def test_operator_and_release_bindings_match_actual_replacement(media):
    files = build.tools(media)
    assert files.keys() == {build.TOOL, build.COPY}
    assert files == build.tools(media)
    outer = (media / build.REPLACEMENT / (build.REPLACEMENT + ".zip")).read_bytes()
    assert sha256(outer).hexdigest() == build.release.REPLACEMENT_ZIP_PIN
    helper = _unpack(outer)[build.PROGRAM]
    assert sha256(helper).hexdigest() == build.release.REPLACEMENT_PIN
    ops = _unpack(helper)[build.OPERATOR]
    assert sha256(ops).hexdigest() == build.release.OPERATIONS_PIN
    original = _unpack(ops)
    del original["__main__.py"]
    for name, main in ((build.TOOL, "continuity_cli"), (build.COPY, "copy_check")):
        parts = _unpack(files[name])
        assert parts.pop("__main__.py") == build._module(main)
        for module in ("continuity", "frozen_source"):
            assert parts.pop(f"scripts/portal_setup/{module}.py") == build._module(module)
        assert parts == original
        assert sha256(parts["archives.sha256"]).hexdigest() == build.release.SUMS_PIN
        assert build.release.VERSION.encode() in parts["scripts/portal_setup/driver.py"]
        for digest in build.release.MANIFESTS.values():
            assert digest.encode() in parts["scripts/portal_setup/operations.py"]


def test_inconsistent_unpacked_helper_or_link_is_not_ignored(media, tmp_path):
    base = tmp_path.resolve()
    target = base / build.REPLACEMENT
    target.mkdir()
    outer = build.REPLACEMENT + ".zip"
    (target / outer).write_bytes((media / build.REPLACEMENT / outer).read_bytes())
    # The pinned ZIP is sufficient without an extracted sibling.
    assert build.tools(base) == build.tools(media)
    sibling = target / build.PROGRAM
    sibling.write_bytes(b"changed")
    with pytest.raises(ValueError):
        build.tools(base)
    sibling.unlink()
    sibling.symlink_to(target / outer)
    with pytest.raises(ValueError):
        build.tools(base)


def test_package_recheck_and_exclusive_publication(media, tmp_path, monkeypatch):
    root = tmp_path.resolve()
    output = root / "kit"
    first = build.build(media, output)
    assert first["release"] == "R10.49.62"
    assert not any(first[k] for k in ("checked", "signed", "production_approved"))
    assert build.build(media, output, check=True) == dict(first, checked=True)
    assert institution.check_final(media, output) == dict(first, checked=True)
    with monkeypatch.context() as patch:
        patch.setattr(institution, "FINAL_BACKUP", "0" * 64)
        with pytest.raises(ValueError):
            institution.check_final(media, output)
    artifacts = {p.name: p.read_bytes() for p in output.iterdir()}
    assert first["sha256"] == {k: sha256(data).hexdigest() for k, data in artifacts.items()}
    outer = artifacts.pop("Autograde-Continuity-R10.49.62.zip")
    assert _unpack(outer) == artifacts
    assert artifacts.keys() == {build.TOOL, build.COPY, "README.md", "CHECKLIST.html", "SHA256SUMS"}
    assert artifacts["README.md"] == (build.ROOT / "docs/operations/final-backup-62.md").read_bytes()
    assert artifacts["CHECKLIST.html"] == (build.ROOT / "scripts/receipt_source/final-review.html").read_bytes()
    listing = artifacts.pop("SHA256SUMS")
    assert listing == "".join(f"{sha256(artifacts[k]).hexdigest()}  {k}\n" for k in sorted(artifacts)).encode()
    (output / build.COPY).write_bytes(b"preserve modified file")
    with pytest.raises(ValueError):
        institution.check_final(media, output)
    with pytest.raises(ValueError):
        build.build(media, output, check=True)
    with pytest.raises(ValueError):
        build.build(media, output)
    assert (output / build.COPY).read_bytes() == b"preserve modified file"

    write = build.receive._write

    def interrupted(path, raw):
        write(path, raw)
        if path.name == build.COPY:
            raise OSError("interrupted")

    monkeypatch.setattr(build.receive, "_write", interrupted)
    with pytest.raises(OSError, match="interrupted"):
        build.build(media, root / "partial")
    assert list(root.iterdir()) == [output]


@pytest.mark.parametrize("arguments", [["--release", "61"], ["--release", "62", "--internal-copy", "new"]])
def test_readonly_check_requires_62_and_no_publication(monkeypatch, arguments, tmp_path):
    from scripts import check_institution_release as command
    monkeypatch.setattr(sys, "argv", ["check", "--media", str(tmp_path), *arguments, "--check-final-backup", "tools"])
    monkeypatch.setattr(command, "verify", lambda *a, **kw: pytest.fail("read before option check"))
    with pytest.raises(SystemExit) as error:
        command.main()
    assert error.value.code == 2 and not list(tmp_path.iterdir())


def _run(tool, *args):
    return subprocess.run([sys.executable, "-ISB", str(tool), *map(str, args)], cwd=tool.parent,
                          stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=20, check=False)


@pytest.mark.parametrize("kit", [build, lookup], ids=["62", "63"])
def test_restore_requires_independent_confirmation_and_rejects_duplicate_options(media, tmp_path, kit):
    app = tmp_path.resolve() / kit.TOOL
    app.write_bytes(kit.tools(media)[kit.TOOL])
    result = _run(app, "--help")
    assert result.returncode == 0 and kit.release.VERSION in result.stdout
    assert kit.release.previous.VERSION not in result.stdout
    base = ("--profile", "classroom.json", "--archive", "archive", "--kits", ".", "--record", "proof")
    pin = ("--record-sha256", "a" * 64)
    for args in (("restore", *base, *pin),
                 ("rehearse", *base, *pin, "--confirm-access-review", "snapshot"),
                 ("restore", *base, *pin, "--confirm-access-review", "a", "--confirm-access-review", "b")):
        reply = _run(app, *args)
        assert reply.returncode == 2 and not reply.stdout and "Traceback" not in reply.stderr
    assert list(app.parent.iterdir()) == [app]


@pytest.mark.parametrize("kit", [build, lookup], ids=["62", "63"])
@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.skipif(sys.version_info[:2] != (3, 12) or os.geteuid() == 0, reason="Owner Python 3.12 CLI")
def test_copy_check_is_bound_to_the_edition_without_claiming_a_restore(media, tmp_path, edition, kit):
    # A transfer digest check can use opaque synthetic archive bytes. No server is installed.
    base = tmp_path.resolve()
    base.chmod(0o700)
    app, profile, archive = base / kit.COPY, base / "classroom.json", base / "backup.tar.gz"
    app.write_bytes(kit.tools(media)[kit.COPY])
    config = dict(schema="autograde.deployment.v1", deployment="institution", platform="ubuntu",
                  installation_id="campus", install_dir=str(base / "server"), google_client_enabled=edition == "google",
                  web_url="https://127.0.0.1:20010", api_url="https://127.0.0.1:20000",
                  runner_image="lab.test/grader@sha256:" + "a" * 64, allowed_cidrs=["127.0.0.1/32"],
                  tls_certificate=str(base / "leaf.pem"), tls_key=str(base / "leaf.key"),
                  instructor_assignment_languages="python", http_server="uvicorn-asgi", course_keys=[])
    profile.write_text(json.dumps(config))
    archive.write_bytes(b"opaque test backup")
    archive.chmod(0o600)
    digest = sha256(archive.read_bytes()).hexdigest()
    sid = "20261227T140501Z-123456789abc"
    ledger = b"synthetic closure record"
    record = dict(schema=continuity.SCHEMA, archive_sha256=digest, snapshot_id=sid,
                  sealed_utc="2026-12-27T14:06:00Z", closure_sha256=sha256(ledger).hexdigest(),
                  official=dict(receipts=3, results=3, published=2),
                  history_counts=dict(assignments=1, submission_receipts=3, material_objects=1,
                                      reference_closures=1, report_templates=1, report_revisions=2),
                  roster_counts=dict.fromkeys(ide.TABLES, 1), ide_history=dict.fromkeys(ide.IDE_COUNTS, 1))

    def witness(release):
        directory = base / release.VERSION
        identity = "campus-" + release.MANIFESTS[edition][:16]
        proof = dict(record, release_sha256=sha256(identity.encode()).hexdigest())
        continuity._publish(directory, proof, ledger)
        return directory, sha256((directory / "proof.json").read_bytes()).hexdigest()

    def check(pair, expected):
        directory, pin = pair
        result = _run(app, "--json", "--profile", profile, "--archive", archive, "--record", directory,
                      "--snapshot-id", sid, "--record-sha256", pin, "--archive-sha256", digest)
        assert result.returncode == int(expected != "matched") and not result.stderr
        reply = json.loads(result.stdout)
        assert reply["code"] == expected and reply["ok"] == (expected == "matched")
        assert reply["release"] == kit.release.VERSION
        assert not any(reply[k] for k in ("latest_data_compared", "restore_tested", "production_approved", "signed"))
        assert not any(secret in result.stdout for secret in (sid, pin, digest, "campus", str(base)))
        assert not (base / "server").exists()

    current = witness(kit.release)
    check(current, "matched")
    check(witness(kit.release.previous), "mismatch")
    profile.write_text(json.dumps(dict(config, google_client_enabled=edition != "google")))
    check(current, "mismatch")
    profile.write_text(json.dumps(config))
    archive.chmod(0o644)
    check(current, "archive")
    archive.chmod(0o600)
    (current[0] / "closures.json").write_bytes(b"changed")
    check(current, "record")
