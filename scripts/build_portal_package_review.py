"""Bind three server archives to their actual npm source comparisons.

Only 'collect' accesses the network. 'build' checks independently pinned
signature records, publication artifacts, and the installed manifests offline.
It never reissues a server ZIP, signs a release, or makes a license decision.
"""
from __future__ import annotations

import argparse
from base64 import b64decode, b64encode
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
import zipfile

if __package__:
    from . import build_portal_delivery as delivery, portal_origins as origins
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_portal_delivery as delivery
    import portal_origins as origins


NAME = "Autograde-Portal-R10.35-Review"
STUDIO_NAME = "Autograde-Portal-R10.38-Review"
SEMESTER_NAME = "Autograde-Portal-R10.39-Review"
RECOVERY_NAME = "Autograde-Portal-R10.40-Review"
RESUME_NAME = "Autograde-Portal-R10.41-Review"
_MIXED = {
    delivery.STUDIO_RELEASE: STUDIO_NAME,
    delivery.CHECK_RELEASE: SEMESTER_NAME,
    delivery.RECOVERY_RELEASE: RECOVERY_NAME,
    delivery.RESUME_RELEASE: RESUME_NAME,
}
# Canonical component rows and evidence hashes from the approved *input*
# R10.35 Mac review. This is independent of the more recent installer pin.
MAC_WEB_PIN = "1004be2334dc6e96b1fbe2bafd99fd084d99206e11b31051a254d7da9790e242"
TARGETS = {
    "linux-x64": (delivery.UBUNTU_AMD64, "Ubuntu-24.04-amd64", "Ubuntu 24.04 · x86-64"),
    "linux-arm64": (delivery.UBUNTU, "Ubuntu-24.04-arm64", "Ubuntu 24.04 · ARM64"),
    "mac": ("R10.35.1", "macOS-arm64", "Mac · Apple Silicon"),
}
VERIFIED = {
    "mac": origins.VERIFICATION_PIN,
    "linux-x64": "39615704c9dbf8cbd7dc415fcd0c0ff2f054f44589cdefecb716b4c9681be0fc",
    "linux-arm64": "73eeba512e7287d62c4a8c47fefcbded5760fed1b22d8d64f22e8c50bb2097dd",
}
# The other 19 public sources have the same URL and bytes across hosts.
NATIVE = {
    "linux-x64": {
        "swc-manifest": "c076a22429e775724819c7f11c631842a9b1cbfe23750093875a67c44406f83c",
        "swc.json": "d7efc4d59dd97b9aa68ee2b40b74252bdf29fcd6280b9e595691888c835abae4",
        "swc.att": "b2976d207666193c44f0ed544d2b75d1d8b498d6d0f620dbb32f8a68f439a974",
        "vips.json": "f88163320513e36d7dd201d0587c95d4bb4bd4a2e77901754a20647e803e7507",
        "vips.att": "ed879c4d27973dacada349c8a5645d31a56040bb735fd0997ef225d30f78f56b",
    },
    "linux-arm64": {
        "swc-manifest": "58f0bad40fc234983cd80e550288487e2ca635b2a64946d3da6f41db7309cc0d",
        "swc.json": "b83fb689b0895b6ef4c4690998865e185e6c7f6df47c0e38589efaef90170e0e",
        "swc.att": "465e9177b46ea14a11620548313247cf52362674dfd895a88083ea89c2bf5333",
        "vips.json": "ae6886fe1b96901cbf85c41740938dfa57dc74e1435c5ed084803086a474f9c5",
        "vips.att": "e8536a6a822999c70f0603a74fd5332ca658349e12c6b07d3844a7fc905b0763",
    },
}
FLAGS = dict(production_approved=False, license_review_complete=False, publisher_signed=False)
SIGNED = {"env", "next", "swc", "vips"}
_require = origins._require


def _encode(obj):
    return (json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()


def _catalog(platform):
    _require(platform in TARGETS, "지원 서버를 확인하세요.")
    sources = origins._sources()
    if platform != "mac":
        for key, pin in NATIVE[platform].items():
            variant = platform + ("-gnu" if key.startswith("swc") else "")
            url = sources[key]["url"].replace("darwin-arm64", variant)
            _require(url != sources[key]["url"], "플랫폼별 원문 경로를 확인하세요.")
            sources[key] = dict(url=url, sha256=pin)
    return sources


def _names(platform):
    if platform == "mac":
        return origins.NAMES.copy()
    _require(platform in TARGETS, "지원 서버를 확인하세요.")
    return dict(origins.NAMES, swc="@next/swc-" + platform + "-gnu", vips="@img/sharp-libvips-" + platform)


def _fetch_tarball(cache, info):
    dist = info["dist"]
    name, version = info["name"], info["version"]
    url = f"https://registry.npmjs.org/{name}/-/{name.split('/')[-1]}-{version}.tgz"
    _require(dist["tarball"] == url and dist["integrity"].startswith("sha512-"), "npm 원본 경로를 확인하세요.")
    digest = b64decode(dist["integrity"][7:], validate=True).hex()
    _require(len(digest) == 128, "npm SHA-512를 확인하세요.")
    path = cache / "_cacache/content-v2/sha512" / digest[:2] / digest[2:4] / digest[4:]
    if not path.exists():
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            subprocess.run(["curl", "-q", "--proto", "=https", "--silent", "--fail", "--max-filesize",
                            str(80 << 20), "--connect-timeout", "10", "--max-time", "120", url],
                           check=True, stdout=stream)
    origins.npm._tarball(cache, dist["integrity"])


def collect(cache):
    cache = cache.absolute()
    _require(cache.parent.resolve(strict=True) == cache.parent, "새 폴더의 상위 경로를 확인하세요.")
    cache.mkdir(mode=0o700)
    shared = {}
    for host in TARGETS:
        catalog = _catalog(host)
        folder = cache / host
        origins._fetch_catalog(folder, {k: v for k, v in catalog.items() if v["sha256"] not in shared})
        for key, ref in catalog.items():
            path = folder / key
            if not path.exists():
                path.write_bytes(shared[ref["sha256"]])
            raw = origins._pinned(path, ref["sha256"])
            shared[ref["sha256"]] = raw
            if key.endswith(".json"):
                _fetch_tarball(cache / "npm-cache", json.loads(raw))
    return dict(fetched_sources=len(shared), signature_check_required=True)


def _rows(report, platform):
    names = _names(platform)
    rows = [c for c in report["components"] if c["group"] == "웹 포털"]
    web = {c["path"]: c for c in rows}
    _require(len(web) == len(rows) == 66 and sorted(c["name"] for c in rows if not c["notices"]) ==
             sorted(names[k] for k in origins.PUBLISH), "웹 포털 구성과 직접 고지 목록이 다릅니다.")
    _require(all("node_modules/" + name in web for name in names.values()), "최상위 설치 목록을 확인하세요.")
    result = {k: web["node_modules/" + name] for k, name in names.items()}
    _require(all(r["name"] == names[k] for k, r in result.items()), "웹 패키지 대상을 확인하세요.")
    return result


def _mac_web_snapshot(archive, prefix, report):
    web = [c for c in report["components"] if c["group"] == "웹 포털"]
    expected = {path for row in web for path in row["origins"]}
    files = [n[len(prefix):] for n in archive.namelist()
             if n.startswith((prefix + "notices/npm/", prefix + "notices/origins/"))]
    _require(len(files) == len(expected) and set(files) == expected, "웹 패키지의 고지 파일 목록이 다릅니다.")
    hashes = {name: sha256(archive.read(prefix + name)).hexdigest() for name in files}
    snapshot = sha256(_encode(dict(components=web, files=hashes))).hexdigest()
    _require(snapshot == MAC_WEB_PIN, "R10.35 Mac의 패키지와 고지 대조 근거가 달라졌습니다.")
    return dict(reference_release="R10.35", components=len(web), files=len(files), sha256=snapshot)


def _original(path, platform, mac_release=None):
    profile, host, label = TARGETS[platform]
    release = "R10.35"
    _require(mac_release is None or mac_release in _MIXED, "검토할 Mac 설치본 버전을 확인하세요.")
    if mac_release and platform == "mac":
        profile = release = mac_release
    name, size, digest = delivery.RELEASES[profile]["institution"]
    meta = dict(label=label, name=name, bytes=size, sha256=digest)
    data = origins.base._pinned(path, digest, size)
    _require(len(data) == size, "기관 ZIP 크기가 다릅니다.")
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        prefix = name[:-4] + "/"
        report = json.loads(archive.read(prefix + "review.json"), object_pairs_hook=origins._unique)
        _require(report["host"] == host and report["release"] == release
                 and report["evaluation_only"] is True and all(report[k] is False for k in FLAGS),
                 "시험 설치본의 버전과 범위를 확인하세요.")
        rows = _rows(report, platform)
        if mac_release:
            meta.update(label=label + " · " + release, release=release)
            if platform == "mac":
                meta["web_snapshot"] = _mac_web_snapshot(archive, prefix, report)
        supplements = {rows["vips"]["origins"][key]: archive.read(prefix + key)
                       for key in rows["vips"]["supplements"]}
        previous = {n[len(prefix):]: archive.read(n) for n in archive.namelist()
                    if n.startswith(prefix + "notices/origins/")}
    return meta, rows, supplements, previous


def _evidence(folder, platform):
    catalog = _catalog(platform)
    sources = {key: origins._pinned(folder / key, ref["sha256"]) for key, ref in catalog.items()}
    sig = origins._pinned(folder / "result.json", VERIFIED[platform])
    record = json.loads(sig, object_pairs_hook=origins._unique)
    verified = {v["key"]: v for v in record["verified"]}
    _require(record["schema"] == "autograde.portal-origins.v1" and len(record["verified"]) == 4
             and set(verified) == SIGNED, "빌드 출처 검증 기록을 확인하세요.")
    for key in SIGNED:
        _require(verified[key]["attestation_sha256"] == catalog[key + ".att"]["sha256"]
                 and verified[key]["commit"] == origins.COMMITS[key], "검증 기록의 출처가 다릅니다.")
    return catalog, sources, verified, sig


def _compare(path, platform, cache, mac_release=None):
    meta, rows, supplements, previous = _original(path, platform, mac_release)
    catalog, sources, verified, sig = _evidence(cache / platform, platform)
    packages = {key: origins._registry(key, row, sources, verified, cache / "npm-cache")
                for key, row in rows.items()}
    origins._check_packages(packages, sources)
    _require(supplements == {"package/" + n: packages["vips"][n] for n in ("README.md", "versions.json")},
             "libvips 보완 자료가 설치본과 다릅니다.")
    copies = {k: sha256(v).hexdigest() for k, v in sorted(packages["client"].items())}
    evidence, items = {}, []
    for key in ("client", "vips", "swc", "env", "sx"):
        row = rows[key]
        # Recreate the report independently. Never promote a related file to a direct notice.
        row["origins"] = {n: row["origins"][n] for n in row["supplements"]}
        origins._attach(key, rows, verified, sources, catalog, evidence, copies)
        links = [{"path": n, "label": row["origins"][n]} for n in row["upstream"]]
        items.append(dict(key=key, name=row["name"], version=row["version"], license=row["license"],
                          dev=row["dev"], optional=row["optional"], tar_sha256=row["sha256"],
                          manifest_sha256=row["manifest_sha256"], direct_notice=False,
                          **row["comparison"], links=links))
    _require((platform == "mac" and evidence == previous) or (platform != "mac" and not previous),
             "기존 고지 대조 기록과 재검증한 기록이 다릅니다.")
    for item in items:
        if item["key"] == "vips":
            for name, data in sorted(supplements.items()):
                dest = "notices/" + name + ".txt"
                evidence[dest] = data
                item["links"].append(dict(label="설치본 " + name, path=dest))
    evidence.update({"catalog.json": _encode(catalog), "verification.json": sig})
    return dict(**meta, signature_record_sha256=VERIFIED[platform], items=items), evidence


def _hash_source(content):
    return "'sha256-" + b64encode(sha256(content.encode()).digest()).decode() + "'"


def _render(index):
    template = Path(__file__).with_name("portal_package_review.html").read_text(encoding="utf-8")
    # Preserve the original R10.35 artifact, including its script hash. A mixed
    # receipt must identify the selected installer, never the review ZIP.
    mixed = index.get("schema") == "autograde.portal-package-review.v2"
    if mixed:
        targets = index["targets"]
        mac = targets["mac"]["release"]
        _require(mac in _MIXED and all(targets[t]["release"] == "R10.35" for t in TARGETS if t != "mac"),
                 "대조할 Mac과 Ubuntu의 버전을 확인하세요.")
    tags = {
        "@VERSIONS@": f"Mac {mac} · Ubuntu R10.35" if mixed else "R10.35",
        "@RETRY@": f"Mac {mac} 또는 Ubuntu R10.35" if mixed else "서버용 R10.35",
        "@RELEASE@": "t.release" if mixed else "report.release",
        "@DOWNLOAD@": "'Autograde-' + t.release + '-'" if mixed else "'Autograde-R10.35-'",
    }
    for key, value in tags.items():
        _require(template.count(key) == (2 if key == "@VERSIONS@" else 1), "검토 화면의 버전 표시를 확인하세요.")
        template = template.replace(key, value)
    source = _encode(index).decode().replace("<", "\\u003c")
    _require(template.count("@DATA@") == 1, "검토 화면을 확인하세요.")
    template = template.replace("@DATA@", source)
    for tag in ("script", "style"):
        content = template.split("<" + tag + ">")[1].split("</" + tag + ">")[0]
        template = template.replace("@" + tag.upper() + "@", _hash_source(content))
    return template.encode()


def build(cache, archives, output, *, faculty_studio=False, semester_check=False,
          receipt_recovery=False, resume_practice=False):
    versions = {
        delivery.STUDIO_RELEASE: faculty_studio,
        delivery.CHECK_RELEASE: semester_check,
        delivery.RECOVERY_RELEASE: receipt_recovery,
        delivery.RESUME_RELEASE: resume_practice,
    }
    selected = [version for version, enabled in versions.items() if enabled]
    _require(len(selected) <= 1, "Mac 검토 버전은 한 가지만 선택하세요.")
    mac_release = selected[0] if selected else None
    name = _MIXED.get(mac_release, NAME)
    _require(output.name == name + ".zip" and not os.path.lexists(output), "새 검토 ZIP 경로를 지정하세요.")
    _require(set(archives) == set(TARGETS), "세 설치 ZIP이 모두 필요합니다.")
    table, files = {}, {}
    for platform in TARGETS:
        table[platform], records = _compare(archives[platform], platform, cache, mac_release)
        files.update({f"{platform}/{k}": v for k, v in records.items()})
    index = dict(targets=table, evaluation_only=True, **FLAGS)
    if mac_release:
        index.update(schema="autograde.portal-package-review.v2")
    else:
        index.update(schema="autograde.portal-package-review.v1", release="R10.35")
    files["review.json"] = _encode(index)
    files["START.html"] = _render(index)
    files["SHA256SUMS"] = "".join(f"{sha256(v).hexdigest()}  {k}\n" for k, v in sorted(files.items())).encode()
    data = origins.base.review._archive(dict(sorted(files.items())), name + "/")
    origins.base.review._publish(output.absolute(), data)
    return dict(files=len(files), bytes=len(data), sha256=sha256(data).hexdigest(), **FLAGS)


def main():
    parser = argparse.ArgumentParser(description="설치 ZIP 3종의 npm 고지와 검토 자료를 대조합니다.")
    commands = parser.add_subparsers(dest="mode", required=True)
    for task in ("collect", "build"):
        cmd = commands.add_parser(task, help="공개 자료 수집 · 네트워크 사용" if task == "collect" else "오프라인 대조")
        cmd.add_argument("--cache", required=True, type=Path)
    for key in TARGETS:
        cmd.add_argument("--" + key, dest=key, required=True, type=Path)
    versions = cmd.add_mutually_exclusive_group()
    versions.add_argument("--faculty-studio", action="store_true",
                          help="Mac R10.38과 Ubuntu R10.35 두 종을 대조합니다. 기본값은 세 설치본 모두 R10.35입니다.")
    versions.add_argument("--semester-check", action="store_true",
                          help="Mac R10.39와 Ubuntu R10.35 두 종을 대조합니다.")
    versions.add_argument("--receipt-recovery", action="store_true",
                          help="Mac R10.40과 Ubuntu R10.35 두 종을 대조합니다.")
    versions.add_argument("--resume-practice", action="store_true",
                          help="Mac R10.41과 Ubuntu R10.35 두 종을 대조합니다.")
    cmd.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.mode == "collect":
            result = collect(args.cache)
        else:
            result = build(args.cache, {k: vars(args)[k] for k in TARGETS}, args.output,
                           faculty_studio=args.faculty_studio, semester_check=args.semester_check,
                           receipt_recovery=args.receipt_recovery, resume_practice=args.resume_practice)
        print(json.dumps(result))
    except (ValueError, OSError, KeyError, IndexError, tarfile.TarError, zipfile.BadZipFile,
            subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
