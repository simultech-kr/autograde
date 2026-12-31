"""Verify the .48 through .50 restore checkers without Docker or a browser."""
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tarfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "tests/isolated/check_quiz_amd64.py"
pytestmark = pytest.mark.skipif(os.name != "posix", reason="Local Ubuntu field kit verification")


def digest(data):
    return sha256(data).hexdigest()


def server(edition, wheel):
    buf = BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as archive:
        for name, data in (("Autograde-Python-Lab.zip", b"lab-" + edition.encode()), (wheel, b"wheel")):
            entry = tarfile.TarInfo("Autograde-Institution-Python/source/release/" + name)
            entry.size = len(data)
            archive.addfile(entry, BytesIO(data))
    return buf.getvalue()


RUNNERS = {48: "RUNNER", 49: "LAB_RUNNER", 50: "UX_RUNNER"}


@pytest.fixture(params=list(RUNNERS))
def media(tmp_path, monkeypatch, request):
    monkeypatch.syspath_prepend(str(ROOT))
    monkeypatch.syspath_prepend(str(CHECK.parent))
    from scripts import build_portal_room as room, publication_field_runner as qa, ubuntu_prepare_4927 as prep
    from scripts.build_python_acceptance import _archive
    target = request.param
    selected, release = room.TARGETS[target]
    import check_quiz_vendor_ubuntu as prev

    check = runpy.run_path(str(CHECK))
    folder = tmp_path.resolve()
    runtime = folder / "runtime.tar"
    runtime.write_bytes(b"python")
    image = b"amd64-image"
    grader = _archive({"python.tar": image})
    servers = {key: server(key, check["WHEEL"]) for key in release.ARCHIVES}
    bundles = {key: _archive({"wheels/test.whl": key.encode()}) for key in servers}
    inner = {"grader.pyz": grader, "QA3.pyz": b"qa"}
    for key, data in servers.items():
        (folder / (key + ".tar.gz")).write_bytes(data)
        inner[f"server/{key}.tar.gz"] = data
    payload = _archive(inner)
    field = folder / "field.zip"
    field.write_bytes(_archive({
        f"{selected.name}/amd64/{selected.name}-amd64.zip": payload,
        **{f"{selected.name}/offline/{key}/ubuntu-amd64.zip": data for key, data in bundles.items()},
    }))
    monkeypatch.setitem(selected.kits, "amd64", digest(payload))
    monkeypatch.setitem(prev.PINS, "runtime.tar", digest(b"python"))
    monkeypatch.setitem(prep.grader.GRADERS, "amd64", digest(grader))
    monkeypatch.setattr(qa, RUNNERS[target], digest(b"qa"))
    monkeypatch.setitem(check["portal_inputs"].__globals__, "TAR", digest(image))
    monkeypatch.setitem(check["WHEEL_DIGEST"], target, digest(b"wheel"))
    monkeypatch.setattr(release, "ARCHIVES", {key: digest(data) for key, data in servers.items()})
    monkeypatch.setattr(prep, "BUNDLES", {key: digest(data) for key, data in bundles.items()})

    def locks(data, runner, edition):
        assert data == servers[edition] and runner == b"qa"
        return edition

    def dependencies(edition, target):
        assert target == "ubuntu-amd64"
        return [prep.offline.Package("wheels/test.whl", "", digest(edition.encode()), "sha256")], {}

    monkeypatch.setattr(prep, "locks", locks)
    monkeypatch.setattr(prep.offline, "dependencies", dependencies)
    return check["portal_inputs"], (field, digest(field.read_bytes()), runtime), selected, prep, release


def test_portal_uses_each_editions_own_offline_wheels_and_server(media):
    read, args, room, prep, release = media
    image, editions, proof = read(*args, target=room.target)
    assert image == b"amd64-image" and set(editions) == {"standard", "google"}
    assert proof["field_sha256"] == args[1] and proof["amd64_kit_sha256"] == room.kits["amd64"]
    if room.target in (49, 50):
        assert proof["runner_sha256"] == digest(b"qa")
    assert proof["offline_sha256"] == prep.BUNDLES and proof["grader_tar_sha256"] == digest(image)
    for key, (data, lab, pin, files) in editions.items():
        assert digest(data) == pin == release.ARCHIVES[key] and lab == b"lab-" + key.encode()
        assert files == {"runtime.tar": b"python", "wheels/test.whl": key.encode()}
    assert read(*args, target=room.target, server=args[0].parent)[1] == editions


@pytest.mark.parametrize("change", [
    "field", "amd64", "grader", "image", "runtime", "server", "wheel", "cache", "optional-server", "runner",
])
def test_altered_or_mixed_inputs_fail_before_any_grader_access(media, monkeypatch, change):
    read, args, room, prep, release = media
    folder = args[0].parent
    if change == "field":
        args[0].write_bytes(b"not even a ZIP")
    elif change == "amd64":
        monkeypatch.setitem(room.kits, "amd64", room.kits["arm64"])
    elif change == "runner":
        from scripts import publication_field_runner as qa
        monkeypatch.setattr(qa, RUNNERS[room.target], digest(b"wrong checker"))
    elif change == "grader":
        monkeypatch.setitem(prep.grader.GRADERS, "amd64", prep.grader.GRADERS["arm64"])
    elif change == "image":
        monkeypatch.setitem(read.__globals__, "TAR", digest(b"other"))
    elif change == "runtime":
        args[2].write_bytes(b"wrong runtime")
    elif change == "server":
        monkeypatch.setitem(release.ARCHIVES, "google", release.ARCHIVES["standard"])
    elif change == "wheel":
        monkeypatch.setitem(read.__globals__["WHEEL_DIGEST"], room.target, digest(b"old wheel"))
    elif change == "cache":
        monkeypatch.setitem(prep.BUNDLES, "google", prep.BUNDLES["standard"])
    elif change == "optional-server":
        (folder / "google.tar.gz").write_bytes((folder / "standard.tar.gz").read_bytes())
    with pytest.raises((ValueError, prep.offline.Stop)):
        read(*args, server=folder, target=room.target)


@pytest.mark.parametrize("args", [
    ["--target", "48"], ["--target", "48", "--field-sha256", "A" * 64],
    ["--target", "49"], ["--target", "50"], ["--target", "50", "--field-sha256", "f" * 63],
    ["--target", "46", "--server", ".", "--field-sha256", "a" * 64], ["--target", "45"],
])
def test_cli_requires_a_digest_only_for_the_matching_field_kit(args):
    result = subprocess.run([sys.executable, "-IB", CHECK, "--runtime", "none", "--wheelhouse", "none",
                             "--field", "none", *args], capture_output=True, timeout=10)
    assert result.returncode == 2 and not result.stdout and b"--field-sha256" in result.stderr
