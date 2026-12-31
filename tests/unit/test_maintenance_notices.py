"""R10.49.18 evidence is a release-specific delta, not a new full inventory."""
from copy import deepcopy
from io import BytesIO
import json
from pathlib import Path
import re
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import maintenance_notices as m
finally:
    sys.path.pop(0)


def package(entries):
    out = BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        for path, data in entries:
            item = tarfile.TarInfo("package/" + path)
            item.size = len(data)
            archive.addfile(item, BytesIO(data))
    return out.getvalue()


def test_fetch_notice_is_not_the_parent_license_and_neither_is_reformatted():
    spec = dict(name="undici", version="8.14.1", license="MIT")
    data = package([("package.json", json.dumps(spec).encode()), ("LICENSE", b"Author A\r\n"),
                    ("lib/milo/LICENSE.md", "기여자".encode()), ("lib/web/fetch/LICENSE", b"Author B\n"),
                    ("lib/web/fetch/body.js", b"never-execute-me"), ("lib/llhttp/llhttp-wasm.js", b"blob")])
    notices, embedded = {}, {}
    m.inspect_npm(data, "undici", spec, notices, embedded)
    assert notices == {"undici/LICENSE": b"Author A\r\n", m.MILO + "LICENSE.md": "기여자".encode(),
                       m.FETCH + "LICENSE": b"Author B\n"}
    assert embedded[m.FETCH + "body.js"] == m.digest(b"never-execute-me")
    assert embedded[m.LLHTTP + "llhttp-wasm.js"] == m.digest(b"blob")


def test_compiled_semver_keeps_its_own_namespace():
    data = package([("LICENSE", b"Unrelated"), ("dist/compiled/semver/LICENSE", b"Embedded original"),
                    ("dist/compiled/semver/index.js", b"compiled program")])
    notices, embedded = {}, {}
    m.inspect_npm(data, "next", {}, notices, embedded)
    assert notices == {m.COMPILED + "LICENSE": b"Embedded original"}
    assert embedded[m.COMPILED + "index.js"] == m.digest(b"compiled program")


@pytest.mark.parametrize("extra", [
    ("LICENSE", b"duplicate"), ("../LICENSE", b"path"), ("sub/NOTICE.txt", b"unknown"),
    ("package.json", b"duplicate"), ("lib/web/fetch/LICENSE", b"\x00"),
])
def test_reject_unexpected_nested_notice_or_manifest(extra):
    spec = dict(name="undici", version="8.14.1", license="MIT")
    data = package([("package.json", json.dumps(spec).encode()), ("LICENSE", b"root"), extra])
    with pytest.raises(m.offline.Stop):
        m.inspect_npm(data, "undici", spec, {}, {})


def test_manifest_and_lock_must_agree():
    data = package([("package.json", b'{"name":"semver","version":"7.8.5","license":"ISC"}')])
    with pytest.raises(m.offline.Stop, match="명세"):
        m.inspect_npm(data, "semver", dict(version="7.8.6", license="ISC"), {}, {})


def release(new):
    components = {name: dict(version=version[int(new)], declared="test", dev=name != "semver")
                  for name, version in dict(semver=("7.8.5", "7.8.6"), parse5=("8.0.1", "8.1.1"),
                                            entities=("8.1.0", "9.0.0"), undici=("8.12.3", "8.14.1")).items()}
    packages = {"node_modules/" + key: value for key, value in components.items()}
    embedded = {m.FETCH + name + ".js": str(new) for name in ("body", "formdata", "index", "request", "util")}
    embedded[m.COMPILED + "index.js"] = "identical"
    files = {f"npm/{k}/{k}-{v['version']}.tgz": str(new) for k, v in components.items()}
    targets = {f"{edition}/{host}": files.copy() for edition in ("standard", "google") for host in m.offline.TARGETS}
    notices = {k: (k if k != m.COMPILED + "LICENSE" else "semver/LICENSE").encode() for k in m.NOTICES}
    return dict(components=components, packages=packages, targets=targets, embedded=embedded,
                receipts={}, notices=notices)


def test_reproduction_covers_texts_links_and_does_not_grant_approval():
    previous, current = release(False), release(True)
    raw = m.render(previous, current, {})
    assert raw == m.render(previous, deepcopy(current), {})
    with ZipFile(BytesIO(raw)) as archive:
        report = json.loads(archive.read("changes.json"))
        assert not any(report[k] for k in ("production_approved", "signed", "license_review_complete", "full_sbom"))
        assert len(report["notices"]) == 7 and len(set(report["notices"].values())) == 6
        assert len(report["changed_embedded_files"]) == 5
        for path in re.findall(r"\]\(([^)]+)\)", archive.read("README.md").decode()):
            assert path in archive.namelist()
        for path, text in current["notices"].items():
            assert archive.read("notices/" + path + ".txt") == text
        sums = archive.read("SHA256SUMS").decode().splitlines()
        assert sorted(sums) == sorted(f"{m.digest(archive.read(k))}  {k}"
                                    for k in archive.namelist() if k != "SHA256SUMS")


@pytest.mark.parametrize("part", ["packages", "notices", "embedded", "targets", "one_host"])
def test_refuse_unexpected_changes_even_on_a_single_platform(part):
    previous, current = release(False), release(True)
    if part == "one_host":
        current["targets"]["google/ubuntu-amd64"]["wheels/unreviewed.whl"] = "extra"
    elif part == "embedded":
        current["embedded"][m.COMPILED + "index.js"] = "changed"
    else:
        current[part]["unexpected"] = "extra"
    with pytest.raises(m.offline.Stop):
        m.compare(previous, current)


def test_wrong_edition_is_rejected_before_opening_offline_zip(monkeypatch, tmp_path):
    monkeypatch.setattr(m.offline, "reviewed_release", lambda _: ("R10.49.18-google", {}))
    with pytest.raises(m.offline.Stop, match="설치본"):
        m.edition_inputs(m.CURRENT, tmp_path, tmp_path)


@pytest.mark.parametrize("failure", ["swapped", "wrong_pin"])
def test_replay_does_not_accept_repacked_or_relabelled_zip(monkeypatch, tmp_path, failure):
    monkeypatch.setattr(m.offline, "reviewed_release", lambda _: ("R10.49.18-standard", {"package-lock.json": b"{}"}))
    pin = m.PACKS["R10.49.18-standard/ubuntu-amd64"]
    result = dict(target="macos-arm64" if failure == "swapped" else "ubuntu-amd64",
                  sha256=pin if failure == "swapped" else "invalid")
    monkeypatch.setattr(m.offline, "verify", lambda *_: result)
    with pytest.raises(m.offline.Stop, match="지문"):
        m.edition_inputs(m.CURRENT, tmp_path, tmp_path)


def test_reference_requires_the_pinned_previous_inventory(tmp_path):
    (tmp_path / "software.cdx.json").write_text("{}")
    with pytest.raises(m.offline.Stop, match="명세"):
        m.reference(tmp_path, {})


@pytest.mark.parametrize("mode", ["--output", "--check"])
def test_cli_does_not_mix_sources_and_output(monkeypatch, tmp_path, mode):
    args = ["maintenance_notices.py"]
    for key in ("previous", "previous-offline", "current", "current-offline", "review"):
        args.extend(["--" + key, str(tmp_path / key)])
    target = tmp_path / "current" / "artifact.zip"
    monkeypatch.setattr(sys, "argv", [*args, mode, str(target)])
    with pytest.raises(SystemExit) as caught:
        m.main()
    assert caught.value.code == 2 and not target.exists()
