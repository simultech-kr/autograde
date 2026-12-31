"""Bind the portal's missing npm notices to independently pinned, offline upstream evidence.

The original tarballs remain the source of direct notices. Repository evidence is
kept separate and cannot change package declarations or clear any approval flag.
"""
from base64 import b64decode, b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from scripts import institution_npm_origins as npm
from scripts.portal_followup import arm_node
from scripts.qa_files import _read, _require

ORIGINS = Path("Autograde-Python-R10.49.17-review-v2/sources") / npm.NAME
ARM = Path("Autograde-Sources-R10.49.61/arm-node")
ERROR = "설치 패키지와 고지 근거의 버전·기종·출처 및 파일 지문을 확인하세요."
_TARGETS = {"macos-arm64": "darwin-arm64", "ubuntu-amd64": "linux-x64", "ubuntu-arm64": "linux-arm64"}
_DECLARED = {"sx": "ISC", "client": "MIT", "env": "MIT", "swc": "MIT", "vips": "LGPL-3.0-or-later"}
_NOTES = {
    "env": ("repository", "Next.js 발행 커밋의 저장소 고지입니다. 환경 설정 도구에 포함된 코드의 고지 범위를 확인하세요."),
    "swc": ("repository", "해당 기종의 발행 커밋에 있는 Next.js 저장소 고지입니다. 바이너리에 포함된 Rust 구성품은 별도로 확인하세요."),
    "vips": ("repository", "sharp-libvips 발행 커밋의 구성 요소 고지입니다. 각 라이브러리의 원문과 소스 제공 범위를 확인하세요."),
    "sx": ("source", "npm 발행 커밋의 LICENSE와 AUTHORS를 연결했습니다. 설치용 개발 의존성의 제공 범위를 확인하세요."),
    "client": ("unconfirmed", "보관한 0.0.1 배포 기록과 패키지 지문이 일치합니다. 원 배포자에게 개별 패키지와 Next.js 내장 사본에 적용할 고지 원문을 요청하세요."),
}


def _pinned(path, pin):
    body = _read(path, 256 << 10)
    _require(sha256(body).hexdigest() == pin, ERROR)
    return body


def _text(texts, title, body, url, pin):
    _require(sha256(body).hexdigest() == pin and url.startswith("https://") and body.decode().strip(), ERROR)
    _require(texts.setdefault(pin, body) == body, ERROR)
    return dict(title=title, url=url, sha256=pin)


def _archived(media, texts):
    # This historical lock differs from the current lock. Join individual
    # tarballs on both digests and the full package identity, never by version alone.
    with ZipFile(BytesIO(_pinned(media / ORIGINS, npm.PIN))) as archive:
        meta = json.loads(archive.read("origins.json"))
        _require(meta["schema"] == "autograde.npm-origins.v1" and meta["production_approved"] is False
                 and meta["license_review_complete"] is False, ERROR)
        for host in ("mac", "linux-x64"):
            catalog = npm.portal._catalog(host)
            _require(meta["catalog"][host] == catalog, ERROR)
            for key, name in npm.portal._names(host).items():
                if key == "next" or (host != "mac" and key not in ("swc", "vips")):
                    continue  # Platform-independent tarballs occur in both catalogs.
                item = meta["packages"][name]
                version = catalog[key + ".json"]["url"].rsplit("/", 1)[-1]
                identity = npm._reference(item, name, version, key)
                refs = [_text(texts, title, archive.read(file + ".txt"), catalog[file]["url"], catalog[file]["sha256"])
                        for file, title in npm._TEXTS[key].items()]
                yield key, item["sha256"], identity, refs


def _arm64(media, texts):
    # Use the ARM64 publication's own package pins, statement and notice.
    # This compares a saved statement and does not re-verify the signature.
    for key in ("swc", "vips"):
        spec = arm_node.PACKAGES[key]
        inputs = arm_node._inputs(key)
        folder = media / ARM / key
        raw = _pinned(folder / "attestation.json", inputs["attestation.json"][1])
        envelope = arm_node._bundle(raw)["dsseEnvelope"]
        statement = json.loads(b64decode(envelope["payload"], validate=True))
        workflow = arm_node._workflow(spec)
        build = statement["predicate"]["buildDefinition"]
        name, version = spec["name"], spec["version"]
        subject, = statement["subject"]
        digest = bytes.fromhex(subject["digest"]["sha512"])
        _require(len(digest) == 64 and statement["predicateType"] == arm_node.SLSA
                 and subject["name"] == "pkg:npm/" + name.replace("@", "%40") + "@" + version
                 and build["externalParameters"]["workflow"] == workflow
                 and build["resolvedDependencies"] == [
                     dict(uri="git+" + workflow["repository"] + "@" + workflow["ref"],
                          digest=dict(gitCommit=spec["commit"]))], ERROR)
        url, pin = inputs["notice.txt"]
        title = "Next.js 저장소 고지" if key == "swc" else "sharp-libvips 구성 요소 고지"
        reference = _text(texts, title, _pinned(folder / "notice.txt", pin), url, pin)
        yield key, spec["sha256"], (name, version, "sha512-" + b64encode(digest).decode()), [reference]


def _profiles(profiles, packages, gaps):
    _require(set(profiles) == {f"{ed}-{target}" for ed in ("google", "standard") for target in _TARGETS}, ERROR)
    for key, profile in profiles.items():
        edition, target = key.split("-", 1)
        cpu = _TARGETS[target]
        swc = cpu + ("-gnu" if target.startswith("ubuntu") else "")
        names = {"@next/env", "saxes", "client-only", "@next/swc-" + swc, "@img/sharp-libvips-" + cpu}
        missing = profile["missing_direct_notice"]
        pins = profile["dependencies"]
        _require((profile["edition"], profile["target"]) == (edition, target)
                 and len(pins) == len(set(pins)) and set(pins) <= packages.keys()
                 and len(missing) == len(names) and set(missing) == gaps.intersection(pins)
                 and {packages[p]["name"] for p in missing} == names, ERROR)


def collect(media: Path, inventory: dict) -> tuple[dict[str, dict], dict[str, bytes]]:
    """Read ORIGINS and ARM under the absolute media root alongside the six reviewed profiles.

    Return tarball SHA-256 to review details and text SHA-256 to original bytes.
    The caller verifies the actual installer and dependency bytes before collecting.
    """
    _require(media.is_absolute() and media.resolve(strict=True) == media, ERROR)
    packages = inventory["packages"]
    gaps = {p for p, row in packages.items() if not any(n["kind"] == "direct" for n in row["notices"])}
    _profiles(inventory["profiles"], packages, gaps)
    result, texts = {}, {}
    for load in (_archived, _arm64):
        for key, pin, identity, sources in load(media, texts):
            _require(pin in gaps and pin not in result, ERROR)
            row = packages[pin]
            name, version, _ = identity
            member = f"npm/{name}/{name.rsplit('/', 1)[-1]}-{version}.tgz"
            _require(row["sha256"] == pin and row["ecosystem"] == "npm" and row["member"] == member
                     and row["declared"] == _DECLARED[key]
                     and row["path"] == "node_modules/" + name
                     and (row["name"], row["version"], row["integrity"]) == identity, ERROR)
            kind, explanation = _NOTES[key]
            _require(bool(sources) == (kind != "unconfirmed"), ERROR)
            result[pin] = dict(kind=kind, explanation=explanation, sources=sources)
    _require(result.keys() == gaps and len(gaps) == 9, ERROR)
    return result, texts
