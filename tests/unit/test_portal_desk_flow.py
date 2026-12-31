"""Run the desk's Bash instructions with disposable signed orders, never a server."""
from hashlib import sha256
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("The institution desk requires macOS or Ubuntu.", allow_module_level=True)

from scripts import build_portal_desk as kit, build_readiness_delivery as supplier
from scripts.build_readiness_delivery import intake
from scripts.portal_desk.commands import command
from scripts.portal_installer.prepare import verified_server
from test_gradebook_site import _snapshot
from test_portal_inspect_media import PRIVATE, _snapshot_install
from test_readiness_delivery import order  # noqa: F401 - temporary key, signed order and final source check


@pytest.fixture(scope="module")
def media():
    supplied = os.environ.get("AUTOGRADE_SOURCE_TEST_KITS")
    path = Path(supplied or Path(__file__).resolve().parents[3] / "output")
    if not supplied and not (path / supplier.FOLDER).is_dir():
        pytest.skip("Supply the reviewed portal kits to exercise the offline desk.")
    return path.resolve(strict=True)


@pytest.fixture(scope="module")
def desk(media):
    with TemporaryDirectory(prefix="ag 운영 도구-") as temp:
        folder = Path(temp).resolve() / kit.FOLDER
        proof = kit.build(media, folder)
        assert proof == kit.build(media, folder, check=True)
        # Run the recipient's ZIP contents. Supply the verified builder's pin independently.
        unpacked = folder.parent / "받은 자료"
        archive = folder.with_suffix(".zip")
        assert sha256(archive.read_bytes()).hexdigest() == proof["zip_sha256"]
        with ZipFile(archive) as zipped:
            zipped.extractall(unpacked)
        actual = unpacked / kit.FOLDER
        before = _snapshot(actual)
        yield actual, proof["sums_sha256"]
        assert _snapshot(actual) == before
    assert not os.path.lexists(temp)


def _run(folder, home, mode, edition, platform, *answers):
    script = command(mode, edition, platform)
    path = os.pathsep.join((str(Path(sys.executable).parent), os.environ["PATH"]))
    return subprocess.run(
        ["/bin/bash", "--noprofile", "--norc", "-c", script], cwd=folder,
        env={"PATH": path, "HOME": str(home), "TMPDIR": str(home)},
        input="\n".join(map(str, answers)) + "\n", text=True, capture_output=True, timeout=45,
    )


@pytest.mark.parametrize("mode", ["new", "upgrade"])
@pytest.mark.parametrize("platform", ["mac", "ubuntu"])
def test_desk_stages_only_selected_server_and_operation(desk, order, mode, platform):
    folder, sums = desk
    _, incoming, flags, edition = order
    with TemporaryDirectory(prefix="ag-flow-") as temp:
        parent = Path(temp).resolve()
        prepared = parent / "새 준비 폴더"
        run = _run(folder, parent, mode, edition, platform, sums, incoming, flags[-1], prepared)
        assert run.returncode == 0, (run.stdout[-300:], run.stderr[-300:])
        assert set(parent.iterdir()) == {prepared}
        files = {p.relative_to(prepared) for p in prepared.rglob("*") if p.is_file()}
        server = intake.server(edition)
        if mode == "new":
            expected = verified_server(incoming / server, edition, intake.SERVER_PINS[edition])
            root = Path(intake.installer_reader.ROOT)
            assert len(expected) == intake.COUNTS[edition]
            assert files == {root / name for name in expected}
            assert all((prepared / root / name).read_bytes() == raw for name, raw in expected.items())
        else:
            assert files == {intake.PORTAL / server, *(Path(intake.MAINTENANCE) / f for f in intake.FILES)}
            assert sha256((prepared / intake.PORTAL / server).read_bytes()).hexdigest() == (
                supplier.INSTALLERS[edition, 2])
            supplier.kit.build(prepared / intake.MAINTENANCE, check=True)
    assert not os.path.lexists(temp)


@pytest.mark.parametrize("mode,platform", [("new", "mac"), ("upgrade", "ubuntu")])
@pytest.mark.parametrize("failure", ["wrong-sums", "changed-guide", "wrong-edition", "wrong-publisher", "occupied"])
def test_desk_stops_before_output_when_verification_fails(desk, order, mode, platform, failure):
    folder, sums = desk
    _, incoming, flags, edition = order
    fingerprint = flags[-1]
    with TemporaryDirectory(prefix="ag-stop-") as temp:
        parent = Path(temp).resolve()
        prepared = parent / "없어야 하는 폴더"
        if failure == "wrong-sums":
            sums = "0" * 64
        elif failure == "changed-guide":
            folder = shutil.copytree(folder, parent / kit.FOLDER)
            (folder / "START.html").write_text("changed", encoding="utf-8")
        elif failure == "wrong-edition":
            edition = "standard" if edition == "google" else "google"
        elif failure == "wrong-publisher":
            fingerprint = "SHA256:" + "A" * 43
        else:
            prepared.mkdir()
            (prepared / "keep").write_bytes(PRIVATE)
        before = _snapshot(parent)
        run = _run(folder, parent, mode, edition, platform, sums, incoming, fingerprint, prepared)
        assert run.returncode != 0
        assert _snapshot(parent) == before
        if failure == "occupied":
            assert (prepared / "keep").read_bytes() == PRIVATE
        else:
            assert not os.path.lexists(prepared)
    assert not os.path.lexists(temp)


@pytest.mark.parametrize("platform", ["mac", "ubuntu"])
@pytest.mark.parametrize("edition", intake.EDITIONS)
def test_help_and_site_checks_leave_an_interrupted_install_untouched(desk, platform, edition):
    folder, sums = desk
    with TemporaryDirectory(prefix="ag-", dir=Path("/tmp").resolve()) as temp:
        home = Path(temp).resolve()
        source, root, profile, _ = _snapshot_install(home, supplier.kit.release, edition)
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
    assert not os.path.lexists(temp)
