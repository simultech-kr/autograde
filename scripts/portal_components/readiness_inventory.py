"""Read the two pinned Python portal installers as data. No external package tools."""
from email.parser import BytesHeaderParser
from hashlib import sha256
from io import BytesIO
import json
import re
from zipfile import ZipFile

from scripts.portal_installer.prepare import verified_server
from scripts.portal_update import readiness_release as release


WHEEL = "source/release/school_autograde-0.1.0-py3-none-any.whl"
LAB = "source/release/Autograde-Python-Lab.zip"
PAGE = "Autograde-Python-Lab.html"
SUPPLEMENT = "autograde/workshops/faculty/studio_notices.json"
REQUIREMENTS = "source/release/server-requirements.txt"
LOCK = "source/web/package-lock.json"
VENDOR = "source/scripts/deploy/web_vendor/"
# Exhaustive for these two exports only. Never evaluate expressions from a package.
_NOT_PYPY = "platform_python_implementation != 'PyPy'"
_CPYTHON_312 = {
    "": True,
    _NOT_PYPY: True,
    "python_full_version < '3.11'": False,
    "python_full_version < '3.11' and implementation_name != 'PyPy' and " + _NOT_PYPY: False,
    "python_full_version >= '3.11' and implementation_name != 'PyPy' and " + _NOT_PYPY: True,
}


def _check(condition):
    if not condition:
        raise ValueError("기관 포털 설치판과 구성 자료의 지문·목록을 확인하세요.")


def _sha(data):
    return sha256(data).hexdigest()


def _python(raw):
    rows = []
    for block in re.split(r"(?m)^(?=[a-z])", raw.decode().strip()):
        if not block:
            continue
        header = block.partition("\n")[0].removesuffix(" \\")
        package, _, marker = header.partition(" ; ")
        name, sep, version = package.partition("==")
        hashes = re.findall(r"(?m)^    --hash=sha256:([0-9a-f]{64})\b", block)
        _check(name and sep and version and marker in _CPYTHON_312
               and hashes and len(hashes) == block.count("--hash="))
        rows.append(dict(name=name, version=version, marker=marker or None, hash_count=len(hashes),
                         applicable=_CPYTHON_312[marker]))
    return dict(path=REQUIREMENTS, sha256=_sha(raw), target="CPython 3.12", requirements=rows,
                applicable_count=sum(r["applicable"] for r in rows))


def _web(files):
    manifest = files["source/web/package.json"]
    package = json.loads(manifest)
    lock = json.loads(files[LOCK])
    entries = lock["packages"]
    _check(lock["lockfileVersion"] == 3 and all(package[k] == v for k, v in entries[""].items()))
    rows = []
    for path, entry in sorted(entries.items()):
        if not path:
            continue
        name = path.rsplit("node_modules/", 1)[-1]
        _check(path.startswith("node_modules/") and entry["integrity"].startswith("sha512-"))
        direct = path == "node_modules/" + name and name in (package["dependencies"] | package["devDependencies"])
        rows.append(dict(path=path, name=name, version=entry["version"], integrity=entry["integrity"],
                         license_declaration=entry.get("license"), direct=direct, dev=entry.get("dev", False),
                         optional=entry.get("optional", False),
                         **{k: entry[k] for k in ("os", "cpu", "libc") if k in entry}))
    return dict(path=LOCK, sha256=_sha(files[LOCK]), package_sha256=_sha(manifest),
                name=package["name"], version=package["version"], node=package["engines"]["node"],
                packages=rows)


def _vendor(files, packages):
    path = VENDOR + "provenance.json"
    info = json.loads(files[path])
    nextjs = next(p for p in packages if p["path"] == "node_modules/next")
    _check(info["upstream"] == "next@" + nextjs["version"] and info["upstream_integrity"] == nextjs["integrity"])
    replacement = info["replacement"]
    hashes = {p.removeprefix(VENDOR + "semver/"): _sha(raw)
              for p, raw in files.items() if p.startswith(VENDOR + "semver/")}
    _check(hashes == replacement["files_sha256"])
    return dict(path=path, sha256=_sha(files[path]), upstream=info["upstream"], scope=info["scope"],
                original=info["original"]["component"], replacement=replacement["component"],
                license_declaration=info["license"], notice_path=VENDOR + "semver/LICENSE",
                files_sha256=hashes, compiler=info["compiler"])


def _wheel_and_lab(files):
    supplement = files["source/src/" + SUPPLEMENT]
    with ZipFile(BytesIO(files[WHEEL])) as wheel:
        meta, = [name for name in wheel.namelist() if name.endswith(".dist-info/METADATA")]
        raw = wheel.read(meta)
        _check(wheel.read(SUPPLEMENT) == supplement)
    headers = BytesHeaderParser().parsebytes(raw)
    own = dict(path=WHEEL, sha256=_sha(files[WHEEL]), name=headers["Name"], version=headers["Version"],
               metadata_sha256=_sha(raw), requires_python=headers["Requires-Python"])
    # The pinned page ends its data block with notices and versions. Keep only
    # the tail in memory, skipping the 18 MB of base64 runtime data before it.
    digest, tail = sha256(), b""
    with ZipFile(BytesIO(files[LAB])) as bundle, bundle.open(PAGE) as page:
        _check(bundle.namelist() == [PAGE])
        while chunk := page.read(256 << 10):
            digest.update(chunk)
            tail = tail[-(256 << 10):] + chunk
    _, start, rest = tail.rpartition(b',"notices":')
    data, end, _ = rest.partition(b"</script>")
    _check(start and end)
    runtime = json.loads(b'{"notices":' + data)
    notices = []
    for origin, entries in ((LAB + "!/" + PAGE + "#data", runtime["notices"]),
                            (WHEEL + "!/" + SUPPLEMENT, json.loads(supplement))):
        for index, item in enumerate(entries):
            notices.append(dict(source=origin, index=index, title=item["title"], url=item["url"],
                                text_sha256=_sha(item["text"].encode())))
    return own, dict(path=LAB, sha256=_sha(files[LAB]), page_sha256=digest.hexdigest(),
                     python=runtime["version"], pyodide=runtime["pyodide"], notices=notices)


def inventory(archive: bytes, edition: str) -> dict:
    """Return a JSON-ready inventory of the selected ZIP, not a host scan or an approval."""
    _check(isinstance(archive, bytes) and edition in ("standard", "google"))
    pin = _sha(archive)
    _check(pin == release.INSTALLERS[edition, 2])
    server = release.ARCHIVES[edition]
    files = verified_server(BytesIO(archive), edition, server)
    info = json.loads(files["RELEASE.json"])
    commit = release.COMMITS[2]
    manifest = files["source/.autograde-source-manifest.json"]
    _check(info["source_commit"] == commit and info["modified"] is False
           and info["manifest_sha256"] == _sha(manifest) and info["wheel_sha256"] == _sha(files[WHEEL])
           and info["requirements_sha256"] == _sha(files[REQUIREMENTS]))
    wheel, lab = _wheel_and_lab(files)
    web = _web(files)
    return dict(schema="autograde.portal-review.inventory.v1", release=commit[:12], source_commit=commit,
                edition=edition, zip_sha256=pin, server_sha256=server, manifest_sha256=_sha(manifest),
                wheel=wheel, python=_python(files[REQUIREMENTS]), web=web, vendor=_vendor(files, web["packages"]),
                lab=lab, scope={
                    "bundled": "설치 ZIP에 포함된 서버 wheel, 브라우저 실습 파일과 고지, Next.js 교체 파일",
                    "locked": "Python과 npm은 설치 입력 목록입니다. 개발용 및 플랫폼별 선택 항목을 포함합니다.",
                    "unknown": "실제 설치 환경, 외부 패키지 원문과 내장 종속성, 채점 컨테이너 및 OS는 확인하지 않았습니다.",
                }, production_approved=False, redistribution_approved=False, license_review_complete=False,
                full_sbom=False)
