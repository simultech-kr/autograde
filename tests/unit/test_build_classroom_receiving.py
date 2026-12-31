"""Role and release bindings of the standalone Python classroom handoff."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest

from scripts import build_classroom_receiving as app


def test_reviewed_manifest_and_audiences():
    raw = app.manifest()
    assert sha256(raw).hexdigest() == "67b4dcc14500cfc1df53f04e4ad56a0b14e6ebdb6588759073be64631a91ae85"
    assert json.loads(raw)["production_approved"] is False
    assert app.VERSIONS == {"instructor": "R10.49.28.1", "student": "R10.49.28.1", "institution": "R10.49.28"}
    for name, (role, _, size, digest) in app.PACKAGES.items():
        assert app.kit.verifier._select(raw, name, role) == dict(
            name=name, audience=role, release=app.VERSIONS[role], size=size, sha256=digest)
        for other in app.VERSIONS.keys() - {role}:
            with pytest.raises(ValueError):
                app.kit.verifier._select(raw, name, other)
    with pytest.raises(ValueError):
        app.kit.delivery_manifest({"student": app.RELEASE}, app.PACKAGES)


def test_author_edition_updates_only_the_professor_archive_and_binds_the_student_receipt():
    original = {r["audience"]: r for r in json.loads(app.manifest())["artifacts"]}
    updated = {r["audience"]: r for r in json.loads(app.manifest(app.AUTHOR_RELEASE))["artifacts"]}
    assert updated["institution"] == original["institution"]
    assert updated["student"] == dict(original["student"], release=app.AUTHOR_RELEASE)
    assert updated["instructor"]["release"] == app.AUTHOR_RELEASE
    assert updated["instructor"]["name"] == f"Autograde-Python-Professor-{app.AUTHOR_RELEASE}.zip"
    assert updated["instructor"]["sha256"] != original["instructor"]["sha256"]


def test_portal_manifest_pins_same_edition_for_all_three_roles():
    assert sha256(app.manifest(app.AUTHOR_RELEASE)).hexdigest() == (
        "8bcf63fbde812910de316cf9b57d18fb6b8c1331d501c90b6f5d74b8a602cd65")
    raw = app.manifest("R10.49.29")
    assert sha256(raw).hexdigest() == "762c16530be98be1f53621853f75802eeb84c1cdca064299eb079a057c722438"
    assert json.loads(raw)["production_approved"] is False
    rows = {r["audience"]: r for r in json.loads(raw)["artifacts"]}
    assert {r["release"] for r in rows.values()} == {"R10.49.29"}
    assert rows["institution"]["name"] == "Autograde-Python-Update-R10.49.29.zip"
    assert rows["instructor"]["name"] == "Autograde-Python-Professor-R10.49.29.zip"
    assert rows["student"]["sha256"] == app.PACKAGES[app.STUDENT][3]


@pytest.fixture()
def root(tmp_path, monkeypatch):
    if os.name != "posix":
        pytest.skip("Release packaging runs on macOS and Ubuntu")
    folder = tmp_path.resolve() / "자료 묶음"
    faculty = BytesIO()
    with ZipFile(faculty, "w") as archive:
        archive.writestr("answers.py", b"PRIVATE-TEST-ANSWERS")
        archive.writestr("lab/bicycle-120/student/" + app.STUDENT, b"STUDENT-HANDOUT")
    files = {app.INSTRUCTOR: faculty.getvalue(), app.STUDENT: b"STUDENT-HANDOUT",
             app.OPERATIONS: b"INSTALLER-EXAMPLE"}
    catalog = {}
    for name, (role, rel, *_) in app.PACKAGES.items():
        file = folder / rel / name
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_bytes(files[name])
        catalog[name] = role, rel, len(files[name]), sha256(files[name]).hexdigest()
    monkeypatch.setattr(app, "PACKAGES", catalog)
    return folder


def test_independent_reader_rebuild_and_tamper(root):
    output = root.parent / "verify"
    pins = app.prepare(root, output)
    assert app.prepare(root, output, check=True) == app.prepare(root, root.parent / "another") == pins
    with pytest.raises(FileExistsError):
        app.prepare(root, output)
    with ZipFile(output / app.TOOL) as tool:
        assert set(tool.namelist()) == {"VERIFY.html", "Autograde-Verify.pyz", "delivery.json", "README.md", "SHA256SUMS"}
        assert set(tool.namelist()) == set(pins) - {app.TOOL}
        for key in tool.namelist():
            data = tool.read(key)
            assert sha256(data).hexdigest() == pins[key]
            assert not any(marker in data for marker in [b"PRIVATE-TEST-ANSWERS", b"INSTALLER-EXAMPLE", b"STUDENT-HANDOUT"])
        page = tool.read("VERIFY.html").decode()
        assert b64encode(app.manifest()).decode() in page
        for role in app.VERSIONS:
            assert page.count('id="' + role + '"') == 1
        assert "@@" not in page and "connect-src 'none'" in page and "default-src 'none'" in page
        for tag in ("style", "script"):
            block, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
            assert f"{tag}-src 'sha256-{b64encode(sha256(block.encode()).digest()).decode()}'" in page
        with ZipFile(BytesIO(tool.read("Autograde-Verify.pyz"))) as cli:
            assert b64encode(app.manifest()) in cli.read("__main__.py")
    (output / "VERIFY.html").write_bytes(b"modified")
    with pytest.raises(ValueError):
        app.prepare(root, output, check=True)


@pytest.mark.parametrize("name", [app.STUDENT, app.INSTRUCTOR, app.OPERATIONS])
@pytest.mark.parametrize("error", ["changed", "absent", "symlink", "hardlink"])
def test_wrong_input_never_makes_an_output(root, name, error):
    file = root / app.PACKAGES[name][1] / name
    if error == "changed":
        data = file.read_bytes()
        file.write_bytes(data[:-1] + bytes([data[-1] ^ 1]))
    if error == "absent":
        file.unlink()
    if error == "symlink":
        original = file.rename(file.with_suffix(".real"))
        file.symlink_to(original)
    if error == "hardlink":
        os.link(file, file.with_suffix(".copy"))
    with pytest.raises(ValueError):
        app.prepare(root, root.parent / "verify")
    assert not (root.parent / "verify").exists()


def test_different_student_file_with_separate_valid_pin_rejected(root, monkeypatch):
    # The selected demo also contains a handout. It must exactly match the standalone one.
    wrong = b"different"
    (root / "student" / app.STUDENT).write_bytes(wrong)
    monkeypatch.setitem(app.PACKAGES, app.STUDENT, ("student", "student", len(wrong), sha256(wrong).hexdigest()))
    with pytest.raises(ValueError, match="학생용 ZIP"):
        app.prepare(root, root.parent / "verify")


@pytest.mark.parametrize("name", [app.STUDENT, app.INSTRUCTOR, app.OPERATIONS])
def test_unsigned_identity_and_separation(root, name):
    output = root.parent / "verify"
    app.prepare(root, output)
    role, rel, *_ = app.PACKAGES[name]
    artifacts = root.parent / "전달 자료"
    artifacts.mkdir()
    target = artifacts / name
    target.write_bytes((root / rel / name).read_bytes())

    def run(audience, *options):
        return subprocess.run([sys.executable, "-ISB", output / "Autograde-Verify.pyz", "--directory",
                               artifacts, "--audience", audience, *options], capture_output=True,
                              cwd=root.parent, timeout=10)

    assert run(role).returncode == 2  # No silent fallback to unsigned mode.
    args = ["--contents-only"]
    result = run(role, *args)
    assert result.returncode == 0 and "발행자 미확인" in result.stdout.decode()
    assert app.VERSIONS[role] in result.stdout.decode()
    assert run(role, *args, "--audience", role).returncode == 2
    assert run(role, *args, "--signature", artifacts / "ignored.sig").returncode == 2
    for other in app.VERSIONS.keys() - {role}:
        assert run(other, *args).returncode == 1
    (artifacts / "other.zip").write_bytes(b"unexpected")
    assert run(role, *args).returncode == 1
    assert not any(root.parent.glob("*receipt*"))


def test_builder_fails_without_proof_and_rejects_duplicate_flags(root):
    dest = root.parent / "output"
    with pytest.raises(OSError):
        app.stage(root, dest, audience="institution", signature=root / "absent.sig",
                  public_key=root / "absent.pub", fingerprint="none")
    assert not dest.exists()
    with pytest.raises(SystemExit):
        app.main(["prepare", "--folder", str(root), "--folder", str(root), "--output", str(dest)])
    assert not dest.exists()


@pytest.fixture()
def author(root, monkeypatch):
    # Only the instructor package changes. Identical student or operations bytes
    # must not authorize reuse of a signature on the previous manifest.
    data = (root / app.INSTRUCTOR).read_bytes()
    monkeypatch.setattr(app, "AUTHOR_PIN", (len(data), sha256(data).hexdigest()))
    selection = app.catalog(app.AUTHOR_RELEASE)
    (root / selection.instructor).write_bytes(data)
    return selection


def test_edition_must_be_pinned_and_explicit(root, author, capsys):
    output = root.parent / "author-verify"
    args = ["prepare", "--folder", str(root), "--output", str(output), "--edition", app.AUTHOR_RELEASE]
    with pytest.raises(SystemExit):
        app.main([*args, "--edition", app.RELEASE])
    with pytest.raises(SystemExit):
        app.main([*args[:-1], "unknown"])
    assert not output.exists()
    app.main(args)
    result = json.loads(capsys.readouterr().out)
    assert result["versions"] == {"instructor": app.AUTHOR_RELEASE, "student": app.AUTHOR_RELEASE,
                                  "institution": "R10.49.28"}
    assert author.tool in result["verifiers"] and app.TOOL not in result["verifiers"]
    assert result["production_approved"] is result["signed"] is False
    assert (output / "delivery.json").read_bytes() == app.manifest(app.AUTHOR_RELEASE) != app.manifest()
    assert app.prepare(root, output, edition=app.AUTHOR_RELEASE, check=True) == result["verifiers"]
    with pytest.raises(ValueError):
        app.prepare(root, output, check=True)
    for name in ("README.md", "VERIFY.html"):
        page = (output / name).read_text()
        assert app.CUSTOM_HELP in page and app.RELEASE not in page
    assert author.instructor in (output / "README.md").read_text()
    (root / author.instructor).unlink()
    with pytest.raises(ValueError, match=app.AUTHOR_RELEASE):
        app.prepare(root, root.parent / "missing", edition=app.AUTHOR_RELEASE)
    with pytest.raises(ValueError):
        app.manifest("unknown")


@pytest.mark.parametrize("filename", [app.STUDENT, "Autograde-Student-Addition-deadbeef01.zip"])
def test_custom_lesson_never_accepted_as_stock_or_replaced_by_stock(root, author, filename):
    readers = root.parent / "author-verify"
    app.prepare(root, readers, edition=app.AUTHOR_RELEASE)
    source = root.parent / "custom"
    source.mkdir()
    (source / filename).write_bytes(b"custom")
    result = subprocess.run([sys.executable, "-ISB", readers / "Autograde-Verify.pyz", "--directory", source,
                             "--audience", "student", "--contents-only"],
                            capture_output=True, cwd=root.parent, timeout=10)
    assert result.returncode == 1
    assert app.CUSTOM_HELP in result.stderr.decode()
    assert "원본을 다시 받으세요" not in result.stderr.decode()
    assert list(source.iterdir()) == [source / filename]
    assert (source / filename).read_bytes() == b"custom"


@pytest.fixture()
def portal(root, monkeypatch):
    selection = app.catalog(app.PORTAL_RELEASE)
    for name, pin, data in ((selection.instructor, "PORTAL_PROFESSOR_PIN", (root / app.INSTRUCTOR).read_bytes()),
                            (app.UPDATE, "UPDATE_PIN", b"synthetic institution update")):
        (root / name).write_bytes(data)
        monkeypatch.setattr(app, pin, (len(data), sha256(data).hexdigest()))
    return app.catalog(app.PORTAL_RELEASE)


def test_explicit_portal_reader_uses_update_instructions_and_rejects_previous_server(root, portal, capsys):
    dest = root.parent / "portal-verify"
    args = ["prepare", "--folder", str(root), "--output", str(dest)]
    (root / app.OPERATIONS).unlink()
    with pytest.raises(SystemExit):
        app.main(args)  # no edition guessing when the only server available is .29
    assert not dest.exists()
    app.main([*args, "--edition", app.PORTAL_RELEASE])
    result = json.loads(capsys.readouterr().out)
    assert result["signed"] is result["production_approved"] is False
    assert portal.tool in result["verifiers"]
    assert app.prepare(root, dest, check=True, edition=app.PORTAL_RELEASE) == result["verifiers"]
    for name in ("README.md", "VERIFY.html"):
        text = (dest / name).read_text()
        assert app.UPDATE_HELP in text and app.CUSTOM_HELP in text
        assert "R10.49.28" not in text and "운영 ZIP" not in text
    assert f"`{app.UPDATE}` | `README.md`" in (dest / "README.md").read_text()
    assert b64encode(app.manifest(app.PORTAL_RELEASE)) in (dest / "VERIFY.html").read_bytes()
    (root / app.UPDATE).write_bytes(b"INSTALLER-EXAMPLE")
    with pytest.raises(ValueError, match="Autograde-Python-Update"):
        app.prepare(root, root.parent / "mixed", edition=app.PORTAL_RELEASE)
    assert not (root.parent / "mixed").exists()


@pytest.mark.skipif(not Path("/usr/bin/ssh-keygen").is_file(), reason="OpenSSH required")
def test_portal_signed_handoff_and_offline_receipts_are_role_and_release_specific(root, portal):
    # Ephemeral fixture key and synthetic ZIPs only. Identical student bytes
    # cannot carry an older signature into a new three-audience handoff.
    def ssh(*args, data=None):
        return subprocess.run(["/usr/bin/ssh-keygen", *args], cwd=root, input=data, check=True,
                              capture_output=True, timeout=10, env={"HOME": str(root), "LC_ALL": "C"}).stdout

    ssh("-q", "-t", "ed25519", "-N", "", "-C", "fixture", "-f", "fixture")
    proof = root / "delivery.json.sig"
    auth = dict(signature=proof, public_key=root / "fixture.pub", fingerprint=ssh("-lf", "fixture.pub").decode().split()[1])
    tool = root.parent / "verify"
    app.prepare(root, tool, edition=app.PORTAL_RELEASE)
    for edition in (app.RELEASE, app.PORTAL_RELEASE):
        proof.write_bytes(ssh("-Y", "sign", "-n", app.kit.NAMESPACE, "-f", "fixture", data=app.manifest(edition)))
        if edition == app.RELEASE:
            with pytest.raises(ValueError, match="서명"):
                app.stage(root, root.parent / "stale", audience="student", edition=app.PORTAL_RELEASE, **auth)
            assert not (root.parent / "stale").exists()
    for name, (audience, *_) in portal.packages.items():
        handoff = root.parent / audience
        result = app.stage(root, handoff, audience=audience, edition=app.PORTAL_RELEASE, **auth)
        assert result["files"] == [name] and result["production_approved"] is False
        files = handoff / "artifacts"
        assert list(files.iterdir()) == [files / name]
        base = [sys.executable, "-ISB", tool / "Autograde-Verify.pyz", "--audience", audience, "--directory", files]

        def check(*opts):
            return subprocess.run([*base, *opts], cwd=handoff, capture_output=True, timeout=10, text=True)

        receipt = handoff / "receipt.json"
        assert check().returncode == 2
        unsigned = check("--contents-only")
        assert unsigned.returncode == 0 and "발행자 미확인" in unsigned.stdout and not receipt.exists()
        signed = check("--signature", "delivery.json.sig", "--public-key", "publisher.pub",
                       "--fingerprint", auth["fingerprint"], "--receipt", receipt)
        assert signed.returncode == 0, signed.stderr
        record = json.loads(receipt.read_bytes())
        assert record["audience"] == audience and record["release"] == app.PORTAL_RELEASE
        assert record["signature_verified"] is True and record["production_approved"] is False
