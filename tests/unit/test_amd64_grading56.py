"""Local engine isolation and exact cross-architecture input tests. No Docker starts here."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile

import pytest


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
try:
    import amd64_grading56 as run
finally:
    sys.path.pop(0)


@pytest.mark.parametrize("release", [56, 57, 58, 59])
def test_actual_archives_unchanged_except_ephemeral_references(release):
    if not os.environ.get("AUTOGRADE_SOURCE_TEST_KITS"):
        pytest.skip("Set AUTOGRADE_SOURCE_TEST_KITS to verify the packaged Python wheel and amd64 layers")
    media = Path(os.environ["AUTOGRADE_SOURCE_TEST_KITS"]).resolve()
    wheel, archive = run.components(media, "standard", release)
    assert run.components(media, "google", release) == (wheel, archive)
    assert sha256(wheel).hexdigest() == run.RELEASES[release][0].WHEEL
    assert run.start_release.WHEEL != run.session_release.WHEEL
    assert sha256(run.SAMPLE.read_bytes()).hexdigest() == run.FIXTURE
    tag = "ag-amd64-rehearsal-012345:trial"
    staged = run.disposable_archive(archive, tag)
    with tarfile.open(fileobj=BytesIO(archive)) as src, tarfile.open(fileobj=BytesIO(staged)) as dst:
        assert src.getnames() == dst.getnames()
        for key in src.getnames():
            left, right = src.extractfile(key).read(), dst.extractfile(key).read()
            if key == "index.json":
                old, new = json.loads(left), json.loads(right)
                assert new["manifests"][0]["annotations"]["io.containerd.image.name"] == "docker.io/library/" + tag
                for entry in (old, new):
                    del entry["manifests"][0]["annotations"]
                assert old == new
            elif key == "manifest.json":
                old, new = json.loads(left), json.loads(right)
                assert new[0].pop("RepoTags") == ["docker.io/library/" + tag]
                del old[0]["RepoTags"]
                assert old == new
            else:
                assert left == right


def test_refresh_inputs_match_the_delivered_amd64_editions():
    spec, pins = run.RELEASES[59]
    assert spec is run.refresh_release and spec.VERSION == "R10.49.59"
    assert spec.WHEEL != run.board_release.WHEEL
    receipt = json.loads((ROOT / "scripts/classroom55/receipt/delivery59.json").read_bytes())
    delivered = {row["name"]: row["sha256"] for row in receipt["artifacts"]
                 if row["name"].endswith("-ubuntu-amd64.zip")}
    expected = {f"Autograde-Classroom-{spec.VERSION}-{edition}-ubuntu-amd64.zip": pins[edition]
                for edition in ("standard", "google")}
    assert delivered == expected


@pytest.mark.parametrize("edition", ["standard", "google"])
def test_refresh_rejects_wrong_classroom_before_extracting_media(tmp_path, monkeypatch, edition):
    name = "Autograde-Classroom-R10.49.59"
    folder = tmp_path / name
    folder.mkdir()
    (folder / f"{name}-{edition}-ubuntu-amd64.zip").write_bytes(b"wrong classroom")
    monkeypatch.setattr(run, "ZipFile", lambda _: pytest.fail("unverified archive was opened"))
    with pytest.raises(ValueError, match="Unexpected rehearsal artifact"):
        run.components(tmp_path, edition, 59)


@pytest.mark.parametrize("release", ["58", True, 58.0, 59.0, 55, 60])
def test_unknown_release_rejected_before_reading_media(tmp_path, release):
    with pytest.raises(ValueError, match="Unknown rehearsal"):
        run.components(tmp_path, "standard", release)


@pytest.mark.parametrize("key", ["DOCKER_HOST", "DOCKER_TLS_VERIFY", "DOCKER_CERT_PATH",
                                 "DOCKER_CONTEXT", "DOCKER_DEFAULT_PLATFORM"])
def test_explicit_external_engine_settings_are_refused(monkeypatch, key):
    monkeypatch.setenv(key, "unexpected")
    monkeypatch.setattr(run, "docker", lambda *args, **kw: pytest.fail("unexpected call"))
    with pytest.raises(ValueError, match="local Docker"), run.temporary_grader(b""):
        pytest.fail("unexpected engine")


def test_bad_archive_never_reaches_load(monkeypatch):
    def call(*args):
        assert args[0] != "run" and "load" not in args
        if args[0] == "info":
            return "linux/arm64" if "OSType" in args[-1] else "io.containerd.snapshotter.v1"
        return ""
    monkeypatch.setattr(run, "docker", call)
    with pytest.raises(ValueError, match="artifact"), run.local_image(b"bad"):
        pytest.fail("no image expected")


@pytest.mark.parametrize("outcome", ["good", "exception", "replaced", "busy"])
def test_failed_rehearsal_cleans_only_its_own_unchanged_tag(monkeypatch, outcome):
    token = "a" * 32
    repo = "ag-amd64-rehearsal-" + token
    ref = repo + "@sha256:" + run.MANIFEST
    current = "busy" if outcome == "busy" else None
    calls = []

    def call(*args, data=None):
        nonlocal current
        calls.append(args)
        if args[0] == "info":
            return "linux/arm64" if "OSType" in args[-1] else "io.containerd.snapshotter.v1"
        assert args[0] == "image"
        if args[1] == "ls":
            return current or ""
        if args[1] == "load":
            assert current is None and data == b"memory"
            current = ref
        elif args[1] == "inspect":
            assert args[2] == repo + ":trial"
            return json.dumps(["linux", "amd64", [current]])
        else:
            assert args == ("image", "rm", "--no-prune", repo + ":trial")
            assert current == ref and outcome in ("good", "exception")
            current = None
    monkeypatch.setattr(run, "docker", call)
    monkeypatch.setattr(run.secrets, "token_hex", lambda _: token)
    monkeypatch.setattr(run, "disposable_archive", lambda *a: b"memory")

    def rehearse():
        nonlocal current
        with run.local_image(b"") as actual:
            assert actual == "docker.io/library/" + ref
            if outcome == "exception":
                raise RuntimeError("failure during grading")
            if outcome == "replaced":
                current = "foreign"
    if outcome == "good":
        rehearse()
    elif outcome == "exception":
        with pytest.raises(RuntimeError):
            rehearse()
    else:
        with pytest.raises(ValueError):
            rehearse()
    assert current == {"replaced": "foreign", "busy": "busy"}.get(outcome)
    assert sum(c[0:2] == ("image", "rm") for c in calls) == int(outcome in ("good", "exception"))


def test_modified_course_fixture_rejected_before_import():
    with pytest.raises(ValueError, match="artifact"):
        run.rehearse(b'raise RuntimeError("never")', "unused")
