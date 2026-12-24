"""Self-contained, offline tests for the two-package, fixed-commit proof."""
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tarfile
import zipfile

import pytest

SPEC = importlib.util.spec_from_file_location("origin",
    Path(__file__).resolve().parents[2] / "scripts/ide/verify_builtin_origins.py")
origin = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(origin)

CLIENT = "extensions/python/package.json"
SERVER = "extensions/css/server/package.json"
LICENSE, THIRD = origin.ROOTS
SAMPLE = {
    CLIENT: b'{"name":"python","version":"1","license":"MIT"}\n',
    SERVER: b'{"name":"css-server","version":"2","license":"MIT"}\n',
    LICENSE: b"test only <script>alert(1)</script>\n",
    THIRD: b"Notices\nfirst\nsecond\n",
}


def _git(source, *args):
    return subprocess.check_output(["git", "-C", str(source), "-c", "user.name=QA",
                                    "-c", "user.email=qa@example.invalid", *args]).decode().strip()


def _archive(path, files, symlink=None):
    path.parent.mkdir(exist_ok=True)
    if path.suffix == ".zip":
        with zipfile.ZipFile(path, "w") as archive:
            for name, content in files.items():
                info = zipfile.ZipInfo(name)
                if symlink and name.endswith(symlink):
                    info.external_attr = 0o120777 << 16
                archive.writestr(info, content)
    else:
        with tarfile.open(path, "w:gz") as archive:
            for name, content in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(content)
                if symlink and name.endswith(symlink):
                    info.type = tarfile.SYMTYPE
                    info.linkname = "other"
                archive.addfile(info, io.BytesIO(content))


@pytest.fixture
def sample(tmp_path, monkeypatch):
    tmp = tmp_path.resolve()
    source = tmp / "source"
    source.mkdir()
    _git(source, "init", "--template=")
    for name, content in SAMPLE.items():
        (source / name).parent.mkdir(exist_ok=True, parents=True)
        (source / name).write_bytes(content)
    _git(source, "add", ".")
    _git(source, "commit", "--no-gpg-sign", "-m", "source")
    monkeypatch.setattr(origin, "UPSTREAM", _git(source, "rev-parse", "HEAD"))
    manifest_set = "".join(origin.digest(SAMPLE[name]) + "  " + name + "\n" for name in sorted([CLIENT, SERVER]))
    monkeypatch.setattr(origin, "MANIFEST_PIN", origin.digest(manifest_set.encode()))

    def prepare(*, target="macos-native", edit=None, change_report=None, symlink=None):
        directory = tmp / "packages"
        directory.mkdir()
        pins, platforms = {}, {}
        for key, (name, top, prefix) in origin.PACKAGES.items():
            files = {k: (v.replace(b"\n", b"\r\n") if k == THIRD else v) for k, v in SAMPLE.items()}
            if target == key and edit:
                edit(files)
            path = directory / name
            _archive(path, {top + prefix + k: v for k, v in files.items()}, symlink if key == target else None)
            pins[name] = origin.digest(path.read_bytes())
            rows = []
            for manifest in (CLIENT, SERVER):
                pkg = json.loads(SAMPLE[manifest])
                rows.append(dict(name=pkg["name"], version=pkg["version"], declarations=["MIT"],
                                 manifest=prefix + manifest, manifest_sha256=origin.digest(SAMPLE[manifest]),
                                 ref="package:" + prefix + manifest, notice_paths=[]))
            rows.extend([dict(ref="own", notice_paths=[], declarations=["UNLICENSED"]),
                         dict(ref="third", manifest=prefix + "extensions/python/node_modules/x/package.json",
                              notice_paths=[], declarations=["MIT"]),
                         dict(ref="direct", notice_paths=["x"])])
            if key == target and change_report:
                change_report(rows)
            platforms[key] = dict(archive_sha256=pins[name], components=rows, notice_sha256={
                prefix + k: origin.digest(files.get(k, b"")) for k in origin.ROOTS})
        review = json.dumps(dict(schema="autograde.classroom-package-review.v1", extension="0.5.34",
                                 license_review_complete=False, deployment_ready=False, platforms=platforms)).encode()
        (directory / origin.REVIEW).write_bytes(review)
        pins[origin.REVIEW] = origin.digest(review)
        monkeypatch.setattr(origin, "IDE_PINS", pins)
        return source, directory, tmp / "result"
    return prepare


def test_real_git_archive_pair_deterministic_no_local_paths(sample):
    source, directory, out = sample()
    # Overwriting a working file cannot influence the reviewed Git commit.
    (source / CLIENT).write_bytes(b"wrong")
    _git(source, "add", CLIENT)
    _git(source, "commit", "--no-gpg-sign", "-m", "different head")
    first = origin.build(source, directory, out)
    second = origin.build(source, directory, out.with_name("second"))
    assert first == second and first["matched_per_platform"] == 2
    assert sorted(p.name for p in out.iterdir()) == ["SHA256SUMS", "index.html", "report.json"]
    for name, pin in first["files"].items():
        assert origin.digest((out / name).read_bytes()) == pin
        assert pin + "  " + name in (out / "SHA256SUMS").read_text()
        assert str(source.parent) not in (out / name).read_text()
    html = (out / "index.html").read_text()
    assert "&lt;script&gt;" in html and "<script>" not in html
    data = json.loads((out / "report.json").read_text())
    assert data["deployment_ready"] is data["license_review_complete"] is False
    assert data["upstream_commit"] != _git(source, "rev-parse", "HEAD")
    assert [item["path"] for item in data["manifests"]] == sorted([CLIENT, SERVER])
    for platform in data["platforms"].values():
        assert platform["components"] == 5
        assert platform["directly_linked"] == 1 and platform["without_direct"] == 4
        assert platform["outside_refs"] == ["own", "third"]
        assert platform["upstream_candidates"] == platform["outside_selection"] == 2
        assert platform["root_notices"][LICENSE]["match"] == "exact"
        assert platform["root_notices"][THIRD]["match"] == "crlf_to_lf"


@pytest.mark.parametrize("target", list(origin.PACKAGES))
@pytest.mark.parametrize("edit", [
    lambda files: files.update({CLIENT: SAMPLE[CLIENT].replace(b"\n", b"\r\n")}),
    lambda files: files.update({SERVER: SAMPLE[SERVER].replace(b"MIT", b"ISC")}),
    lambda files: files.update({THIRD: b"Notices\nfirst\n"}),
    lambda files: files.update({LICENSE: b"changed\n"}),
    lambda files: files.pop(CLIENT),
])
def test_changed_or_missing_member_even_with_new_archive_pin(sample, target, edit):
    source, directory, out = sample(target=target, edit=edit)
    with pytest.raises(ValueError):
        origin.build(source, directory, out)
    assert not out.exists()


@pytest.mark.parametrize("target", list(origin.PACKAGES))
def test_symbolic_link_is_not_a_manifest(sample, target):
    with pytest.raises(ValueError):
        origin.build(*sample(target=target, symlink=CLIENT))


@pytest.mark.parametrize("change", [
    lambda rows: rows[0].update(name="other"),
    lambda rows: rows[1].update(manifest_sha256="0" * 64),
    lambda rows: rows[0].update(notice_paths=["a"]),
    lambda rows: rows.append(rows[0]),
    lambda rows: rows[0].update(manifest="../../package.json"),
])
def test_manifest_metadata_must_match_pinned_paths_and_real_content(sample, change):
    with pytest.raises(ValueError):
        origin.build(*sample(change_report=change))


@pytest.mark.parametrize("name", [origin.MAC, origin.LINUX, origin.REVIEW])
def test_invalid_pins_fail_closed(sample, name):
    source, directory, out = sample()
    with (directory / name).open("ab") as target:
        target.write(b"changed")
    with pytest.raises(ValueError):
        origin.build(source, directory, out)
    assert not out.exists()


def test_existing_output_preserved(sample):
    source, directory, out = sample()
    out.mkdir()
    (out / "index.html").write_text("previous")
    with pytest.raises(ValueError):
        origin.build(source, directory, out)
    assert (out / "index.html").read_text() == "previous"


def test_missing_source_object_does_not_fall_back_to_working_files(sample, monkeypatch):
    source, directory, out = sample()
    monkeypatch.setattr(origin, "UPSTREAM", "a" * 40)
    with pytest.raises(subprocess.CalledProcessError):
        origin.build(source, directory, out)
    assert not out.exists()
