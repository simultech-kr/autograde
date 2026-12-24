"""Cross-check the reviewed IDE notice sources and the Ubuntu student handoff.

Check the pinned hashes before parsing. Do not ship input HTML or binaries.
"""
from __future__ import annotations

from hashlib import file_digest, sha256
import io
import json
from pathlib import Path
import zipfile

from delivery_wheels import MIB, _members, _read, _require, _unique

CATALOG = "Autograde-IDE-0.5.34-Review.zip"
CATALOG_SHA = "7291554d30df5f373111fd4bab5f577669dfec0337ca38395a9490943a2767cd"
UBUNTU = "Autograde-Ubuntu-0.5.34-R9.4.zip"
UBUNTU_SHA = "9762a650215941003815beb92a8a8c4631c7f4aaf86ffa8b1eae4b79957a8719"
PREFIX = "notices/ide-sources/"


def _file(path: Path, limit: int):
    _require(path.is_file() and path.resolve(strict=True) == path.absolute()
             and 0 < path.stat().st_size <= limit, "검토할 IDE ZIP 파일과 용량을 확인하세요.")


def _verify_ubuntu(path, pins):
    _file(path, 1 << 30)
    # Keep a single descriptor to the large ZIP. Check all eight members,
    # including the student-facing install script, without unpacking them.
    prefix = UBUNTU.removesuffix(".zip") + "/"
    tar = "Autograde-IDE-0.5.34-linux-x64.tar.gz"
    names = {tar, tar + ".sha256", "START-HERE.md", "trial.json", "install-python-demo.sh",
             "check-linux-workbench.mjs", "check-ubuntu-classroom.mjs", "SHA256SUMS"}
    with path.open("rb") as stream:
        _require(file_digest(stream, "sha256").hexdigest() == UBUNTU_SHA, "Ubuntu 학생 ZIP의 SHA-256이 다릅니다.")
        stream.seek(0)
        with zipfile.ZipFile(stream) as package:
            entries = _members(package)
            _require(entries.keys() == {prefix + name for name in names}
                     and len(entries) == len(package.infolist()), "Ubuntu 학생 ZIP 구성이 다릅니다.")
            trial = json.loads(_read(package, entries[prefix + "trial.json"], MIB), object_pairs_hook=_unique)
            _require(trial["archiveSha256"] == pins["linux-0.5.34/" + tar]
                     and trial["vsixSha256"] == pins["autograde-vscode-0.5.34.vsix"]
                     and trial["status"] == "unsigned-trial" and trial["licenseReviewComplete"] is False,
                     "Ubuntu 학생 ZIP과 IDE 구성표가 다릅니다.")
            hashes = {}
            for name in sorted(names - {"SHA256SUMS"}):
                entry = entries[prefix + name]
                _require(0 < entry.file_size <= ((1 << 30) if name == tar else MIB), "Ubuntu 파일 용량 오류")
                with package.open(entry) as member:
                    hashes[name] = file_digest(member, "sha256").hexdigest()
            sums = "".join(f"{pin}  {name}\n" for name, pin in hashes.items()).encode()
            _require(sums == _read(package, entries[prefix + "SHA256SUMS"], MIB)
                     and hashes[tar] == trial["archiveSha256"], "Ubuntu 설치본 체크섬 오류")


def _catalog(path):
    _file(path, 8 * MIB)
    with path.open("rb") as stream:
        data = stream.read(8 * MIB + 1)
    _require(sha256(data).hexdigest() == CATALOG_SHA, "IDE 고지 ZIP의 SHA-256이 다릅니다.")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = _members(archive)
        _require(len(entries) == len(archive.infolist()) <= 1024
                 and sum(e.file_size for e in entries.values()) <= 64 * MIB, "IDE 고지 ZIP 구성이 다릅니다.")
        files = {k: _read(archive, e, 24 * MIB) for k, e in entries.items()}
    checksums = files.pop("SHA256SUMS")
    expected = "".join(f"{sha256(files[k]).hexdigest()}  {k}\n" for k in sorted(files))
    _require(checksums == expected.encode(), "IDE 원문 체크섬 오류")
    return files


def inspect_sources(catalog: Path, ubuntu: Path, ide: dict, notices: dict) -> tuple[dict, dict]:
    pins = {a["path"]: a["sha256"] for a in ide["artifacts"]}
    _verify_ubuntu(ubuntu, pins)
    files = _catalog(catalog)
    for path, data in notices.items():
        _require(files.pop(path, None) == data, "IDE 검토 자료와 설치본의 고지가 다릅니다.")
    # Preserve the IDE catalog's notice references. Its copies of packaged
    # notices were compared byte-for-byte above and are already in the review.
    extra = {}
    for filename, schema in (("catalog.json", "autograde.ide-notice-catalog.v1"),
                             ("report.json", "autograde.ide-supplemental-origin.v1"),
                             ("builtin.json", "autograde.builtin-origin.v1")):
        data = files.pop(filename)
        item = json.loads(data, object_pairs_hook=_unique)
        _require(item["schema"] == schema and item["review_sha256"] == pins["ide-notice-review.json"]
                 and item["license_review_complete"] is False and item["deployment_ready"] is False,
                 "IDE 고지 자료의 근거 또는 승인 상태가 다릅니다.")
        if filename == "catalog.json":
            _require(item["artifacts"] == ide["artifacts"] and item["extension"] == ide["extension"],
                     "IDE 구성표와 대조한 파일이 다릅니다.")
            index = item
        extra[PREFIX + filename] = data
    for filename in ("index.html", "origins.html", "builtin.html"):
        del files[filename]
    for path, data in files.items():
        _require(path == f"notices/{sha256(data).hexdigest()}.txt", "추가 IDE 원문 경로 오류")
    review = json.loads(notices[ide["review_path"]], object_pairs_hook=_unique)
    unused = set(files)
    counts = {}
    for key, platform in review["platforms"].items():
        entries = index["platforms"][key]
        rows = [r for r in entries["rows"] if r["kind"] in {"builtin", "supplemental", "own", "included"}]
        originals = {r["ref"]: r for r in platform["components"]}
        _require(entries["archive_sha256"] == platform["archive_sha256"] and
                 len(originals) == len(rows) == entries["components"], "IDE 설치 위치 수가 다릅니다.")
        for row in rows:
            base = originals.pop(row["ref"])
            _require((base["name"], base["version"], base["declarations"]) ==
                     (row["name"], row["version"], row["declared"])
                     and bool(base["notice_paths"]) == (row["kind"] == "included")
                     and bool(row["docs"]) == (row["kind"] != "own"), "IDE 고지와 설치 위치가 다릅니다.")
            for _, target in row["docs"]:
                _require(target in files or target in notices, "연결된 IDE 고지 원문이 없습니다.")
                unused.discard(target)
        counts[key] = {kind: sum(r["kind"] == kind for r in rows)
                       for kind in ("builtin", "supplemental", "own", "included")}
    _require(not unused and len(files) + ide["unique_notices"] == index["text_files"],
             "연결되지 않은 IDE 추가 고지입니다.")
    # The origin catalog and the product inventory use separate trees.
    # Some upstream license texts are identical to an installed file.
    unique_texts = {sha256(content).hexdigest() for name, content in notices.items()
                    if name.startswith("notices/ides/text/")}
    unique_texts.update(sha256(content).hexdigest() for content in files.values())
    return (dict(path=CATALOG, sha256=CATALOG_SHA, ubuntu_path=UBUNTU, ubuntu_sha256=UBUNTU_SHA, counts=counts,
                 text_files=index["text_files"], unique_texts=len(unique_texts),
                 catalog=PREFIX + "catalog.json", report=PREFIX + "report.json",
                 builtin=PREFIX + "builtin.json"), {**files, **extra})


# The Mac instructor bundle ships neither the Linux build nor a separate VSIX.
# Reuse only verified source evidence, not the previous release's product claims.
MAC_PLATFORM = "macos-native"
MAC_EXTENSION = "package:Contents/Resources/editor/app/extensions/autograde/package.json"


def _compare_mac_manifests(previous, current, *, extension):
    """Reject any change outside of the two first-party version identities."""
    _require(extension in ("0.5.36", "0.5.37", "0.5.38"), "Mac 내장 확장 버전 오류")
    old = {x["ref"]: x for x in previous["components"]}
    _require(len(old) == len(previous["components"]), "이전 Mac 명세에 중복 항목이 있습니다.")
    for row in current["components"]:
        ref = row["ref"]
        prior = old.pop(ref, None)
        _require(prior is not None, "Mac 원문에 대응하는 이전 명세가 없습니다.")
        if ref in {"autograde-extension", MAC_EXTENSION}:
            _require(prior["version"] == "0.5.34" and row["version"] == extension,
                     "Mac 내장 확장 버전 오류")
            prior = {**prior, "version": row["version"]}
            if ref == MAC_EXTENSION:
                prior["manifest_sha256"] = row["manifest_sha256"]
        _require(prior == row, "Mac 패키지의 버전, 해시, 선언 또는 고지 경로가 달라 재검토가 필요합니다.")
    _require(not old and all(previous[k] == current[k] for k in
             ("notice_sha256", "supplemental_notice_sha256", "unmatched_notice_paths",
              "manifest_files_without_name_or_version")), "Mac 고지 또는 하위 매니페스트가 다릅니다.")


def mac_sources(catalog, current, upstream_commit, index, evidence, *, extension="0.5.36"):
    """Return catalog rows and hashes to verify against actual Mac runtime bytes."""
    files = _catalog(catalog)
    review_path = "notices/ides/ide-notice-review.json"
    digest = sha256(files[review_path]).hexdigest()
    previous = json.loads(files[review_path], object_pairs_hook=_unique)["platforms"][MAC_PLATFORM]

    def reference(name, schema):
        item = json.loads(files[name], object_pairs_hook=_unique)
        _require(item["schema"] == schema and item["review_sha256"] == digest
                 and item["license_review_complete"] is False and item["deployment_ready"] is False,
                 "Mac 원문 참고 자료와 이전 검토가 다릅니다.")
        part = item["platforms"][MAC_PLATFORM]
        _require(part["archive_sha256"] == previous["archive_sha256"], "Mac 원문 참고 설치본 오류")
        return item, part

    old, catalog_mac = reference("catalog.json", "autograde.ide-notice-catalog.v1")
    report, supplements = reference("report.json", "autograde.ide-supplemental-origin.v1")
    builtin, _ = reference("builtin.json", "autograde.builtin-origin.v1")
    _require(old["extension"] == report["ide_version"] == builtin["ide_version"] == "0.5.34"
             and upstream_commit == report["upstream_commit"] == builtin["upstream_commit"],
             "Mac 원문과 내장 편집기의 버전이 일치하지 않습니다.")
    _compare_mac_manifests(previous, current, extension=extension)
    prefix = supplements["manifest_prefix"]
    first_party = {"autograde-ide", "autograde-extension", MAC_EXTENSION,
                   "package:" + prefix + "extensions/autograde-ide-profile/package.json"}
    addons = {a["ref"]: a for a in supplements["additional"] if a["ref"] not in first_party}
    builtins = {"package:" + prefix + a["path"]: a for a in builtin["manifests"]}
    components = {c["ref"]: c for c in current["components"]}
    rows, extra_files, orphans, pins = [], {}, [], {}
    by_digest = {sha256(evidence[name]).hexdigest(): name for name in set(index.values())}
    sub = {}
    for entry in catalog_mac["rows"]:
        ref, kind = entry["ref"], entry["kind"]
        if kind == "sub":
            sub[ref] = entry["sha256"]
            continue
        if kind == "orphan":
            _require(entry["docs"] == [[ref, index[ref]]], "연결되지 않은 Mac 고지 경로 오류")
            orphans.extend(entry["docs"])
            continue
        c = components.pop(ref)
        row = dict(ref=ref, kind=kind, name=c["name"], version=c["version"], declared=c["declarations"],
                   docs=[], attention=entry["attention"], note=entry["note"])
        if kind == "own":
            _require(ref in first_party and not entry["docs"], "제품 고유 항목 분류 오류")
            first_party.remove(ref)
            row["note"] = "제품 고유 항목입니다. 이전 버전의 자체 코드 대조 결과를 이 설치본에 적용하지 않습니다."
        elif kind in {"builtin", "included"}:
            if kind == "builtin":
                _require(builtins.pop(ref)["sha256"] == c["manifest_sha256"], "내장 확장 매니페스트 오류")
            else:
                _require(set(c["notice_paths"]) == {p for p, _ in entry["docs"]}, "설치 고지 참조 오류")
            for label, name in entry["docs"]:
                _require(index[label] == name and files[name] == evidence[name], "설치 고지 원문 불일치")
                row["docs"].append([label, name])
        else:
            _require(kind == "supplemental" and ref.startswith("package:") and ref.endswith("/package.json"),
                     "추가 원문 분류 오류")
            owner = addons.pop(ref)
            _require(owner["manifest_sha256"] == c["manifest_sha256"]
                     and owner["installed"] == len(owner["files"]), "추가 원문 구성요소 근거 오류")
            for path, detail in owner["files"].items():
                name = ref[len("package:"):-len("package.json")] + path
                _require(pins.setdefault(name, detail["sha256"]) == detail["sha256"],
                         "추가 원문 파일 해시 충돌")
            _require(entry["docs"] == [[n["path"], n["file"]] for n in owner["notices"]],
                     "추가 원문과 설치 위치 연결이 다릅니다.")
            extra_files[ref] = {**owner, "notices": []}
            for notice in owner["notices"]:
                label, name = notice["path"], notice["file"]
                raw = files[name]
                checksum = sha256(raw).hexdigest()
                _require(name == f"notices/{checksum}.txt" and checksum == notice["sha256"]
                         and b"\0" not in raw, "추가 원문 손상")
                target = by_digest.setdefault(checksum, PREFIX + "text/" + checksum + ".txt")
                evidence[target] = raw
                row["docs"].append([label, target])
                extra_files[ref]["notices"].append({**notice, "file": target})
        _require((kind == "own") == (not row["docs"]), "원문 연결 누락")
        rows.append(row)
    _require(not components and not addons and not builtins and not first_party
             and sorted(sub) == current["manifest_files_without_name_or_version"]
             and sorted(p for p, _ in orphans) == current["unmatched_notice_paths"],
             "Mac 명세의 구성요소 대조가 완료되지 않았습니다.")
    origins = dict(schema="autograde.instructor-mac-sources.v1", archive_sha256=current["archive_sha256"],
                   source=CATALOG, source_sha256=CATALOG_SHA, source_review_sha256=digest,
                   license_review_complete=False, deployment_ready=False, approved_for_production=False,
                   upstream_commit=upstream_commit, builtin=builtin["manifests"], supplemental=extra_files,
                   submanifests=sub, orphans=orphans)
    for ref, value in sub.items():
        _require(pins.setdefault(ref, value) == value, "하위 매니페스트 파일 해시 충돌")
    return rows, origins, pins
