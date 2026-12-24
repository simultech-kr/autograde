"""No PyPI, Docker, installed graders or external package code in unit tests."""
from hashlib import sha256
import io
import json
from pathlib import Path
import runpy
import tarfile
from types import SimpleNamespace
import zipfile

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/grading/pip_vendor_notices.py"
tool = SimpleNamespace(**runpy.run_path(str(SCRIPT))["build"].__globals__)


def patch(monkeypatch, key, value):
    monkeypatch.setitem(tool.build.__globals__, key, value)


def tar(rows, mode):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode=mode) as archive:
        for key, data in rows:
            item = tarfile.TarInfo(key)
            if data is None:
                item.type, item.linkname = tarfile.SYMTYPE, "/not-part-of-review"
                archive.addfile(item)
            else:
                item.size = len(data)
                archive.addfile(item, io.BytesIO(data))
    return out.getvalue()


def source(monkeypatch, *, defect=None):
    rows = {
        "vendor.txt": ("\n".join(tool.NOTICES) + "\n").encode(),
        "README.rst": b"pip docs",
        "typing_extensions.py": b"raise RuntimeError('must never execute')",
        "packaging/licenses/_spdx.py": b"DO_NOT_INCLUDE_CODE",
    }
    for names in tool.NOTICES.values():
        for name in names:
            rows[name] = f"notice {name}\r\n".encode()
    installed = {name: data for name, data in rows.items()
                 if name.endswith(".py") or name == "vendor.txt"}
    if defect == "missing":
        rows.pop("tomli/LICENSE-HEADER")
    if defect == "declaration":
        rows["vendor.txt"] += b"other==1.2\n"
    if defect == "nul":
        rows["msgpack/COPYING"] = b"test\x00data"
    if defect == "traversal":
        rows["../LICENSE"] = b"wrong"
    if defect == "link":
        rows["cachecontrol/LICENSE.txt"] = None
    members = [(tool.PREFIX + name, data) for name, data in rows.items()]
    if defect == "duplicate":
        members.append(members[-1])
    directory = "other" if defect == "setuptools" else "pkg_resources"
    members.append(("pip-25.0.1/pyproject.toml",
                    f'[tool.vendoring.license.directories]\nsetuptools="{directory}"'.encode()))
    data = tar(members, "w:gz")
    patch(monkeypatch, "PIN", tool._hash(data))
    return data, installed


def graders(tmp_path, monkeypatch, installed, *, defect=None):
    """Substitute tiny verified OCI layers, keeping real nested ZIP and file comparisons."""
    folder = tmp_path / "graders"
    folder.mkdir()
    pins = {}
    for arch in ("amd64", "arm64"):
        rows = dict(installed)
        inventory = dict(arch=arch, pip_version="25.0.1", pip_vendored=[
            dict(zip(("name", "version"), item.split("=="))) for item in tool.NOTICES])
        if arch == "amd64":
            if defect == "report":
                inventory["pip_vendored"].pop()
            if defect == "pip":
                inventory["pip_version"] = "25.0"
            if defect == "modified":
                rows["typing_extensions.py"] = b"changed"
            if defect == "extra":
                rows["extra.py"] = b"extra"
            if defect == "link":
                rows["typing_extensions.py"] = None
            if defect == "missing":
                del rows["vendor.txt"]
        name = f"Autograde-Python-Grader-linux-{arch}.pyz"
        with zipfile.ZipFile(folder / name, "w") as archive:
            archive.writestr("inventory.json", json.dumps(inventory))
            archive.writestr("python.tar", tar([(tool.VENDOR + n, body) for n, body in rows.items()], "w"))
            archive.writestr("__main__.py", "raise RuntimeError('never import the grader')")
        pins[name] = tool._hash((folder / name).read_bytes())

    def read_image(path, archive_pin, manifest_pin, arch):
        assert (manifest_pin, archive_pin) == tool.IMAGES[arch]
        return None, None, [(path.read_bytes(), None)]

    patch(monkeypatch, "GRADERS", pins)
    monkeypatch.setitem(tool.OCI, "_read_oci", read_image)
    monkeypatch.setitem(tool.OCI, "_inflate", lambda block, diff, stream, limit: stream.write(block))
    return folder


def test_strictly_offline_default_and_fetch_only_on_cache_miss(tmp_path, monkeypatch):
    data, _ = source(monkeypatch)
    calls = []
    patch(monkeypatch, "_download", lambda: calls.append(True) or data)
    with pytest.raises(ValueError, match="--fetch"):
        tool._cached(tmp_path, False)
    assert not calls
    assert tool._cached(tmp_path, True) == tool._cached(tmp_path, False) == tool._cached(tmp_path, True) == data
    assert len(calls) == 1
    (tmp_path / tool.SOURCE).write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="SHA-256"):
        tool._cached(tmp_path, True)
    assert len(calls) == 1 and (tmp_path / tool.SOURCE).read_bytes() == b"corrupt"


def test_failed_or_redirected_download_cannot_be_cached(tmp_path, monkeypatch):
    class Connection:
        def __init__(self, host, **kwargs):
            assert host == "files.pythonhosted.org"
            assert kwargs["context"].check_hostname

        def request(self, method, path):
            assert method == "GET" and path.endswith("/pip-25.0.1.tar.gz")

        def getresponse(self):
            return SimpleNamespace(status=302)

        def close(self):
            pass

    patch(monkeypatch, "HTTPSConnection", Connection)
    with pytest.raises(ValueError, match="redirected"):
        tool._cached(tmp_path, True)
    patch(monkeypatch, "_download", lambda: b"not the pinned source")
    with pytest.raises(ValueError, match="SHA-256"):
        tool._cached(tmp_path, True)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("defect", ["missing", "nul", "traversal", "link", "duplicate", "declaration", "setuptools"])
def test_rejects_invalid_file_even_if_sdist_digest_is_current(monkeypatch, defect):
    data, _ = source(monkeypatch, defect=defect)
    with pytest.raises(ValueError):
        tool._source(data)


@pytest.mark.parametrize("defect", ["extra", "modified", "missing", "link", "report", "pip", "digest"])
def test_requires_matching_source_and_both_architectures(monkeypatch, tmp_path, defect):
    data, installed = source(monkeypatch)
    folder = graders(tmp_path, monkeypatch, installed, defect=defect)
    if defect == "digest":
        (folder / "Autograde-Python-Grader-linux-amd64.pyz").write_bytes(b"not even a ZIP")
    destination = tmp_path / "review.zip"
    (tmp_path / tool.SOURCE).write_bytes(data)
    with pytest.raises(ValueError):
        tool.build(folder, tmp_path, destination)
    assert not destination.exists()


def test_reproducible_external_review_zip_with_data_only(tmp_path, monkeypatch):
    data, installed = source(monkeypatch)
    folder = graders(tmp_path, monkeypatch, installed)
    (tmp_path / tool.SOURCE).write_bytes(data)
    output = tmp_path / "review.zip"
    result = tool.build(folder, tmp_path, output)
    assert result == dict(vendors=18, notices=21, matched_per_image=3,
                          sha256=sha256(output.read_bytes()).hexdigest())
    target = tmp_path / "another.zip"
    assert tool.build(folder, tmp_path, target) == result and target.read_bytes() == output.read_bytes()
    with pytest.raises(ValueError):
        tool.build(folder, tmp_path, output)
    with pytest.raises(ValueError):
        tool.build(folder, tmp_path, folder / "mistake.zip")
    with pytest.raises(ValueError):
        tool.build(folder, folder, tmp_path / "in-place.zip")
    with zipfile.ZipFile(output) as archive:
        files = archive.namelist()
        assert len(files) == len(set(files)) == 24
        review = json.loads(archive.read("review.json"))
        assert review["license_review_complete"] is review["production_approved"] is False
        assert {m["arch"] for m in review["images"]} == {"arm64", "amd64"}
        assert review["matched_sha256"] == {n: sha256(raw).hexdigest() for n, raw in installed.items()}
        assert len(review["vendors"]) == 18
        for item in review["vendors"]:
            declaration = item["name"] + "==" + item["version"]
            assert [n["source"] for n in item["notices"]] == [tool.PREFIX + x for x in tool.NOTICES[declaration]]
            for entry in item["notices"]:
                path = entry["path"]
                assert path.startswith("notices/") and path.endswith(".txt")
                assert path.encode() in archive.read("README.md")
                assert archive.read(path) == f"notice {entry['source'].removeprefix(tool.PREFIX)}\r\n".encode()
                assert sha256(archive.read(path)).hexdigest() == entry["sha256"]
        lines = archive.read("SHA256SUMS").decode().splitlines()
        assert lines == [f"{sha256(archive.read(n)).hexdigest()}  {n}" for n in files if n != "SHA256SUMS"]
        assert not any(b"DO_NOT_INCLUDE_CODE" in archive.read(n) for n in files)
