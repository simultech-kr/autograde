"""Bind the three ARM64 npm artifacts in both editions of a pinned release to upstream evidence.

Collect is offline. The explicit acquisition command runs trusted npm Sigstore
against pinned GitHub Actions identities using a temporary TUF cache. No code
from the download, the evidence directory or the installation is executed.
"""
import argparse
import base64
from hashlib import sha512
from io import BytesIO
import json
import os
from pathlib import Path
from struct import unpack_from
import subprocess
import tarfile
from tempfile import TemporaryDirectory
from urllib.request import urlopen
from zipfile import ZipFile

from scripts import institution_node_lineage as node
from scripts.build_cohort_receiving import _read
from scripts.institution_packages import digest, require
from scripts.portal_components.evidence import original
from scripts.portal_followup.releases import for_number
from scripts.portal_intake import catalog


NPM = "https://registry.npmjs.org/"
SLSA = "https://slsa.dev/provenance/v1"
ISSUER = "https://token.actions.githubusercontent.com"
ROOT = "arm-node/"
PACKAGES = {
    "sharp": dict(
        name="@img/sharp-linux-arm64", version="0.35.5", license="Apache-2.0",
        native="lib/sharp-linux-arm64-0.35.5.node",
        sha256="2ba164e9d4d2f56bfc2a1b8badff07f49d1c98c061dde23efbf97617d23be07d",
        repo="lovell/sharp", commit="51a990faa26ade5586a4934ac9673c98d8893326",
        directory="npm/linux-arm64", workflow=".github/workflows/ci.yml",
        registry="b93cc0f73c9f629e7a7b1afd6a824cd8a3a56d6dccdbdd1733905b2324f7763e",
        bundle="ef3a8a0e0547122526a0510069615a370c0ab8ebf4a37a4cc0bdcb52bcae7ec8",
        metadata="46b7220846b8c6a552f002f62ab2c855f33a4013fb97d1e54c6a4895e4317c8b",
        notice=("LICENSE", "73ba74dfaa520b49a401b5d21459a8523a146f3b7518a833eea5efa85130bf68"),
        recipe=("src/binding.gyp", "aa0750bba07e0de556ccdf1463e148a21e373ea43ac0ee622d23ad287890e658")),
    "vips": dict(
        name="@img/sharp-libvips-linux-arm64", version="1.3.4", license="LGPL-3.0-or-later",
        native="lib/libvips-cpp.so.8.18.7",
        sha256="495e6c63c797c6b080a9dbd827a8cc0790b77f8f7d5d82f1764dadfc5068a845",
        repo="lovell/sharp-libvips", commit="ebb95f8add54eee8bed840e3fb587e4cbec857d7",
        directory="npm/linux-arm64", workflow=".github/workflows/ci.yml",
        registry="ae6886fe1b96901cbf85c41740938dfa57dc74e1435c5ed084803086a474f9c5",
        bundle="e8536a6a822999c70f0603a74fd5332ca658349e12c6b07d3844a7fc905b0763",
        metadata="07236a57c17d42f6ccb0416c2803d2e895b18ec9eb98a3d46f0a4171e5fde555",
        notice=("THIRD-PARTY-NOTICES.md", "6f0d5086e3bcbee12bcdacf5878b31d1104002aeecaeb241d3fff466108082fe"),
        recipe=("build/posix.sh", "333031b3b49bf1a16d0b9d6812d98f67c404218932ef8c0b389388524a524b36")),
    "swc": dict(
        name="@next/swc-linux-arm64-gnu", version="16.4.6", license="MIT",
        native="next-swc.linux-arm64-gnu.node",
        sha256="e253ba86f5a1242108600445612f533b94c6d6a6a31e84de2bbc05a8ad0bb85f",
        repo="vercel/next.js", commit="54b876b6b161b0ecda19562eb264bec637e60d6d",
        directory="crates/next-napi-bindings/npm/linux-arm64-gnu",
        workflow=".github/workflows/build_and_deploy.yml",
        registry="b83fb689b0895b6ef4c4690998865e185e6c7f6df47c0e38589efaef90170e0e",
        bundle="465e9177b46ea14a11620548313247cf52362674dfd895a88083ea89c2bf5333",
        metadata="58f0bad40fc234983cd80e550288487e2ca635b2a64946d3da6f41db7309cc0d",
        notice=("license.md", "ee765244e2d59f5234d474f62e0766fa0c8b99af967fdd4c0cb8dcb0c76ea224"),
        recipe=(".github/workflows/build_and_deploy.yml",
                "86dd9534446d744d935d792ed8a53754dce305aa19b088a13daf1f33f20c43de")),
}


def _json(value):
    return (json.dumps(value, indent=2, ensure_ascii=False, sort_keys=True) + "\n").encode()


def _inputs(key):
    p = PACKAGES[key]
    base = f"https://raw.githubusercontent.com/{p['repo']}/{p['commit']}/"
    spec = p["name"].replace("/", "%2f")
    notice, h = p["notice"]
    recipe, ref = p["recipe"]
    sources = {
        "registry.json": (NPM + spec + "/" + p["version"], p["registry"]),
        "attestation.json": (NPM + "-/npm/v1/attestations/" + spec + "@" + p["version"], p["bundle"]),
        "metadata.json": (base + p["directory"] + "/package.json", p["metadata"]),
        "notice.txt": (base + notice, h), "recipe.txt": (base + recipe, ref),
    }
    if key == "vips":
        sources.update({
            "versions.txt": (base + "versions.properties",
                             "c0ad634f7c2ac8994f831dd0bcb5c60043db7ba4ddd9cc2dbc3703b15f4ec7e5"),
            "platform.txt": (base + "platforms/linux-arm64v8/Dockerfile",
                             "1ba128aaa15a894fcecc2efbc801cd3eae4beaefbf9caecdb2ce35d1102a16c4"),
        })
    return sources


def _workflow(p):
    return dict(repository="https://github.com/" + p["repo"],
                path=p["workflow"], ref="refs/tags/v" + p["version"])


def _identity(p):
    w = _workflow(p)
    return w["repository"] + "/" + w["path"] + "@" + w["ref"]


def _check_input(data, pin):
    require(len(data) <= 131072 and digest(data) == pin, "고정한 ARM64 npm 출처 기록과 다릅니다.")
    return data


def _receipt():
    return {"library": "sigstore@4.1.1", "issuer": ISSUER, "ct_log_threshold": 1, "tlog_threshold": 1,
            "verified_bundles": [{"identity": _identity(p), "sha256": p["bundle"]} for p in PACKAGES.values()],
            "wrong_identity_rejected": True, "altered_signature_rejected": True}


# The npm library and Node executable are supplied only by the trusted build
# host. Ignore NODE_PATH / NODE_OPTIONS and use a clean working directory.
_VERIFY = r"""
const fs = require("node:fs"), assert = require("node:assert/strict");
const manifest = JSON.parse(fs.readFileSync(process.argv[1]+"/package.json"));
const { receipt, bundles } = JSON.parse(fs.readFileSync(0));
assert.equal(manifest.name+"@"+manifest.version, receipt.library);
const { createVerifier } = require(process.argv[1]);
(async()=>{
  const validators = [];
  for (const row of receipt.verified_bundles) {
    validators.push(await createVerifier({
      certificateIdentityURI:row.identity, certificateIssuer:receipt.issuer,
      ctLogThreshold:receipt.ct_log_threshold, tlogThreshold:receipt.tlog_threshold,
      tufCachePath:process.cwd(), retry:1, timeout:15000
    }));
  }
  for (const [index, bundle] of bundles.entries()) {
    const validator = validators[index];
    await validator.verify(bundle);
    await assert.rejects(async()=>validators[(index+1)%bundles.length].verify(bundle));
    const edited = structuredClone(bundle);
    edited.dsseEnvelope.signatures[0].sig = "ZmFrZQ==";
    await assert.rejects(async()=>validator.verify(edited));
  }
  process.stdout.write(JSON.stringify(receipt));
})().catch(()=>process.exitCode=1);
"""


def _bundle(raw):
    items = [i["bundle"] for i in json.loads(raw)["attestations"] if i["predicateType"] == SLSA]
    require(len(items) == 1, "SLSA 출처 기록 개수를 확인하세요.")
    return items[0]


def fetch(cache, executable, sigstore):
    """Only this acquisition step uses the network. Run it with a trusted Node/npm."""
    require(cache.is_absolute() and cache.resolve() == cache, "출처 자료 폴더는 실제 절대 경로여야 합니다.")
    for path in (executable, sigstore):
        require(path.is_absolute() and path.resolve(strict=True) == path and not path.is_relative_to(cache),
                "신뢰하는 빌드 컴퓨터의 별도 Node와 npm sigstore 경로가 필요합니다.")
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    bundles = []
    for key in PACKAGES:
        for filename, (url, pin) in _inputs(key).items():
            dest = cache / (key + "-" + filename)
            if not os.path.lexists(dest):
                with urlopen(url, timeout=20) as response:
                    require(response.url == url, "입력 주소가 바뀌었습니다.")
                    raw = _check_input(response.read(131073), pin)
                with dest.open("xb") as stream:
                    stream.write(raw)
            raw = _check_input(_read(dest, 131072), pin)
            if filename == "attestation.json":
                bundles.append(_bundle(raw))
    request = _json(dict(bundles=bundles, receipt=_receipt()))
    with TemporaryDirectory() as tmp:
        result = subprocess.run([executable, "-e", _VERIFY, sigstore], input=request, cwd=tmp,
                                env={"PATH": "/usr/bin:/bin", "HOME": tmp}, timeout=150,
                                capture_output=True, check=True)
    require(json.loads(result.stdout) == _receipt(), "세 서명의 신뢰 기록을 확인하세요.")
    marker = cache / "sigstore.json"
    if not os.path.lexists(marker):
        with marker.open("xb") as out:
            out.write(_json(_receipt()))
    require(_read(marker, 16384) == _json(_receipt()), "출처 확인 기록이 일치하지 않습니다.")


def _acquire():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cache", required=True, type=Path)
    parser.add_argument("--node", required=True, type=Path)
    parser.add_argument("--sigstore", required=True, type=Path)
    options = parser.parse_args()
    fetch(options.cache, options.node, options.sigstore)


def _tarball(p):
    name = p["name"]
    return f"npm/{name}/{name.split('/')[1]}-{p['version']}.tgz"


def _packages(media, release):
    """Read only the pinned outer installers, not untrusted standalone npm files."""
    pins, summaries, found = catalog.expected(release.number), {}, {}
    for edition in ("standard", "google"):
        outer_name = catalog.install(edition, "ubuntu-arm64", release=release.number)
        with original(media, outer_name, pins, release.number) as outer:
            compact = f"Autograde-Compact-{edition}-ubuntu-arm64.zip"
            with ZipFile(BytesIO(outer.read(compact))) as inner:
                meta = json.loads(inner.read("manifest.json"))
                deps = inner.read("packages.zip")
                require((meta["release"], meta["edition"], meta["target"]) ==
                        (release.version, edition, "ubuntu-arm64") and
                        meta["files"]["packages.zip"] == {"sha256": digest(deps), "size": len(deps)},
                        "ARM64 설치본과 패키지의 판, 기종, 지문을 확인하세요.")
                with ZipFile(BytesIO(deps)) as packages:
                    for key, p in PACKAGES.items():
                        raw = packages.read(_tarball(p))
                        require(digest(raw) == p["sha256"] and found.setdefault(key, raw) == raw,
                                "두 판의 ARM64 npm 원본과 공급 기록이 다릅니다.")
                del deps
        summaries[outer_name] = pins[outer_name]
    return found, summaries


def _elf(data):
    """Read AArch64 dynamic entries only. Never load the object or run ldd."""
    require(len(data) >= 64 and data[:7] == b"\x7fELF\x02\x01\x01" and data[16:20] == b"\x03\0\xb7\0",
            "Linux ARM64 공유 라이브러리를 확인하세요.")
    offset, = unpack_from("<Q", data, 40)
    width, count = unpack_from("<HH", data, 58)
    require(width == 64 and 0 < count <= 4096 and offset + width * count <= len(data),
            "ELF 섹션 목록을 확인하세요.")
    entries = [unpack_from("<IIQQQQIIQQ", data, offset + width*i) for i in range(count)]
    dynamic = [item for item in entries if item[1] == 6]
    require(len(dynamic) == 1 and dynamic[0][6] < count, "ELF 동적 섹션을 확인하세요.")
    dyn = dynamic[0]
    strings = entries[dyn[6]]
    start, size = dyn[4:6]
    base, length = strings[4:6]
    require(dyn[9] == 16 and size % 16 == 0 and start + size <= len(data)
            and strings[1] == 3 and base + length <= len(data), "ELF 동적 문자열 표를 확인하세요.")
    tags = {1: "DT_NEEDED", 14: "DT_SONAME", 15: "DT_RPATH", 29: "DT_RUNPATH"}
    output = {label: [] for label in tags.values()}
    for pos in range(start, start + size, 16):
        tag, value = unpack_from("<qQ", data, pos)
        if tag == 0:
            break
        if tag in tags:
            require(value < length, "ELF 문자열 시작점이 올바르지 않습니다.")
            end = data.find(b"\0", base + value, base + length)
            require(end > base + value, "ELF 문자열 끝을 확인하세요.")
            output[tags[tag]].append(data[base+value:end].decode("ascii"))
    else:
        raise ValueError("ELF 동적 표의 끝을 확인하세요.")
    require(output["DT_NEEDED"] and len(output["DT_SONAME"]) <= 1, "ELF 동적 라이브러리 목록이 다릅니다.")
    return output


def _provenance(key, refs, raw):
    p = PACKAGES[key]
    entry = json.loads(refs["registry.json"])
    dist = entry["dist"]
    checksum = sha512(raw)
    require(digest(raw) == p["sha256"] and entry["name"] == p["name"] and entry["version"] == p["version"]
            and entry["license"] == p["license"] and entry["repository"]["directory"] == p["directory"]
            and dist["integrity"] == "sha512-" + base64.b64encode(checksum.digest()).decode("ascii")
            and dist["attestations"]["url"] == _inputs(key)["attestation.json"][0],
            "ARM64 npm 발행 기록과 설치본이 다릅니다.")
    envelope = _bundle(refs["attestation.json"])["dsseEnvelope"]
    statement = json.loads(base64.b64decode(envelope["payload"], validate=True))
    name = "pkg:npm/" + p["name"].replace("@", "%40") + "@" + p["version"]
    require(envelope["payloadType"] == "application/vnd.in-toto+json"
            and statement["_type"] == "https://in-toto.io/Statement/v1" and statement["predicateType"] == SLSA
            and statement["subject"] == [dict(name=name, digest=dict(sha512=checksum.hexdigest()))],
            "발행 대상 또는 파일 지문이 다릅니다.")
    build = statement["predicate"]["buildDefinition"]
    workflow = _workflow(p)
    require(build["externalParameters"]["workflow"] == workflow and
            build["buildType"] == "https://slsa-framework.github.io/github-actions-buildtypes/workflow/v1" and
            build["resolvedDependencies"] == [dict(uri="git+" + workflow["repository"] + "@" + workflow["ref"],
                                                   digest=dict(gitCommit=p["commit"]))],
            "원본 저장소, 태그, 발행 작업 또는 커밋이 다릅니다.")
    return statement


def _part(key, raw, refs):
    p = PACKAGES[key]
    statement = _provenance(key, refs, raw)
    selected = {"README.md", "package.json", p["native"]}
    if key == "sharp":
        selected.add("LICENSE")
    if key == "vips":
        selected.add("versions.json")
    files = {}
    with tarfile.open(fileobj=BytesIO(raw), mode="r|gz") as tar:
        for entry in tar:
            name = entry.name.removeprefix("package/")
            if name in selected:
                require(entry.name.startswith("package/") and entry.isfile() and name not in files,
                        "ARM64 npm 내부 파일이 다릅니다.")
                files[name] = tar.extractfile(entry).read()
    require(files.keys() == selected, "ARM64 npm 내부 근거 파일이 누락되었습니다.")
    published = json.loads(files["package.json"])
    upstream = json.loads(refs["metadata.json"])
    require(published["version"] == p["version"] and published["name"] == p["name"]
            and published["license"] == p["license"] and published["os"] == ["linux"]
            and published["cpu"] == ["arm64"] and published["libc"] == ["glibc"],
            "패키지 버전 또는 기종을 확인하세요.")
    facts = dict(native=p["native"], native_sha256=digest(files[p["native"]]),
                 elf=_elf(files[p["native"]]), provenance=statement,
                 manifest_sha256=digest(files["package.json"]), source_changes=[])
    if key == "sharp":
        require(files["LICENSE"] == refs["notice.txt"] and files["package.json"] == refs["metadata.json"]
                and b"-l:libvips-cpp.so.<(vips_version)" in refs["recipe.txt"]
                and published["optionalDependencies"] == {PACKAGES["vips"]["name"]: PACKAGES["vips"]["version"]},
                "sharp의 고지, 빌드 설정과 의존성 버전을 확인하세요.")
        facts["notice_location"] = "package/LICENSE"
    if key == "swc":
        require(upstream["version"] == "0.0.0", "SWC 원본 버전을 확인하세요.")
        upstream["version"] = p["version"]
        facts["source_changes"] = ["version: 0.0.0 → 16.4.6"]
        facts["notice_location"] = "repository license.md only"
    if key == "vips":
        require("./binary" not in upstream["exports"], "libvips의 배포 전 내보내기 항목이 다릅니다.")
        upstream["exports"]["./binary"] = "./" + p["native"]
        facts["source_changes"] = ["exports ./binary → ./" + p["native"]]
        facts["libraries"] = node._vips(files, refs["versions.txt"], "ubuntu-arm64", p["sha256"])["libraries"]
        marker = b"This software contains third-party libraries"
        block = refs["notice.txt"]
        require(marker in block and files["README.md"].endswith(block[block.index(marker):])
                and b"--platform=linux/arm64/v8" in refs["platform.txt"],
                "libvips 패키지의 고지 원문 또는 기종 설정이 다릅니다.")
        facts["notice_location"] = "package/README.md"
        lines = refs["recipe.txt"].decode("utf-8").splitlines()
        patches = {str(n): line.split()[1] for n, line in enumerate(lines, 1)
                   if line.startswith("$CURL https://") and "| patch -p1" in line}
        require(len(patches) == 5 and b"/main/THIRD-PARTY-NOTICES.md" in refs["recipe.txt"],
                "libvips의 패치와 고지 원문 대조가 필요합니다.")
        facts["recipe_patch_urls_by_line"] = patches
        facts["build_inputs_reproduced"] = False
    require(published == upstream, "공급자의 Linux ARM64 package.json과 배포본의 차이를 확인하세요.")
    return facts, files["package.json"]


def _linkage(facts):
    sharp, vips = (facts[k]["elf"] for k in ("sharp", "vips"))
    name = Path(PACKAGES["vips"]["native"]).name
    require(vips["DT_SONAME"] == [name] and name in sharp["DT_NEEDED"] and
            any("$ORIGIN/../../sharp-libvips-linux-arm64/lib" in p.split(":") for p in sharp["DT_RPATH"]),
            "sharp와 libvips의 Linux ARM64 라이브러리 참조가 다릅니다.")


DESCRIPTIONS = {
    "sharp": (
        "Ubuntu ARM64용 sharp 0.35.5의 의존성·저장소 고지를 배포 파일과 대조했습니다.",
        ["공급자 커밋의 LICENSE와 package.json이 동봉된 파일과 각각 일치합니다.",
         "동적 의존 목록에 libvips-cpp.so.8.18.7이 있고 검색 경로에 ARM64용 sharp-libvips가 있습니다."],
        "기관에서 실제로 로드한 libvips 경로와 버전, 추가 의존성의 제공 조건을 확인하세요."),
    "vips": (
        "Ubuntu ARM64용 libvips 8.18.7의 라이브러리 이름, 버전 명세와 구성요소 고지를 확인했습니다.",
        ["라이브러리의 SONAME이 sharp의 동적 의존 이름과 일치합니다.",
         "버전 28개와 README의 라이브러리 고지 29개가 해당 커밋의 제작 명세 및 고지 본문과 일치합니다.",
         "빌드 스크립트에는 외부 패치 5개와 main 분기의 고지문을 읽는 단계가 있습니다."],
        "ARM64 실제 빌드의 패치 원본·적용 내역, libnsgif 버전, 정적 링크 목록과 대응 소스 제공 범위를 확인하세요."),
    "swc": (
        "Ubuntu ARM64용 SWC 16.4.6과 발행 작업의 소스 리비전을 연결했습니다.",
        ["저장소의 ARM64 package.json과 배포본의 차이는 버전 필드 한 건입니다. 0.0.0에서 16.4.6으로 바뀌었습니다.",
         "저장소 루트의 MIT 고지를 비교 자료로 첨부했습니다. npm 원본에는 별도 고지 파일이 없습니다."],
        "실제 링크한 Rust 목록과 parcel_sourcemap 2.1.1, swc_sourcemap 10.0.2 고지를 공급자에게 확인하세요."),
}


def collect(media: Path, cache: Path, *, number=53) -> tuple[list[dict], dict[str, bytes]]:
    """Check the selected release and pinned evidence offline, without refreshing TUF."""
    release = for_number(number)
    receipt = _read(cache / "sigstore.json", 16384)
    require(receipt == _json(_receipt()), "ARM64 npm 출처 확인 작업을 다시 실행하세요.")
    files = {ROOT + "sigstore.json": receipt}
    packages, media_pins = _packages(media, release)
    records, facts = [], {}
    for key, p in PACKAGES.items():
        refs, evidence = {}, {}
        for name, (url, pin) in _inputs(key).items():
            refs[name] = _check_input(_read(cache / (key + "-" + name), 131072), pin)
            evidence[name] = dict(url=url, sha256=pin)
        row, packaged = _part(key, packages[key], refs)
        facts[key] = row
        record = dict(row, id="file-" + p["sha256"], name=p["name"], version=p["version"],
                      attestation_verification="saved-acquisition-receipt", inputs=evidence,
                      release=release.version, member=_tarball(p), media=media_pins,
                      license_review_complete=False, production_approved=False, redistribution_approved=False,
                      runtime_library_resolution_tested=False)
        prefix = ROOT + key + "/"
        paths = {prefix + "comparison.json": _json(record), prefix + "notice.txt": refs["notice.txt"],
                 prefix + "source.json": refs["metadata.json"], prefix + "package.json": packaged,
                 prefix + "attestation.json": refs["attestation.json"]}
        if key == "vips":
            paths[prefix + "versions.txt"] = refs["versions.txt"]
        files.update(paths)
        summary, checks, remaining = DESCRIPTIONS[key]
        records.append(dict(id=record["id"], title=p["name"], summary=summary, remaining=remaining,
                            proof=[*paths, ROOT + "sigstore.json"],
                            checks=["두 설치본의 npm 파일이 같고 발행 기록의 SHA-512와 일치합니다.",
                                    "수집 시 Sigstore로 GitHub Actions 서명을 확인했습니다. 원본 커밋은 "
                                    + p["commit"][:12] + "입니다.", *checks]))
    _linkage(facts)
    return records, files


if __name__ == "__main__":
    _acquire()
