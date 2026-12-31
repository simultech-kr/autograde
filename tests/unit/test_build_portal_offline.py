"""One sealed installation cache per profile. Use small synthetic originals only."""
from hashlib import sha256
from io import BytesIO
import json
import os
import stat
from types import SimpleNamespace
from zipfile import ZIP_STORED, ZipFile

import pytest

if os.name != "posix":
    pytest.skip("Supplier hosts are Mac and Ubuntu", allow_module_level=True)

from scripts import build_portal_offline as app


def digest(data):
    return sha256(data).hexdigest()


def prepare(tmp_path, monkeypatch, edition="standard", target="macos-arm64"):
    root = tmp_path.resolve()
    media = root / "media"
    output = root / "시험 패키지.pyz"
    runtime = root / "runtime.py"
    runtime.write_bytes(b'CHECK = "@INDEX_SHA256@"\n')
    monkeypatch.setattr(app, "RUNTIME", runtime)
    portal, ref = app.history.source.intake, app.history.ref
    installer = media / portal.PORTAL / portal.server(edition)
    installer.parent.mkdir(parents=True)
    installer.write_bytes(b"Example portal")
    install_pin = digest(installer.read_bytes())
    monkeypatch.setitem(app.history.release.INSTALLERS, (edition, 2), install_pin)
    monkeypatch.setattr(app.history, "_inputs", lambda path: path.samefile(media))
    files = {"SHA256SUMS": b"installer file digests", ref.LOCK: b"node", ref.REQUIREMENTS: b"pip"}
    monkeypatch.setattr(ref, "verified_server", lambda *args: files)
    packages = {}
    content = BytesIO()
    with ZipFile(content, "w") as z:
        z.writestr("dependencies.json", b"original internal QA notes")
        z.writestr("wheels/pytest-1-py3-none-any.whl", b"qa tool")
        for i in range(68 + app.PYTHON[edition]):
            name = f"npm/mod{i}/mod-{i}.tgz" if i < 68 else f"wheels/dep{i}-1-py3-none-any.whl"
            body = ("package " + str(i)).encode()
            z.writestr(name, body)
            pin = digest(body)
            packages[pin] = dict(member=name, sha256=pin, ecosystem="npm" if i < 68 else "pypi")
    bundle = content.getvalue()
    profile = dict(bundle_sha256=digest(bundle), edition=edition, target=target, installer_sha256=install_pin,
                   source_commit=app.history.release.COMMITS[2], lock_sha256=digest(files[ref.LOCK]),
                   requirements_sha256=digest(files[ref.REQUIREMENTS]), dependencies=list(packages),
                   npm=68, python=app.PYTHON[edition])
    index = dict(release=app.history.VERSION, profiles={edition + "-" + target: profile}, packages=packages)
    monkeypatch.setattr(app, "_bundle", lambda *args: (bundle, digest(bundle)))
    monkeypatch.setattr(app, "inventory", lambda path: index)
    return SimpleNamespace(args=(media, edition, target, output), profile=profile, packages=packages,
                           installer=installer, runtime=runtime, files=files, output=output, index=index)


@pytest.mark.parametrize("target", ["macos-arm64", "ubuntu-arm64", "ubuntu-amd64"])
@pytest.mark.parametrize("edition, wheels", [("google", 20), ("standard", 12)])
def test_only_profile_bytes_are_shipped_and_pin_is_bound(tmp_path, monkeypatch, target, edition, wheels):
    kit = prepare(tmp_path, monkeypatch, edition, target)
    receipt = app.build(*kit.args)
    assert receipt["production_approved"] is receipt["redistribution_approved"] is False
    assert (receipt["edition"], receipt["target"], receipt["python"], receipt["npm"]) == (edition, target, wheels, 68)
    assert kit.output.stat().st_size == receipt["bytes"]
    assert stat.S_IMODE(kit.output.stat().st_mode) == 0o600
    assert digest(kit.output.read_bytes()) == receipt["sha256"]
    with ZipFile(kit.output) as z:
        assert z.namelist() == ["__main__.py", "meta.json", *("data/" + p for p in sorted(kit.packages))]
        assert all(m.compress_type == ZIP_STORED and m.external_attr >> 16 == 0o100600 for m in z.infolist())
        raw = z.read("meta.json")
        assert z.read("__main__.py") == kit.runtime.read_bytes().replace(b"@INDEX_SHA256@", digest(raw).encode())
        items = {}
        for pin, expected in kit.packages.items():
            data = z.read("data/" + pin)
            assert digest(data) == pin
            items[pin] = dict(size=len(data), member=expected["member"])
        assert json.loads(raw) == dict(release=app.history.VERSION, target=target, edition=edition,
                                       installer_sha256=digest(kit.installer.read_bytes()),
                                       sums_sha256=digest(kit.files["SHA256SUMS"]), packages=items)
    kit.profile["dependencies"].reverse()
    second = kit.output.with_name("another.pyz")
    assert app.build(*kit.args[:-1], second) == receipt
    assert kit.output.read_bytes() == second.read_bytes()


@pytest.mark.parametrize("issue", ["installer", "installer_sha256", "source_commit", "lock_sha256",
                                     "requirements_sha256", "bundle_sha256", "target", "edition", "release",
                                     "duplicate", "runtime", "mismatch", "payload", "missing", "qa", "links"])
def test_drift_never_publishes_partial_or_mismatched_media(tmp_path, monkeypatch, issue):
    kit = prepare(tmp_path, monkeypatch)
    items = kit.profile["dependencies"]
    if issue == "installer":
        kit.installer.write_bytes(b"different")
    elif issue == "release":
        kit.index["release"] = "old"
    elif issue == "duplicate":
        items[0] = items[1]
    elif issue == "runtime":
        kit.runtime.write_bytes(b"# pin removed")
    elif issue == "mismatch":
        monkeypatch.setattr(app, "_bundle", lambda *args: (b"changed", kit.profile["bundle_sha256"]))
    elif issue == "payload":
        first, second = (kit.packages[p] for p in items[:2])
        first["member"], second["member"] = second["member"], first["member"]
    elif issue == "missing":
        items.pop()
    elif issue == "qa":
        pin = app.QA["pytest"]
        kit.packages[pin] = dict(ecosystem="pypi", member="wheels/pytest-1-py3-none-any.whl", sha256=pin)
        items[-1] = pin
    elif issue == "links":
        kit.installer.symlink_to(kit.installer.rename(kit.installer.with_suffix(".old")))
    else:
        kit.profile[issue] = "different"
    with pytest.raises(ValueError):
        app.build(*kit.args)
    assert not kit.output.exists()
    assert not list(kit.output.parent.glob(".ag-offline-*"))


@pytest.mark.parametrize("issue", ["exists", "symlink", "alias", "appears"])
def test_no_unintended_publication(tmp_path, monkeypatch, issue):
    kit = prepare(tmp_path, monkeypatch)
    output = kit.output
    original = output if issue == "exists" else output.with_name("kept")
    original.write_bytes(b"keep")
    if issue == "alias":
        folder = output.with_name("alias")
        folder.symlink_to(output.parent, target_is_directory=True)
        output = folder / output.name
    elif issue == "symlink":
        output.symlink_to(original)
    elif issue == "appears":
        publish = app._publish

        def race(stage, path):
            path.write_bytes(b"existing")
            publish(stage, path)

        monkeypatch.setattr(app, "_publish", race)
    with pytest.raises((OSError, ValueError)):
        app.build(*kit.args[:-1], output)
    assert original.read_bytes() == b"keep"
    if issue == "appears":
        assert output.read_bytes() == b"existing"
    assert not list(kit.output.parent.glob(".ag-offline-*"))
