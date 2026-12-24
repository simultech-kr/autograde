"""Reconcile the R10.34 npm notice gaps against frozen publication evidence.

Only the explicit fetch subcommand uses the network. Reproducing an existing
review reads an independently recorded, pinned Sigstore test result. A build
never treats a notice in a sibling project as a direct notice or an approval.
"""
from __future__ import annotations

import argparse
from base64 import b64decode
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from urllib.parse import urlparse
import zipfile

if __package__:
    from . import build_portal_handoff as base, portal_notices_npm as npm
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_portal_handoff as base
    import portal_notices_npm as npm


LOCK = Path(__file__).resolve().with_name("portal_origins.lock.json")
LOCK_PIN = "0cdb4478a065e0831fe6b41c62afb554bfc86445bbce96021a41e862756a46bd"
BUNDLE_PIN = "51f19b36fb205f1e5f4db2e937ef35bf068361efe813e4aa17371b68f39303d7"
VERIFICATION_PIN = "33d4ab789b1e23901d1ceb2a4bb579217300016a94d4dfb746bdcf123db5d4b5"
NAME = base.NAME + "-review2"
NAMES = {"env": "@next/env", "swc": "@next/swc-darwin-arm64", "vips": "@img/sharp-libvips-darwin-arm64",
         "sx": "saxes", "client": "client-only", "next": "next"}
NEXT = "54b876b6b161b0ecda19562eb264bec637e60d6d"
VIPS = "ebb95f8add54eee8bed840e3fb587e4cbec857d7"
SAXES = "211fa0ebec9b628affc09219199639887174bfc3"
COMMITS = {"env": NEXT, "swc": NEXT, "next": NEXT, "vips": VIPS, "sx": SAXES}
CLIENT = {"index.js", "error.js", "package.json"}
COPY = "dist/compiled/client-only/"
# Gnulib carries a byte-for-byte copy of the GNU reference. Permit this
# alternate transport only for that one pinned text on a transport failure.
LGPL_MIRROR = ("https://raw.githubusercontent.com/coreutils/gnulib/"
               "d64d66cc4897d605f543257dcd038524a0a55215/doc/COPYING.LESSERv3")
PUBLISH = {
    "env": [("next-license", "Next.js 저장소 고지")],
    "swc": [("next-license", "Next.js 저장소 고지")],
    "sx": [("sx-license", "saxes LICENSE"), ("sx-authors", "saxes AUTHORS")],
    "vips": [("vips-notices", "sharp-libvips 구성 요소 고지"),
             ("vips-versions", "빌드 명세의 구성 버전 28개"),
             ("libvips-license", "libvips 8.18.7 원문"), ("nsgif-copying", "libnsgif 원문"),
             ("lgpl3", "참조 문서 · LGPL 3"), ("gpl3", "참조 문서 · GPL 3")],
    "client": [],
}


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _pinned(path: Path, expected: str):
    return base._pinned(path, expected, 500_000)


def _sources():
    return json.loads(_pinned(LOCK, LOCK_PIN))


def fetch(cache: Path):
    """Fetch only the exact public text files in the frozen catalog."""
    sources = _sources()
    _fetch_catalog(cache, sources)
    return {"captured": len(sources), "catalog_sha256": LOCK_PIN}


def _fetch_catalog(cache: Path, sources):
    """Use only source catalogs authenticated by the calling release tool."""
    cache = cache.absolute()
    _require(cache.parent.resolve(strict=True) == cache.parent, "원본 캐시의 상위 경로를 확인하세요.")
    cache.mkdir(mode=0o700)
    with TemporaryDirectory(dir=cache) as tmp:
        def download(key):
            row = sources[key]
            url = urlparse(row["url"])
            _require(url.scheme == "https" and url.netloc in {
                "registry.npmjs.org", "raw.githubusercontent.com", "www.gnu.org"
            } and re.fullmatch("[a-z0-9.-]+", key) and not key.startswith("."), "승인된 자료가 아닙니다.")
            path = Path(tmp) / key
            command = ["curl", "-q", "--proto", "=https", "--silent", "--fail", "--connect-timeout", "6",
                       "--max-time", "18", "--max-filesize", "500000", "--output", str(path)]
            try:
                subprocess.run(command + [row["url"]], check=True)
            except subprocess.CalledProcessError as exc:
                if key != "lgpl3" or exc.returncode not in {6, 7, 28}:
                    raise
                path.unlink(missing_ok=True)
                subprocess.run(command + [LGPL_MIRROR], check=True)
                print("GNU 원본 연결 지연으로 같은 해시의 Gnulib 문서를 대조합니다.", file=sys.stderr)
            _pinned(path, row["sha256"])

        with ThreadPoolExecutor(max_workers=4) as pool:
            list(pool.map(download, sources))
        for key in sources:
            os.link(Path(tmp) / key, cache / key)


def _unique(pairs):
    obj = dict(pairs)
    _require(len(obj) == len(pairs), "중복된 명세 필드입니다.")
    return obj


def _next(key, upstream, packaged):
    source = json.loads(upstream, object_pairs_hook=_unique)
    package = json.loads(packaged, object_pairs_hook=_unique)
    _require(key in ("env", "swc") and isinstance(source, dict) and isinstance(package, dict),
             "Next.js 명세가 잘못되었습니다.")
    if key == "swc":
        _require(source.get("version") == "0.0.0", "SWC 버전 템플릿이 변경되었습니다.")
        source["version"] = "16.4.6"
    _require(source == package, "Next.js 명세가 소스와 다릅니다.")


def _saxes(upstream, packaged):
    flag = b'  "private": true,\n'
    _require(upstream.count(flag) == 1 and upstream.replace(flag, b"") == packaged, "saxes 명세가 다릅니다.")


def _copies(standalone, bundled):
    _require(standalone.keys() == CLIENT and standalone == bundled, "client-only 사본이 다릅니다.")


def _vips(properties, notices, versions, readme):
    source = {}
    for line in properties.decode("ascii").splitlines():
        match = re.fullmatch(r"VERSION_([A-Z0-9_]+)=([a-zA-Z0-9.+_-]+)", line)
        _require(match, "libvips 버전 형식을 확인하세요.")
        name = match[1].lower().replace("_", "-")
        _require(name not in source, "libvips 명세의 중복된 항목입니다.")
        source[name] = match[2]
    _require(len(source) == 28 and source.get("vips") == "8.18.7"
             and source == json.loads(versions, object_pairs_hook=_unique), "libvips 구성 버전이 다릅니다.")
    marker = b"## Licensing\n"
    body = notices.partition(b"\n")[2]
    _require(body.strip() and readme.count(marker) == 1 and readme.partition(marker)[2] == body,
             "libvips 배포본의 고지와 다릅니다.")


def _members(data, key):
    """Read the compared members only, after verifying both archive hashes."""
    wanted = {"package.json"}
    if key == "client":
        wanted = CLIENT
    if key == "next":
        wanted = wanted | {"license.md"} | {COPY + f for f in CLIENT}
    if key in ("sx", "vips"):
        wanted.add("README.md")
    if key == "vips":
        wanted.add("versions.json")
    output = {}
    with npm._LimitedGzip(fileobj=io.BytesIO(data)) as stream, tarfile.open(fileobj=stream, mode="r|") as tar:
        for file in tar:
            name = file.name.removeprefix("package/")
            if name not in wanted and key != "client" and not (key == "next" and name.startswith(COPY)):
                continue
            _require(name in wanted and file.name == "package/" + name and name not in output
                     and file.isreg() and not file.issparse() and file.size <= 100_000,
                     "npm 비교 파일을 확인하세요.")
            output[name] = tar.extractfile(file).read()
    _require(output.keys() == wanted, "npm 비교 파일이 누락되었습니다.")
    return output


def _registry(key, row, cache, verified, npm_cache):
    info = json.loads(cache[key + ".json"])
    _require((info["name"], info["version"], info["license"], info["dist"]["integrity"]) ==
             (row["name"], row["version"], row["license"], row["integrity"]), "npm 등록 정보가 다릅니다.")
    if key in ("sx", "vips"):
        _require(info["gitHead"] == COMMITS[key], "npm의 커밋이 다릅니다.")
    if key in ("env", "swc", "next", "vips"):
        signed = verified[key]
        att = cache[key + ".att"]
        _require(signed["attestation_sha256"] == sha256(att).hexdigest()
                 and signed["commit"] == COMMITS[key], "빌드 출처 기록이 다릅니다.")
        entry, = [x for x in json.loads(att)["attestations"]
                  if x["predicateType"] == "https://slsa.dev/provenance/v1"]
        statement = json.loads(b64decode(entry["bundle"]["dsseEnvelope"]["payload"], validate=True))
        subject, = statement["subject"]
        _require(subject["digest"]["sha512"] == b64decode(row["integrity"][7:], validate=True).hex(),
                 "서명된 패키지와 설치 대상이 다릅니다.")
    archive = npm._tarball(npm_cache, row["integrity"])
    _require(sha256(archive).hexdigest() == row["sha256"], "npm 원본이 다릅니다.")
    files = _members(archive, key)
    _require(sha256(files["package.json"]).hexdigest() == row["manifest_sha256"], "설치 명세가 다릅니다.")
    return files


_DETAILS = {
    "env": ("Next.js와 같은 발행 커밋입니다. 저장소의 패키지 명세와 설치 명세의 JSON 값이 모두 일치합니다.",
            "저장소 고지의 적용 범위와 dotenv 등 빌드에 포함된 코드의 고지를 검토하세요."),
    "swc": ("Next.js와 같은 발행 커밋입니다. 원본의 버전 0.0.0을 16.4.6으로 바꾸면 명세가 일치합니다.",
            "네이티브 바이너리에 포함된 Rust 구성 요소와 고지를 별도로 확인하세요."),
    "vips": ("빌드 커밋의 고지 본문이 배포 README와 일치합니다. 구성 버전 28개를 대조했습니다.",
             "libvips 본체와 함께 빌드된 각 라이브러리의 고지, 소스 제공 범위를 검토하세요. 참조 문서는 별도 자료입니다."),
    "sx": ("npm에 기록된 커밋과 README가 일치합니다. 비공개 설정 한 줄을 제외한 패키지 명세도 일치합니다.",
           "발행 커밋의 LICENSE와 AUTHORS를 검토하세요. 이 비교에 빌드 출처 서명은 없습니다."),
    "client": ("Next.js 16.4.6에 포함된 사본과 배포 파일 3개의 내용이 일치합니다.",
               "원본 저장소와 저작권 고지는 미확인입니다. 사본의 일치만으로 원저작자를 지정할 수 없습니다."),
}


def _original(path):
    blob = base._pinned(path, BUNDLE_PIN)
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        files = {n.removeprefix(base.NAME + "/"): z.read(n) for n in z.namelist()}
    report = json.loads(files["review.json"])
    _require(len(files) == 447 and report["production_approved"] is False
             and report["license_review_complete"] is False and report["release"] == base.RELEASE
             and all(sha256(files[name]).hexdigest() == pin for name, pin in base.PINS.items()),
             "원본 설치 자료의 버전을 확인하세요.")
    return files, report


def _check_packages(packages, sources):
    _next("env", sources["env-manifest"], packages["env"]["package.json"])
    _next("swc", sources["swc-manifest"], packages["swc"]["package.json"])
    _saxes(sources["sx-manifest"], packages["sx"]["package.json"])
    _require(packages["sx"]["README.md"] == sources["sx-readme"]
             and packages["next"]["license.md"] == sources["next-license"],
             "원본 문서와 설치 패키지가 일치하지 않습니다.")
    _copies(packages["client"], {k[len(COPY):]: v for k, v in packages["next"].items() if k.startswith(COPY)})
    _vips(sources["vips-versions"], sources["vips-notices"],
          packages["vips"]["versions.json"], packages["vips"]["README.md"])
    _require(b"version: '8.18.7'," in sources["libvips-meson"], "libvips 소스의 버전을 확인하세요.")


def _attach(key, rows, verified, sources, catalog, files, copies):
    row = rows[key]
    summary, remaining = _DETAILS[key]
    kind = "attested" if key in verified else ("revision" if key == "sx" else "copy")
    comparison = dict(kind=kind, summary=summary, remaining=remaining, commit=COMMITS.get(key, ""))
    row.update(upstream=[], comparison=comparison)
    used = {
        "env": ["env.json", "env.att", "env-manifest", "next.json", "next.att"],
        "swc": ["swc.json", "swc.att", "swc-manifest", "next.json", "next.att"],
        "vips": ["vips.json", "vips.att", "libvips-meson"],
        "sx": ["sx.json", "sx-manifest", "sx-readme"],
        "client": ["client.json", "next.json", "next.att"],
    }[key]
    lines = [row["name"] + " " + row["version"], "", summary, remaining, "",
             "npm SHA-512", row["integrity"], "패키지 SHA-256", row["sha256"],
             "설치된 package.json SHA-256", row["manifest_sha256"]]
    if key == "client":
        lines += ["", "대조 대상  next 16.4.6 · dist/compiled/client-only", rows["next"]["sha256"]]
        lines += [f"{digest}  {name}" for name, digest in copies.items()]
    if key in verified:
        lines += ["", "빌드 출처 서명 대조", verified[key]["workflow"], verified[key]["commit"]]
    if key == "sx":
        lines += ["", "npm gitHead", SAXES]
    lines += ["", "대조에 사용한 공개 자료와 SHA-256"]
    for source in used + [s for s, _ in PUBLISH[key]]:
        lines.extend(["", catalog[source]["url"], catalog[source]["sha256"]])
    lines += ["", "이 기록은 검토 자료입니다. Autograde 발행자 서명과 재배포 승인은 별도입니다."]
    evidence = [("check-" + key, "출처·대조 항목과 해시", ("\n".join(lines) + "\n").encode())]
    evidence.extend((name, label, sources[name]) for name, label in PUBLISH[key])
    for name, label, raw in evidence:
        path = "notices/origins/" + name + ".txt"
        _require(files.setdefault(path, raw) == raw and path not in row["origins"], "고지 파일 경로가 겹칩니다.")
        row["origins"][path] = label
        row["upstream"].append(path)


def assemble(original, cache, verification, npm_cache):
    files, report = _original(original)
    catalog = _sources()
    sources = {key: _pinned(cache / key, ref["sha256"]) for key, ref in catalog.items()}
    record = json.loads(_pinned(verification, VERIFICATION_PIN))
    verified = {v["key"]: v for v in record["verified"]}
    _require(set(verified) == {"env", "swc", "next", "vips"}, "빌드 출처 검증 결과를 확인하세요.")
    web = {row["path"]: row for row in report["components"] if row["group"] == "웹 포털"}
    rows = {k: web["node_modules/" + n] for k, n in NAMES.items()}
    _require({row["name"] for row in web.values() if not row["notices"]} == {NAMES[k] for k in PUBLISH},
             "웹 패키지의 검토 목록이 다릅니다.")
    packages = {key: _registry(key, row, sources, verified, npm_cache) for key, row in rows.items()}
    _check_packages(packages, sources)
    copies = {p: sha256(v).hexdigest() for p, v in sorted(packages["client"].items())}
    for key in PUBLISH:
        _attach(key, rows, verified, sources, catalog, files, copies)

    report["origins_review"] = dict(base_sha256=BUNDLE_PIN, catalog=catalog, catalog_sha256=LOCK_PIN,
                                    signature_record=record, signature_record_sha256=VERIFICATION_PIN,
                                    publisher_signed=False, client_copy_sha256=copies)
    report["limits"].append("npm 빌드 출처 서명은 개별 패키지에 관한 것입니다. Autograde의 발행자 서명은 별도입니다.")
    # Include original categories unchanged, even for exact repository matches.
    referenced = [*report["components"], *({"supplements": row["upstream"]} for row in rows.values()
                                            if row.get("upstream"))]
    report["files"] = base._notice_index(referenced, {n: v for n, v in files.items() if n.startswith("notices/")})
    files["review.json"] = (json.dumps(report, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
    files["START.html"] = base.portal_handoff_page.render(report)
    files["SHA256SUMS"] = "".join(f"{sha256(v).hexdigest()}  {n}\n" for n, v in sorted(files.items())
                                  if n != "SHA256SUMS").encode()
    return files


def build(output, **inputs):
    _require(output.name == NAME + ".zip" and not os.path.lexists(output), "새 검토 ZIP 경로를 지정하세요.")
    files = assemble(**inputs)
    content = base.review._archive(dict(sorted(files.items())), NAME + "/")
    base.review._publish(output.absolute(), content)
    return dict(sha256=sha256(content).hexdigest(), files=len(files), production_approved=False,
                license_review_complete=False, publisher_signed=False)


def main():
    parser = argparse.ArgumentParser(description=f"{base.RELEASE} 웹 패키지의 출처를 대조한 기관 검토본을 만듭니다.")
    modes = parser.add_subparsers(required=True)
    get = modes.add_parser("fetch", help="승인된 공개 자료만 새 폴더로 받습니다.")
    get.set_defaults(action=fetch)
    get.add_argument("--cache", required=True, type=Path)
    pack = modes.add_parser("build", help="공개 자료를 오프라인에서 대조합니다.")
    pack.set_defaults(action=build)
    for arg in ["original", "cache", "verification", "npm-cache", "output"]:
        pack.add_argument("--" + arg, required=True, type=Path)
    options = vars(parser.parse_args())
    try:
        action = options.pop("action")
        print(json.dumps(action(**options)))
    except (KeyError, ValueError, OSError, tarfile.TarError, zipfile.BadZipFile, subprocess.CalledProcessError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
