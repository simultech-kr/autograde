"""Only a reviewed dependency subset may differ between full and classroom installers."""
from dataclasses import astuple, replace
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_mac_classroom_runtime as app
finally:
    sys.path.pop(0)

CLI = app.MODULES + "next/dist/bin/next"
REQUIRED = app.MODULES + "next/dist/server.js"
TRACE = app.WEB + ".next/next-server.js.nft.json"


def fixture_files():
    data = {CLI: b"next", REQUIRED: b"server", app.MODULES + "next/package.json": b"{}",
            TRACE: app.encoded(dict(version=1, files=["../node_modules/next/dist/server.js"])),
            app.MODULES + "unused/test.js": b"development",
            app.MODULES + "sharp/cpu.js": b"native",
            app.MODULES + "next/dist/compiled/@vercel/og/yoga.wasm": b"wasm",
            "notices/sample.txt": b"license", "wheels/empty.whl": b"placeholder"}
    for excluded in app.BLOCKED:
        data[app.MODULES + app.COMPILED + excluded + "/package.json"] = b"{}"
    return data


def archive(files, **changes):
    raw = BytesIO()
    index = {k: [app.digest(v), k == CLI] for k, v in files.items()}
    body = app.encoded(index)
    with ZipFile(raw, "w") as z:
        for k, v in files.items():
            z.writestr(k, v)
        z.writestr("index.json", body)
        z.writestr("__main__.py", app._program(body, changes.get("template")) + changes.get("extra", b""))
    return raw.getvalue(), index


@pytest.fixture
def profile(monkeypatch):
    monkeypatch.setattr(app, "cli_files", lambda: {CLI})


def test_next_start_includes_apple_arm_compiler_and_webpack_aliases():
    selected = app.cli_files()
    assert CLI in selected and len(selected) == 116
    assert any(x.endswith("next-swc.darwin-arm64.node") for x in selected)
    assert any(x.endswith("/webpack-lib.js") for x in selected)


def test_current_and_archived_pins_are_distinct():
    assert app.RELEASE == app.notices.VERSION == app.install.VERSION == "10.49.2"
    assert set(app.ARCHIVED) == {"10.49.0", "10.48.1", "10.48.0", "10.47.0", "10.46.1"}
    pins = {app.ORIGINAL, app.CLASSROOM, app.SCOPE_PIN}
    for archive_pins in app.ARCHIVED.values():
        pins.update(astuple(archive_pins))
    assert len(pins) == 3 + 5 * len(app.ARCHIVED)
    assert all(len(pin) == 64 and bytes.fromhex(pin).hex() == pin for pin in pins)


def test_exact_content_and_license_scope(profile):
    files = fixture_files()
    data, index = archive(files)
    with ZipFile(BytesIO(data)) as z:
        new, receipt = app.derive(z, index)
        for name in ("notices/sample.txt", "wheels/empty.whl", TRACE, CLI, REQUIRED,
                     app.MODULES + "next/package.json", app.MODULES + "sharp/cpu.js",
                     app.MODULES + "next/dist/compiled/@vercel/og/yoga.wasm"):
            assert new[name] == index[name]
        assert receipt["omitted"]["files"] == 6 and new[app.SCOPE][0] == app.digest(app.encoded(receipt))
        assert receipt["runtime"]["files"] == 5
        assert not receipt["license_review_complete"] and not receipt["production_approved"]
        assert not any("unused" in n for n in new)


@pytest.mark.parametrize("path", ["../../../escape", "/private/file", "../node_modules/missing",
                                  "../node_modules/next/dist/compiled/client-only/package.json", "a\\b", None])
def test_unsafe_or_changed_traces_stop_build(profile, path):
    files = fixture_files()
    files[TRACE] = app.encoded(dict(version=1, files=[path]))
    data, index = archive(files)
    with ZipFile(BytesIO(data)) as z, pytest.raises(ValueError):
        app.derive(z, index)


def test_incorrect_input_and_overwrite_fail_closed(tmp_path):
    source, dest = tmp_path / "input.pyz", tmp_path / "output.pyz"
    source.write_bytes(b"fake pyz")
    with pytest.raises(ValueError, match="SHA-256"):
        app.build(source, dest)
    assert not dest.exists()
    dest.write_bytes(b"keep")
    with pytest.raises(ValueError):
        app.build(source, dest)
    assert dest.read_bytes() == b"keep"


def test_pinned_parent_verified_before_packaging_and_every_member_is_checked(tmp_path, profile, monkeypatch):
    original = tmp_path.resolve() / "full.pyz"
    compact = original.with_name("compact.pyz")
    files = fixture_files()
    files[app.MODULES + "unused/test.js"] = os.urandom(16384)
    data, index = archive(files)
    original.write_bytes(data)
    monkeypatch.setattr(app, "ORIGINAL", app.digest(data))
    with ZipFile(original) as z:
        expected, scope = app.derive(z, index)
    checked = []
    monkeypatch.setattr(app, "SCOPE_PIN", app.digest(app.encoded(scope)))
    expected_file = BytesIO()
    with ZipFile(expected_file, "x") as z:
        for name in sorted(expected):
            app._write(z, name, app.encoded(scope) if name == app.SCOPE else files[name])
        app._write(z, "index.json", app.encoded(expected))
        app._write(z, "__main__.py", app._program(app.encoded(expected)))
    monkeypatch.setattr(app, "CLASSROOM", app.digest(expected_file.getvalue()))
    monkeypatch.setattr(app.runtime, "verify", lambda index: None)
    monkeypatch.setattr(app.compat, "audit_payload", lambda *args: None)
    monkeypatch.setattr(app.notices, "verify", lambda z, contents: checked.append(contents))
    assert app.build(original, compact) == app.build(original, compact, verify=True)
    with ZipFile(compact) as z:
        assert app.verify_derived(z, expected, original) == scope
        altered = dict(expected)
        del altered["notices/sample.txt"]
        with pytest.raises(ValueError):
            app.verify_derived(z, altered, original)
        changed = {n: z.read(n) for n in expected}
    assert checked == [index] * 4
    compact.write_bytes(expected_file.getvalue() + b"trailing-bytes")
    with pytest.raises(ValueError, match="SHA-256"):
        app.build(original, compact, verify=True)
    for changed_file in ("notices/sample.txt", REQUIRED, app.SCOPE):
        # A replacement index and entry point cannot legitimize modified files.
        altered = dict(changed)
        altered[changed_file] += b"!"
        compact.write_bytes(archive(altered)[0])
        with pytest.raises(ValueError):
            app.build(original, compact, verify=True)
    compact.write_bytes(archive(changed, extra=b"print(0)")[0])
    with pytest.raises(ValueError):
        app.build(original, compact, verify=True)


@pytest.mark.parametrize("release", list(app.ARCHIVED))
def test_archive_inspection_never_allows_a_new_package_or_the_current_entry(tmp_path, profile, monkeypatch, release):
    original = tmp_path.resolve() / "old.pyz"
    compact = original.with_name("old-compact.pyz")
    template = b"archived bootstrap " + release.encode() + b" " + app.install.INDEX.encode()
    files = fixture_files()
    files[app.MODULES + "unused/test.js"] = os.urandom(32768)
    raw, index = archive(files, template=template)
    original.write_bytes(raw)
    pins = replace(app.ARCHIVED[release], original=app.digest(raw),
                   entry=app.digest(app._program(app.encoded(index), template)),
                   notices=app.digest(app.encoded({"notices/sample.txt": index["notices/sample.txt"]})))
    monkeypatch.setitem(app.ARCHIVED, release, pins)
    with ZipFile(original) as parent:
        selected, scope = app.derive(parent, index, release=release)
    retained = {k: app.encoded(scope) if k == app.SCOPE else files[k] for k in selected}
    compact_raw, small = archive(retained, template=template)
    assert small == selected
    compact.write_bytes(compact_raw)
    pins = replace(pins, classroom=app.digest(compact_raw), scope=app.digest(app.encoded(scope)))
    monkeypatch.setitem(app.ARCHIVED, release, pins)
    checked = []
    monkeypatch.setattr(app.runtime, "verify", checked.append)
    monkeypatch.setattr(app.compat, "audit_payload", lambda *args: None)
    monkeypatch.setattr(app.notices, "verify", lambda *args: pytest.fail("must not regenerate an archived notice"))
    monkeypatch.setattr(app, "TemporaryDirectory", lambda *args, **kwargs: pytest.fail("inspection must be read only"))
    result = app.build(original, compact, verify=True)
    assert result["release"] == release and result["original_sha256"] == pins.original
    assert result["sha256"] == pins.classroom and checked == [index, selected]
    assert not result["license_review_complete"] and not result["production_approved"]
    new = original.with_name("new.pyz")
    with pytest.raises(ValueError, match="SHA-256"):
        app.build(original, new)
    assert not new.exists()
    with ZipFile(compact) as small_archive, pytest.raises(ValueError, match="SHA-256"):
        app.verify_derived(small_archive, small, original)
    # Pinning a different compact archive cannot let it select the current
    # installer template or bypass the original's independently pinned notices.
    wrong, _ = archive(retained)
    compact.write_bytes(wrong)
    with pytest.raises(ValueError, match="SHA-256"):
        app.build(original, compact, verify=True)
    # A valid hash for another archived version cannot authorize it.
    other = next(r for r in app.ARCHIVED if r != release)
    monkeypatch.setitem(app.ARCHIVED, other, replace(app.ARCHIVED[other], classroom=app.digest(wrong)))
    with pytest.raises(ValueError, match="SHA-256"):
        app.build(original, compact, verify=True)
    monkeypatch.setitem(app.ARCHIVED, release, replace(pins, classroom=app.digest(wrong)))
    with pytest.raises(ValueError):
        app.build(original, compact, verify=True)
    monkeypatch.setitem(app.ARCHIVED, release, replace(pins, notices="0" * 64))
    with pytest.raises(ValueError, match="고지"):
        app.build(original, compact, verify=True)


@pytest.mark.parametrize("repetitions, extra", [(0, b""), (2, b""), (1, app.install.INDEX.encode())])
def test_archived_entry_requires_exactly_one_index_pin(repetitions, extra):
    raw = BytesIO()
    body = b"old index"
    program = app.digest(body).encode() * repetitions + extra
    with ZipFile(raw, "w") as z:
        z.writestr("index.json", body)
        z.writestr("__main__.py", program)
    with ZipFile(raw) as parent, pytest.raises(ValueError):
        app._previous_template(parent, app.digest(program))


@pytest.mark.skipif(os.name != "posix", reason="Mac path and inode checks")
@pytest.mark.parametrize("release", [app.RELEASE, *app.ARCHIVED])
@pytest.mark.parametrize("issue", ["missing", "unexpected", "link", "hardlink", "parent", "changed", "receipt", "mixed"])
def test_installed_check_has_a_fixed_scope(tmp_path, monkeypatch, issue, release):
    root = tmp_path.resolve()
    module = root / REQUIRED
    module.parent.mkdir(parents=True)
    module.write_bytes(b"original")
    receipt = root / app.SCOPE
    receipt.parent.mkdir()
    previous = app.ARCHIVED.get(release)
    scope = dict(release=release, original_sha256=previous.original if previous else app.ORIGINAL,
                 runtime_modules={REQUIRED.removeprefix(app.MODULES): app.digest(b"original")})

    def pin_receipt():
        receipt.write_bytes(app.encoded(scope))
        pin = app.digest(receipt.read_bytes())
        if previous:
            monkeypatch.setitem(app.ARCHIVED, release, replace(previous, scope=pin))
        else:
            monkeypatch.setattr(app, "SCOPE_PIN", pin)

    pin_receipt()
    private = root / "class.db"
    private.write_bytes(b"never read")
    checked = app.check_installed(root)
    assert checked["dependencies_verified"] == 1 and checked["release"] == release
    if issue == "unexpected":
        (module.parent / "extra").write_bytes(b"x")
    elif issue == "receipt":
        receipt.write_bytes(b"{}")
    elif issue == "mixed":
        scope["original_sha256"] = next(pin.original for v, pin in app.ARCHIVED.items() if v != release)
        pin_receipt()
    elif issue == "hardlink":
        os.link(module, root / "copy")
    elif issue == "parent":
        module.parent.rename(root / "elsewhere")
        module.parent.symlink_to(root / "elsewhere", target_is_directory=True)
    else:
        module.unlink()
        if issue == "changed":
            module.write_bytes(b"altered")
        elif issue == "link":
            module.symlink_to(private)
    with pytest.raises(ValueError):
        app.check_installed(root)
    assert private.read_bytes() == b"never read"
