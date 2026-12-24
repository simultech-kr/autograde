"""Verify the boundary between pinned build inputs and the offline release."""
from base64 import b64encode
from hashlib import sha512
import io
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import mac_trial_supplement as attach, mac_trial_sources as sources
finally:
    sys.path.pop(0)


def bundle(items):
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode="w:gz") as tar:
        for name, data in items:
            member = tarfile.TarInfo(name)
            if data is None:
                member.type, member.linkname = tarfile.SYMTYPE, "../outside"
                tar.addfile(member)
            else:
                member.size = len(data)
                tar.addfile(member, io.BytesIO(data))
    return stream.getvalue()


@pytest.mark.parametrize("case", ["ok", "duplicate", "changed", "version", "symlink", "empty", "bad-sri"])
def test_locked_package_and_original_member_are_verified_before_publishing(monkeypatch, case):
    meta = dict(name="wrong" if case == "changed" else "punycode", version="1.2.3" if case != "version" else "1.2.4")
    items = [("package/package.json", sources.encode(meta)),
             ("package/LICENSE-MIT.txt", b"  " if case == "empty" else b"original\r\n")]
    if case == "duplicate":
        items.append(items[-1])
    if case == "symlink":
        items.append(("package/other", None))
    data = bundle(items)
    sri = "sha512-" + b64encode(sha512(data).digest()).decode()
    monkeypatch.setattr(sources, "_fetch", lambda _: data if case != "bad-sri" else b"wrong bytes")
    args = ("punycode", "1.2.3", sri, False)
    if case != "ok":
        with pytest.raises(ValueError):
            sources._npm(args)
    else:
        name, version, babel, ref, notice = sources._npm(args)
        assert (name, version, babel) == ("punycode", "1.2.3", False)
        assert ref["member"] == "package/LICENSE-MIT.txt" and ref["sha256"] == sources.digest(data)
        assert notice == b"original\r\n"


@pytest.fixture
def markers(monkeypatch):
    packages = {}
    for name, empty, guard in (("client-only", "index.js", "error.js"), ("server-only", "empty.js", "index.js")):
        files = {"package.json": sources.encode(dict(name=name, version="0.0.1", license="MIT")),
                 empty: b"", guard: b"mock " + name.encode()}
        tree = {k: sources.digest(v) for k, v in files.items()}
        monkeypatch.setitem(sources.MARKERS, name, sources.digest(sources.encode(tree)))
        packages[name] = files
    return packages


@pytest.mark.parametrize("name", ("client-only", "server-only"))
@pytest.mark.parametrize("case", ["ok", "duplicate", "changed", "renamed", "empty-changed", "missing",
                                  "extra", "prefix", "symlink", "large"])
def test_marker_proof_is_independent_of_archive_integrity(monkeypatch, markers, name, case):
    items = [("package/" + k, v) for k, v in markers[name].items()]
    if case == "duplicate":
        items.append(items[1])
    if case == "changed":
        items[2] = (items[2][0], b"modified")
    if case == "renamed":
        items[2] = ("package/renamed.js", items[2][1])
    if case == "empty-changed":
        items[1] = (items[1][0], b" ")
    if case == "missing":
        items.pop(1)
    if case == "extra":
        items.append(("package/LICENSE", b"unexpected"))
    if case == "prefix":
        items[1] = (items[1][0].removeprefix("package/"), b"")
    if case == "symlink":
        items[1] = (items[1][0], None)
    if case == "large":
        items[2] = (items[2][0], b"a" * 1025)
    raw = bundle(items)
    monkeypatch.setattr(sources, "_fetch", lambda _: raw)
    sri = "sha512-" + b64encode(sha512(raw).digest()).decode()
    args = (name, "0.0.1", sri, False)
    if case != "ok":
        with pytest.raises(ValueError):
            sources._npm(args)
    else:
        _, _, _, ref, notice = sources._npm(args)
        assert notice is None and ref["member"] == "package/package.json"
        assert ref["sha256"] == sources.digest(raw)


def test_only_exact_license_section_is_selected_and_no_license_invented():
    data = b"\n" * 61 + b"License\nCopyright\nPermission is hereby granted\nTHE SOFTWARE.\n\n[rfc]: link"
    assert sources._excerpt("data-uri-to-buffer", data) == data[61:].partition(b"\n[rfc]:")[0]
    for changed in [data[1:], data.replace(b"Copyright", b"short"), data + b"\n[rfc]: two"]:
        with pytest.raises(ValueError):
            sources._excerpt("data-uri-to-buffer", changed)


@pytest.mark.parametrize("case", ["ok", "escaped", "symlink", "bad-receipt", "wrong-text", "missing"])
def test_offline_input_verification_fails_closed_without_fetch(tmp_path, monkeypatch, case):
    path = tmp_path / "source.txt"
    receipt = tmp_path / sources.RECEIPT
    target = "../source.txt" if case == "escaped" else path.name
    raw = sources.encode({"hashes": {target: sources.digest(b"original")}})
    receipt.write_bytes(raw if case != "bad-receipt" else b"{}")
    monkeypatch.setattr(sources, "PIN", sources.digest(raw))
    monkeypatch.setattr(sources, "_fetch", lambda _: pytest.fail("unexpected network request"))
    if case == "symlink":
        actual = tmp_path / "actual"
        actual.write_bytes(b"original")
        path.symlink_to(actual)
    elif case != "missing":
        path.write_bytes(b"changed" if case == "wrong-text" else b"original")
    if case == "ok":
        assert sources.inputs(tmp_path) == {sources.RECEIPT: raw, path.name: b"original"}
    else:
        with pytest.raises(ValueError):
            sources.inputs(tmp_path)


@pytest.mark.parametrize("case", ["ok", "missing", "extra", "different", "modified-index"])
def test_each_bundled_typeface_is_checked_even_if_the_wheel_is_repacked(monkeypatch, case):
    font = b"x" * 80340
    monkeypatch.setattr(sources, "FONT", sources.digest(font))
    wheel = io.BytesIO()
    with ZipFile(wheel, "w") as inner:
        for number, name in enumerate(sorted(attach.ICONS)):
            if case == "missing" and not number:
                continue
            inner.writestr(name, b"y" * len(font) if case == "different" and number == 1 else font)
        if case == "extra":
            inner.writestr("other.ttf", font)
    raw = wheel.getvalue()
    index = {attach.WHEEL: ["0" * 64 if case == "modified-index" else sources.digest(raw), False]}
    with ZipFile(io.BytesIO(), "w") as archive:
        archive.writestr(attach.WHEEL, raw)
        if case == "ok":
            attach._font(archive, index)
        else:
            with pytest.raises(ValueError):
                attach._font(archive, index)


@pytest.mark.parametrize("case", ["ok", "changed", "altered-copy", "missing", "other-path", "other-package",
                                  "repinned-next", "repinned-both", "standalone-data", "client-data", "server-data"])
def test_web_bundle_covers_content_paths_and_marker_copy(monkeypatch, markers, case):
    names = list(markers) + [f"pkg-{i}" for i in range(14)]
    tree = {k: sources.digest(k.encode()) for k in [f"{name}/package.json" for name in names] +
            [f"pkg-0/{i}.js" for i in range(99)]}
    if case == "repinned-next":
        markers["server-only"]["index.js"] = b"changed"
    if case == "repinned-both":
        markers["client-only"]["error.js"] = b"changed"
    packed = {name + "/" + k: v for name, files in markers.items() for k, v in files.items()}
    tree.update({k: sources.digest(v) for k, v in packed.items()})
    monkeypatch.setattr(attach, "TREE", sources.digest(sources.encode(tree)))
    index = {attach.BASE + k: [v, False] for k, v in tree.items()}
    index.update({attach.MODULES + k: [v, False] for k, v in tree.items() if k.startswith("client-only/")})
    rows = [dict(name=n, group="next", source=attach.BASE + n + "/package.json") for n in names]
    rows.append(dict(name="client-only", group="npm", source=attach.MODULES + "client-only/package.json"))
    if case == "changed":
        index[attach.BASE + "pkg-0/13.js"][0] = "0" * 64
    if case == "altered-copy":
        index[attach.MODULES + "client-only/index.js"][0] = "0" * 64
    if case == "missing":
        index.pop(attach.BASE + "client-only/error.js")
    if case == "other-path":
        rows[-1]["source"] = rows[0]["source"]
    if case == "other-package":
        rows[-1].update(name="server-only", source=attach.MODULES + "server-only/package.json")
    damaged = {"standalone-data": attach.MODULES + "client-only/index.js",
               "client-data": attach.BASE + "client-only/error.js",
               "server-data": attach.BASE + "server-only/empty.js"}.get(case)
    with ZipFile(io.BytesIO(), "w") as archive:
        for key, value in packed.items():
            for root in ([attach.BASE, attach.MODULES] if key.startswith("client-only/") else [attach.BASE]):
                archive.writestr(root + key, b"changed" if root + key == damaged else value)
        if case == "ok":
            attach._web(archive, index, rows)
        else:
            with pytest.raises(ValueError):
                attach._web(archive, index, rows)
