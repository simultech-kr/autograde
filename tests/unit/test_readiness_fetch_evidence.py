"""Exercise fetch evidence with four small, independently pinned transfer fixtures."""
from base64 import b64encode
from hashlib import sha512
from io import BytesIO
import json
import os
from pathlib import Path
import sys
import tarfile
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import readiness_fetch_evidence as fetch
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Institution transfer sets require POSIX files")
ENTRY = b"// https://github.com/Ethan-Arrowood/undici-fetch\nexample()"
NOTICE = b"Example attribution"


def _package(index=ENTRY, count=11, notice=NOTICE, version=fetch.VERSION):
    source = {"package.json": json.dumps(dict(name="undici", version=version)).encode(),
              fetch.DIRECTORY + "LICENSE": notice, fetch.DIRECTORY + "index.js": index}
    source.update({fetch.DIRECTORY + f"file{i}.js": b"read_only()" for i in range(1, count)})
    data = BytesIO()
    with tarfile.open(mode="w:gz", fileobj=data) as archive:
        for key, raw in source.items():
            member = tarfile.TarInfo("package/" + key)
            member.size = len(raw)
            archive.addfile(member, BytesIO(raw))
    return data.getvalue()


def _transfer(root, target, package, monkeypatch, *, alias=False):
    edition, platform = target.split("/")
    baseline = "R10.49.18-" + edition
    path = root / (target + ".zip")
    path.parent.mkdir(exist_ok=True)
    with ZipFile(path, "w") as archive:
        archive.writestr(fetch.TARBALL, package)
        archive.writestr("fixture.txt", target)
        if alias:
            archive.writestr("npm/undici/other.tgz", package)
    pin = fetch.digest(path.read_bytes())
    monkeypatch.setitem(fetch.PACKS, f"{baseline}/{platform}", pin)
    return dict(dependency_baseline=baseline, target=platform, sha256=pin)


def _fixture(root, monkeypatch, **kwargs):
    package = _package(**kwargs)
    monkeypatch.setattr(fetch, "PARENT", fetch.digest(package))
    monkeypatch.setattr(fetch, "ENTRY", fetch.digest(ENTRY))
    monkeypatch.setitem(fetch.node.REF["undici-fetch"][2], "LICENSE", fetch.digest(NOTICE))
    keys = sorted(f"{edition}/{platform}" for edition in fetch.EDITIONS for platform in fetch.SYSTEMS)
    parent = dict(name="undici", group="npm", version=fetch.VERSION, evidence=fetch.PARENT,
                  integrity="sha512-" + b64encode(sha512(package).digest()).decode("ascii"), targets=keys)
    inner = dict(name="undici/lib/web/fetch", group="npm-nested", version="", targets=keys.copy(),
                 origin="undici/lib/web/fetch/LICENSE", evidence=fetch.digest(NOTICE),
                 notices=[f"notices/{fetch.digest(NOTICE)}.txt"])
    return dict(schema="autograde.opening-inventory.v1", release=fetch.handoff.READINESS_RELEASE,
                opening_sha256=fetch.handoff.READINESS_PINS[fetch.handoff.READINESS][1],
                transfers={key: _transfer(root, key, package, monkeypatch) for key in keys},
                components=[parent, inner])


def test_read_only_record_separates_embedded_parent_and_reference_versions(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    report = _fixture(root, monkeypatch)
    before = json.dumps(report)
    result = fetch.collect(root, report)
    assert json.dumps(report) == before
    assert json.loads(json.dumps(result)) == result
    assert str(root) not in json.dumps(result)
    assert result["targets"] == sorted(report["transfers"])
    assert result["parent_version"] == "8.14.1" and result["parent_sha256"] == fetch.PARENT
    assert result["independent_version_confirmed"] is False
    assert result["comparison"]["version"] == "1.0.0-rc.4"
    assert result["code_file_count"] == len(result["code_files"]) == 11
    assert result["code_sha256"] == result["code_files"]["index.js"] == fetch.digest(ENTRY)
    assert result["notice_sha256"] == fetch.digest(NOTICE)
    assert "8.12.3" not in result["summary"] and "8.14.1" in result["summary"]


@pytest.mark.parametrize(("options", "reason"), [
    ({"version": "8.12.3"}, "npm 명세"),
    ({"notice": b"other"}, "고지 파일"),
    ({"count": 10}, "코드"),
    ({"index": ENTRY + b"changed"}, "코드"),
])
def test_same_licenses_do_not_prove_code_or_parent_identity(tmp_path, monkeypatch, options, reason):
    root = tmp_path.resolve()
    report = _fixture(root, monkeypatch, **options)
    with pytest.raises(ValueError, match=reason):
        fetch.collect(root, report)


@pytest.mark.parametrize("target", ["google/ubuntu-amd64", "standard/ubuntu-amd64",
                                    "google/macos-arm64", "standard/macos-arm64"])
def test_independently_checks_each_transfer(tmp_path, monkeypatch, target):
    root = tmp_path.resolve()
    report = _fixture(root, monkeypatch)
    (root / (target + ".zip")).write_bytes(b"not a reviewed archive")
    with pytest.raises(ValueError, match="ZIP 지문"):
        fetch.collect(root, report)


@pytest.mark.parametrize("alias", [True, False])
def test_reject_extra_or_different_parent_in_last_bundle(tmp_path, monkeypatch, alias):
    root = tmp_path.resolve()
    report = _fixture(root, monkeypatch)
    key = sorted(report["transfers"])[-1]
    report["transfers"][key] = _transfer(root, key, _package(index=b"modified"), monkeypatch, alias=alias)
    with pytest.raises(ValueError, match="수량" if alias else "상위 패키지"):
        fetch.collect(root, report)


@pytest.mark.parametrize("mismatch", ["outer", "duplicate", "integrity", "scope", "transfer", "reference"])
def test_reject_substituted_scope_and_claims(tmp_path, monkeypatch, mismatch):
    root = tmp_path.resolve()
    report = _fixture(root, monkeypatch)
    parent, inner = report["components"]
    if mismatch == "outer":
        report["opening_sha256"] = "0" * 64
    elif mismatch == "duplicate":
        report["components"].append(inner.copy())
    elif mismatch == "integrity":
        parent["integrity"] += "x"
    elif mismatch == "scope":
        inner["targets"].pop()
    elif mismatch == "transfer":
        report["transfers"].popitem()
    else:
        inner["version"] = "1.0.0-rc.4"
    with pytest.raises(ValueError):
        fetch.collect(root, report)
