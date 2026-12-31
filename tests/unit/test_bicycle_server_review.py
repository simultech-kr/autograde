"""Tiny offline replicas of the four machine receipts and two current installers."""
from hashlib import sha256
from io import BytesIO
import json
import tarfile
from zipfile import ZipFile

import pytest

from scripts import bicycle_server_review as review


def sha(raw):
    return sha256(raw).hexdigest()


def encoded(obj):
    return json.dumps(obj).encode()


def zipped(items):
    output = BytesIO()
    with ZipFile(output, "w") as archive:
        for path, data in items.items():
            archive.writestr(path, data)
    return output.getvalue()


TEXT = b"original\n"
NOTICE = f"notices/{sha(TEXT)}.txt"
WHEEL = "release/server.whl"
SUPPLEMENT = "site/studio_notices.json"


def prepare(tmp_path, monkeypatch, change=""):
    current, previous = tmp_path / "current", tmp_path / "previous"
    (current / "server").mkdir(parents=True)
    (previous / "notices").mkdir(parents=True)
    (previous / NOTICE).write_bytes(b"other" if change == "notice" else TEXT)
    monkeypatch.setattr(review, "PACKAGE_SHA", sha(b"{}"))
    targets = sorted(review.TARGETS)

    def component(group, name, origin, **kw):
        row = dict(group=group, name=name, origin=origin, declared="", issues=[],
                   version="1", evidence=sha(name.encode()), note="", notices=[NOTICE], targets=targets)
        row.update(kw)
        return row

    rows = [
        component("server", "school", "old.whl", notices=[], evidence=sha(b"old wheel")),
        component("browser", "js", "https://unused.invalid/", evidence=sha(TEXT), version="", issues=["inspect"]),
        component("python", "shared", "shared.whl"),
        component("python", "google", "google.whl", targets=[s for s in targets if s.startswith("google/")]),
        component("npm", "next", "node_modules/next", integrity="sha512-fixed"),
        component("npm-nested", "lib", "next/dist/lib", parent_sha256=sha(b"wrong" if change == "parent" else b"next")),
        component("npm-nested", "semver", "next/dist/compiled/semver/package.json", version="7.3.2"),
        component("python", "test", "test.whl"),
        component("npm", "optional", "node_modules/optional"),
    ]
    keys = [f"component-{i+1:04d}" for i in range(len(rows))]
    report = dict(release="R10.49.32", components=rows, kits={}, transfers={})
    vendor = {"index.js": b"rebuilt", "LICENSE": TEXT, "package.json": b'{"name":"semver","license":"ISC"}'}
    hashes = {name: sha(raw) for name, raw in vendor.items()}
    scope = dict(release=report["release"], environments={},
                 usage=dict(zip(keys, ["reference"] * 6 + ["replaced", "test", "optional"])),
                 replacement=dict(version="7.8.6", hashes=hashes, origin="next/dist/compiled/semver"))
    assets = {review.LOCK: encoded({"packages": {"node_modules/next": {
                  "version": "1", "integrity": "other" if change == "integrity" else "sha512-fixed"}}}),
              review.PROVENANCE: encoded(dict(replacement=dict(component="semver@7.8.6", files_sha256=hashes))),
              "scripts/next_semver_rebuild.py": b"driver",
              **{review.VENDOR + k: v for k, v in vendor.items()}}
    lab = zipped({"Autograde-Python-Lab.html": b"page"})
    wheel = zipped({SUPPLEMENT: b"new" if change == "supplement" else b"same",
                    "server.dist-info/METADATA": b"Name: school\nVersion: 2\n"})
    for edition in review.EDITIONS:
        google = edition == "google"
        assets[review.REQUIREMENTS] = b"".join(
            f"{name}==1 --hash=sha256:{sha(name.encode())}\n".encode()
            for name in (["shared", "google"] if google and change != "missing-google" else ["shared"]))
        old = sha(edition.encode())
        report["kits"][edition] = dict(archive_sha256=old, wheel_file=WHEEL, supplemental_file=SUPPLEMENT,
            supplemental_file_sha256=sha(b"same"), page_sha256=sha(b"page"), stock_zip_sha256=sha(lab))
        for machine in review.MACHINES:
            target = f"{edition}/{machine}"
            refs = [key for key, row in zip(keys, rows) if target in row["targets"]][:-2]
            scope["environments"][target] = dict(reference_count=len(refs), reference_components=refs, kit_sha256=old)
            pins = {k: sha(v) for k, v in assets.items()}
            if change == "one-machine" and target == "google/macos-arm64":
                del pins[review.LOCK]
            raw = zipped({"report.json": encoded(dict(kit=dict(kit_sha256=old, embedded_files_sha256=pins)))})
            path = previous / f"inventory/{target}.zip"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(raw)
            report["transfers"][target] = dict(inventory_sha256=sha(raw))
        sources = {**assets, WHEEL: wheel, review.LAB: lab, "web/package.json": b"{}", "src/" + SUPPLEMENT: b"same"}
        if google and change in sources:
            sources[change] += b"changed"
        release = dict(google_client_available=google, requirements_sha256=sha(assets[review.REQUIREMENTS]),
                       wheel_sha256=sha(wheel))
        bundle = {review.PREFIX + k: v for k, v in sources.items()}
        bundle["Autograde-Institution-Python/RELEASE.json"] = encoded(release)
        with tarfile.open(current / f"server/{edition}.tar.gz", "w:gz") as tar:
            for path, data in bundle.items():
                info = tarfile.TarInfo(path)
                info.size = len(data)
                tar.addfile(info, BytesIO(data))
    scope["report_sha256"] = sha(encoded(report))
    (previous / "report.json").write_bytes(encoded(report))
    (previous / "scope.json").write_bytes(encoded(scope))
    return current, previous, wheel


def test_installer_evidence_uses_current_wheel_and_compiled_replacement(tmp_path, monkeypatch):
    current, previous, wheel = prepare(tmp_path, monkeypatch)
    files = {}
    rows = review.collect(current, previous, files)
    assert files == {NOTICE: TEXT}
    by_name = {x["name"]: x for x in rows}
    assert len(rows) == len(by_name) == 7 and not {"test", "optional"} & by_name.keys()
    assert by_name["school"]["version"] == "2" and by_name["school"]["evidence"] == sha(wheel)
    assert by_name["school"]["issues"] and by_name["school"]["notices"] == []
    assert by_name["semver"]["version"] == "7.8.6" and by_name["semver"]["evidence"] == sha(b"rebuilt")
    assert by_name["semver"]["declared"] == "ISC"
    assert by_name["js"]["issues"] == ["inspect"] and by_name["js"]["version"] == ""
    assert by_name["google"]["targets"] == ["google/macos-arm64", "google/ubuntu-amd64"]
    assert all(x["origin"].startswith("source/") for x in rows)
    assert all("동봉" in by_name[n]["note"] for n in ("school", "js", "semver"))
    assert all("설치 시" in by_name[n]["note"] for n in ("google", "shared", "next", "lib"))


@pytest.mark.parametrize("change", [
    review.LOCK, review.REQUIREMENTS, review.LAB, review.VENDOR + "index.js", WHEEL, "web/package.json",
    "notice", "parent", "integrity", "supplement", "missing-google", "one-machine", "conflict",
])
def test_invalid_binding_never_leaves_a_partial_collection(tmp_path, monkeypatch, change):
    current, previous, _ = prepare(tmp_path, monkeypatch, change)
    files = {NOTICE: b"unrelated"} if change == "conflict" else {}
    before = files.copy()
    with pytest.raises(ValueError, match="기관 설치판 의존성 대조 실패"):
        review.collect(current, previous, files)
    assert files == before
