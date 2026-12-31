"""User-facing commands in the new desk must consume only the matching signed order."""
from base64 import b64encode
from hashlib import sha256
import os
from pathlib import Path
import re
import shutil
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("Institutional server is supported on macOS and Ubuntu.", allow_module_level=True)

from scripts import build_history_desk as kit, build_portal_desk as old
from scripts.portal_desk.profile import _config
from scripts.portal_installer.prepare import verified_server
from test_gradebook_site import _snapshot
from test_history_delivery import media, order  # noqa: F401
from test_portal_desk_flow import _run
from test_portal_inspect_media import _snapshot_install, PRIVATE


@pytest.fixture(scope="module")
def desk(media):
    with TemporaryDirectory(prefix="ag-기관 검토-") as directory:
        base = Path(directory).resolve()
        folder = base / kit.FOLDER
        proof = kit.build(media, folder)
        assert proof == kit.build(media, folder, check=True)
        assert not proof["production_approved"] and not proof["includes_server"]
        assert proof["tool_files"] == 9 and not proof["installed"]
        archive = folder.with_suffix(".zip")
        assert sha256(archive.read_bytes()).hexdigest() == proof["zip_sha256"]
        with ZipFile(archive) as bundle:
            names = bundle.namelist()
            assert len(names) == len(set(names)) == 9
            assert not any(n.endswith((".pub", ".sig", ".zip")) for n in names)
            bundle.extractall(base / "받은 파일")
        actual = base / "받은 파일" / kit.FOLDER
        kit.verify(actual, kit.files(media))
        before = _snapshot(actual)
        yield actual, proof["sums_sha256"]
        assert _snapshot(actual) == before
        with pytest.raises(ValueError):
            kit.build(media, folder)
        assert proof == kit.build(media, folder, check=True)
    assert not os.path.lexists(directory)


def test_independent_releases_and_guide(desk):
    folder, _ = desk
    html = (folder / "START.html").read_text()
    assert "abc69d6ee0b9" not in html and old.VERSION == kit.PREVIOUS
    assert kit.VERSION not in old.start().decode()
    assert f"{kit.PREVIOUS} → {kit.VERSION}" in html
    assert not re.search(r"@[A-Z_]+@", html)
    assert "도구·발행자 지문" in html
    for name in ("START.html", "site/START.html"):
        body = (folder / name).read_text()
        policy, = re.findall(r'http-equiv="Content-Security-Policy" content="([^"]+)"', body)
        assert "default-src 'none'" in policy
        for tag in ("style", "script"):
            text, = re.findall(fr"<{tag}>(.*?)</{tag}>", body, re.S)
            pin = b64encode(sha256(text.encode()).digest()).decode()
            assert f"{tag}-src 'sha256-{pin}'" in policy
    for pins in kit.MANIFESTS.values():
        assert all(pin[:16] in html for pin in pins.values())
    assert (folder / "site" / kit.site.COMMAND).is_file()
    assert (folder / "help" / kit.helpkit.COMMAND).is_file()


def test_ambiguous_display_pin_cannot_be_released():
    versions = {key: dict(rows) for key, rows in kit.MANIFESTS.items()}
    versions[kit.VERSION]["google"] = versions[kit.PREVIOUS]["standard"][:16] + "a" * 48
    with pytest.raises(ValueError):
        _config(kit.PREVIOUS, kit.VERSION, versions, kit.supplier.intake.COUNTS)


@pytest.mark.parametrize("source", ["site", "help", "intake"])
def test_stale_kit_refused_before_creating_any_output(tmp_path, media, source):
    base = tmp_path.resolve()
    for key, (folder, *_rest) in kit.KITS.items():
        name = (old.KITS[key][0] if key == source else folder) + ".zip"
        shutil.copyfile(media / name, base / (folder + ".zip"))
    before = _snapshot(base)
    with pytest.raises(ValueError):
        kit.desk.build(base, base / kit.FOLDER)
    assert _snapshot(base) == before


@pytest.mark.parametrize("failure", ["absent", "wrong-edition", "stale-updater", "missing-guide"])
def test_combined_check_requires_real_installers_and_updater(media, tmp_path, failure):
    source = kit.supplier.intake
    base = tmp_path.resolve()
    dest = base / kit.FOLDER
    portal = base / source.PORTAL
    portal.mkdir(parents=True)
    for edition in source.EDITIONS:
        if failure == "absent" and edition == "google":
            continue
        expected = source.server(edition)
        original = source.server("google") if failure == "wrong-edition" else expected
        shutil.copyfile(media / source.PORTAL / original, portal / expected)
    for directory in (kit.supplier.FOLDER, source.MAINTENANCE, kit.site.FOLDER, kit.helpkit.FOLDER):
        shutil.copytree(media / directory, base / directory)
        original = directory.replace(kit.VERSION, kit.PREVIOUS) if (
            failure == "stale-updater" and directory == source.MAINTENANCE) else directory
        shutil.copyfile(media / (original + ".zip"), base / (directory + ".zip"))
    if failure == "missing-guide":
        (base / kit.site.FOLDER / "START.html").unlink()
    before = _snapshot(base)
    with pytest.raises((OSError, ValueError)):
        kit.build(base, dest)
    assert _snapshot(base) == before and not dest.exists() and not dest.with_suffix(".zip").exists()


@pytest.mark.parametrize("mode", ["new", "upgrade"])
@pytest.mark.parametrize("platform", ["mac", "ubuntu"])
def test_prepared_files_match_originals(desk, order, mode, platform):
    folder, sums = desk
    _, incoming, edition, flags = order
    intake = kit.supplier.intake
    with TemporaryDirectory(prefix="ag-history-preparation-") as directory:
        home = Path(directory).resolve()
        output = home / "준비 폴더"
        run = _run(folder, home, mode, edition, platform, sums, incoming, flags[-1], output)
        assert run.returncode == 0, (run.stdout[-200:], run.stderr[-200:])
        assert set(home.iterdir()) == {output}
        server = intake.server(edition)
        names = {p.relative_to(output) for p in output.rglob("*") if p.is_file()}
        if mode == "new":
            expected = verified_server(incoming / server, edition, intake.SERVER_PINS[edition])
            root = Path(intake.installer_reader.ROOT)
            assert len(expected) == (501 if edition == "standard" else 502)
            assert names == {root / name for name in expected}
            assert all((output / root / name).read_bytes() == contents for name, contents in expected.items())
        else:
            assert names == {intake.PORTAL / server, *(Path(intake.MAINTENANCE) / f for f in intake.FILES)}
            assert (output / intake.PORTAL / server).read_bytes() == (incoming / server).read_bytes()
            kit.supplier.kit.build(output / intake.MAINTENANCE, check=True)
    assert not os.path.lexists(directory)


@pytest.mark.parametrize("mode", ["new", "upgrade"])
@pytest.mark.parametrize("case", ["changed", "wrong-sums", "wrong-edition", "wrong-publisher", "occupied"])
def test_preparation_stops_on_mismatch(desk, order, mode, case):
    folder, sums = desk
    _, incoming, edition, flags = order
    pin = flags[-1]
    with TemporaryDirectory(prefix="ag-history-stop-") as directory:
        home = Path(directory).resolve()
        dest = home / "자료"
        if case == "changed":
            folder = shutil.copytree(folder, home / kit.FOLDER)
            (folder / "site/START.html").write_text("stale")
        elif case == "wrong-sums":
            sums = "0" * 64
        elif case == "wrong-edition":
            edition = "standard" if edition == "google" else "google"
        elif case == "wrong-publisher":
            pin = "SHA256:" + "A" * 43
        else:
            dest.mkdir()
            (dest / "keep").write_bytes(PRIVATE)
        before = _snapshot(home)
        result = _run(folder, home, mode, edition, "mac" if mode == "new" else "ubuntu", sums, incoming, pin, dest)
        assert result.returncode != 0 and _snapshot(home) == before
    assert not os.path.lexists(directory)


@pytest.mark.parametrize("platform", ["mac", "ubuntu"])
@pytest.mark.parametrize("edition", ["standard", "google"])
def test_check_interrupted_install(desk, platform, edition):
    folder, sums = desk
    with TemporaryDirectory(prefix="ag-", dir=Path("/tmp").resolve()) as directory:
        home = Path(directory).resolve()
        source, root, profile, _ = _snapshot_install(home, kit.supplier.kit.release, edition)
        for mode, key, args, code in (
            ("site", sums, [], None),
            ("site", "0" * 64, [], None),
            ("help", sums, [source, profile], "check_prerequisites"),
            ("help", sums, [source, profile], "data"),
        ):
            if code == "data":
                (root / "data/preserve").write_bytes(PRIVATE)
            before = _snapshot(home)
            run = _run(folder, home, mode, edition, platform, key, *args)
            assert _snapshot(home) == before
            assert (run.returncode == 0) is (key == sums and code != "data")
            if code:
                assert code in run.stdout
            assert PRIVATE.decode() not in run.stdout + run.stderr
    assert not os.path.lexists(directory)
