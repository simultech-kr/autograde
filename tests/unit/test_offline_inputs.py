"""Small stand-ins for immutable media, plus cross-checks against the signed-off input digests."""
from dataclasses import replace
from hashlib import sha256, sha512
from io import BytesIO
import os
from stat import S_IMODE
from zipfile import ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu host file and directory protections", allow_module_level=True)

from scripts.portal_installer import offline_inputs as offline


def test_release_pins_agree_with_approved_builders():
    from scripts import build_retry_field as trial, classroom_trial
    from scripts.portal_installer import field_cache
    from scripts.portal_update import retry_release

    assert offline.RELEASE == trial.RELEASE == "08ca712571a0"
    assert offline.ARCHIVES == trial.app.PINS
    assert offline.SERVERS == retry_release.ARCHIVES
    assert offline.CHECKERS == trial.PINS
    assert offline.GRADERS == classroom_trial.GRADERS
    assert offline.IMAGES == classroom_trial.IMAGES
    assert offline.PACKAGES == {key: row["packages.zip"] for key, row in field_cache.PINS.items()}


def _zip(files):
    data = BytesIO()
    with ZipFile(data, "w") as z:
        for name, body in files.items():
            z.writestr(name, body)
    return data.getvalue()


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    root = tmp_path.resolve()

    def pin(group, name, body):
        monkeypatch.setitem(group, name, sha256(body).hexdigest())
        return body

    def pair(edition="standard", arch="arm64"):
        archive = root / f"Autograde-Portal-{edition}.zip"
        checker = root / f"Autograde-Check-ubuntu-{arch}.pyz"
        trap = b'raise SystemExit("Media must never run")'
        server = pin(offline.SERVERS, edition, edition.encode())
        archive.write_bytes(pin(offline.ARCHIVES, edition, _zip({
            "__main__.py": trap, edition + ".tar.gz": server,
        })))
        cache = pin(offline.PACKAGES, arch, _zip({
            "wheels/h11-0.16.0-py3-none-any.whl": arch.encode(), "npm/@pkg/scoped.tgz": b"abc",
        }))
        checker.write_bytes(pin(offline.CHECKERS, arch, _zip({
            "__main__.py": trap, "target": arch.encode(), "packages.zip": cache,
            "grader.pyz": pin(offline.GRADERS, arch, b"grader " + arch.encode()),
            "qa/pytest-8.4.2-py3-none-any.whl": b"test-only", "code.json": b"{}",
        })))
        return archive, checker

    return pair


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("arch", ["arm64", "amd64"])
def test_sealed_snapshot_contains_only_runtime_cache(inputs, edition, arch):
    archive, checker = inputs(edition, arch)
    payload = offline.load(archive, checker)
    assert payload.arch == arch and payload.edition == edition
    assert payload.archive_sha256 == offline.ARCHIVES[edition]
    assert payload.checker_sha256 == offline.CHECKERS[arch]
    pin = offline.IMAGES[arch]
    assert payload.image == f"docker.io/library/autograde-kit-python-312-{pin[:16]}@sha256:{pin}"
    assert payload.server == edition.encode() and payload.grader == b"grader " + arch.encode()
    assert "test-only" not in repr(payload)
    archive.unlink()
    checker.unlink()
    out = archive.parent / "설치 전용"
    assert payload.extract_cache(out) is None
    key = sha512(b"abc").hexdigest()
    assert {p.relative_to(out).as_posix(): p.read_bytes() for p in out.rglob("*") if p.is_file()} == {
        "wheels/h11-0.16.0-py3-none-any.whl": arch.encode(),
        f"npm/_cacache/content-v2/sha512/{key[:2]}/{key[2:4]}/{key[4:]}": b"abc",
    }
    assert all(not S_IMODE(p.stat().st_mode) & 0o077 for p in (out, *out.rglob("*")))


@pytest.mark.parametrize("target", [0, 1])
@pytest.mark.parametrize("error", ["bytes", "invalid", "link", "hardlink", "parent", "rename", "dotdot"])
def test_rejects_unreviewed_or_aliased_media(inputs, target, error):
    paths = list(inputs())
    path = paths[target]
    if error == "bytes":
        raw = path.read_bytes()
        path.write_bytes(raw[:-1] + bytes([raw[-1] ^ 1]))
    elif error == "invalid":
        path.write_bytes(b"not a ZIP")
    elif error == "link":
        path.symlink_to(path.rename(path.with_name("original")))
    elif error == "hardlink":
        os.link(path, path.with_name("other"))
    elif error == "parent":
        alias = path.parent / "alias"
        alias.symlink_to(path.parent, target_is_directory=True)
        paths[target] = alias / path.name
    elif error == "rename":
        wrong = ("Autograde-Portal-google.zip", "Autograde-Check-ubuntu-amd64.pyz")[target]
        paths[target] = path.rename(path.with_name(wrong))
    else:
        paths[target] = path.parent / "absent" / ".." / path.name
    with pytest.raises(ValueError):
        offline.load(*paths)


@pytest.mark.parametrize("table,slot", [("SERVERS", "standard"), ("GRADERS", "arm64"), ("PACKAGES", "arm64")])
def test_inconsistent_outer_and_inner_pins_are_not_accepted(inputs, monkeypatch, table, slot):
    paths = inputs()
    monkeypatch.setitem(getattr(offline, table), slot, "0" * 64)
    with pytest.raises(ValueError):
        offline.load(*paths)


@pytest.mark.parametrize("case", ["existing", "alias", "alias-parent", "relative", "dotdot", "package", "cpu"])
def test_never_reuses_cache_or_modifies_an_alias(inputs, case):
    paths = inputs()
    root = paths[0].parent
    payload = offline.load(*paths)
    out = root / "new"
    private = root / "private"
    private.mkdir()
    (private / "protected").write_text("keep")
    if case == "existing":
        out = private
    elif case == "alias":
        out.symlink_to(private, target_is_directory=True)
    elif case == "alias-parent":
        out.symlink_to(private, target_is_directory=True)
        out = out / "unexpected"
    elif case == "relative":
        out = type(root)("relative")
    elif case == "dotdot":
        out = private / ".."
    elif case == "package":
        payload = replace(payload, _packages=b"changed")
    else:
        payload = replace(payload, arch="amd64")
    before = set(root.rglob("*"))
    with pytest.raises((ValueError, FileExistsError)):
        payload.extract_cache(out)
    assert before == set(root.rglob("*")) and (private / "protected").read_text() == "keep"


@pytest.mark.parametrize("name", [
    "wheels/school_autograde-1.whl", "wheels/pytest-8.whl", "qa/example.whl", "wheels/h11-../../escape.whl",
    "wheels/h11-bad\\escape.whl", "scripts/bootstrap.py", "server.tar.gz", "grader.pyz",
])
def test_rejects_application_and_test_payloads_in_runtime_wheels(name):
    with pytest.raises(ValueError):
        offline._dependency_path(name, b"")
