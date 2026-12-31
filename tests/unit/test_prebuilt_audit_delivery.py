"""Build an operator handout without trusting or replacing any installation directory."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

from scripts import build_prebuilt_audit as build


@pytest.fixture
def media(tmp_path, monkeypatch):
    base = tmp_path.resolve() / "media"
    kit = base / ("Autograde-Ubuntu-Intake-" + build.RELEASE)
    kit.mkdir(parents=True)
    raw = build.portal.installer._bundle({"installed_check.py": b"pass\n",
                                          "operations_identity.py": b"pass\n",
                                          "extra.py": b"raise Exception\n"})
    (kit / "Classroom.pyz").write_bytes(raw)
    monkeypatch.setattr(build, "RECEIVER", sha256(raw).hexdigest())
    review = base / ("Autograde-Ubuntu-Web-Review-" + build.RELEASE)
    pins = {}
    for edition in ("standard", "google"):
        (review / edition).mkdir(parents=True)
        program = build.portal.installer._bundle({"portal.bin": edition.encode()})
        pins[edition] = sha256(program).hexdigest()
        (review / edition / "Autograde-Web.pyz").write_bytes(program)
    monkeypatch.setattr(build, "TOOLS", pins)
    monkeypatch.setattr(build.portal, "inputs", lambda media, edition: (edition, None))

    def inspect(payload, meta):
        assert payload.decode() == meta
        return {"BUILD_ID": sha256(payload).hexdigest()}
    monkeypatch.setattr(build.portal.prebuilt_files, "inspect", inspect)
    return base


def test_both_editions_never_include_web_payload_installed_code_or_original_receiver_main(media):
    app = build.assemble(media)
    assert app == build.assemble(media)
    with ZipFile(BytesIO(app)) as bundle:
        assert set(bundle.namelist()) == {"__main__.py", "prebuilt_audit.py", "prebuilt_files.py",
                                          "installed_check.py", "operations_identity.py"}
        main = bundle.read("__main__.py")
        for edition in ("standard", "google"):
            assert build.portal.resolve(build.RELEASE).manifests[edition].encode() in main
            assert sha256(edition.encode()).hexdigest().encode() in main


@pytest.mark.parametrize("item", ["standard", "google", "receiver"])
def test_changed_original_is_refused_before_output(media, item):
    path = (next(media.rglob("Classroom.pyz")) if item == "receiver" else
            media / ("Autograde-Ubuntu-Web-Review-" + build.RELEASE) / item / "Autograde-Web.pyz")
    path.write_bytes(path.read_bytes() + b"!")
    target = media.parent / "new"
    with pytest.raises(ValueError):
        build.deliver(media, target, verify=False)
    assert not target.exists()


@pytest.mark.parametrize("item", [build.NAME, "START.html", "SHA256SUMS", "unrelated"])
def test_handout_is_bound_and_never_overwrites(media, item):
    target = media / ("Autograde-Ubuntu-Web-Audit-" + build.RELEASE)
    build.deliver(media, target, verify=False)
    build.deliver(media, target, verify=True)
    assert set(os.listdir(target)) == {build.NAME, "SHA256SUMS", "START.html"}
    assert sha256((target / build.NAME).read_bytes()).hexdigest().encode() in (target / "START.html").read_bytes()
    (target / item).write_bytes(b"changed")
    for verify in (False, True):
        with pytest.raises(ValueError):
            build.deliver(media, target, verify=verify)
        assert (target / item).read_bytes() == b"changed"


def test_no_handout_inside_other_delivery_or_alias_and_no_partial_files(media, monkeypatch):
    target = media.parent / "new"
    alias = media.parent / "alias"
    alias.symlink_to(media, target_is_directory=True)
    before = set(media.parent.iterdir())
    for folder in [media / "foreign", media, alias / "new"]:
        with pytest.raises(ValueError):
            build.deliver(media, folder, verify=False)
    def fail(*args):
        raise OSError("disk full")
    monkeypatch.setattr(build, "compare", fail)
    with pytest.raises(OSError):
        build.deliver(media, target, verify=False)
    assert set(media.parent.iterdir()) == before and not target.exists()
