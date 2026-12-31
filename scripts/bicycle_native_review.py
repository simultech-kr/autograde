"""Offline evidence for the native parts of Bicycle Mac 1.5. Never run the app.

The pinned 10.49.2 installer is a source of bytes and notices, not a release
approval. Recreate only the files selected for this app and reject any drift
before copying its applicable notices. The Web tree has its own review.
"""
from __future__ import annotations

from base64 import urlsafe_b64encode
import csv
from hashlib import sha256
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
from zipfile import ZipFile

if __package__:
    from . import build_mac_professor_demo as demo, mac_trial_inventory as inventory
    from .delivery_signature.verify import _regular
else:
    import build_mac_professor_demo as demo
    import mac_trial_inventory as inventory
    from delivery_signature.verify import _regular


SETUP = Path(__file__).resolve().parents[2] / "output/python-classroom-mac-1049-2" / demo.SETUP
TRIAL = "Autograde Python Setup.app/Contents/Resources/Trial.pyz"
TRIAL_SHA256 = "367a807937955a43fbd6edf621b4e65c104a7e238ae64a7ada17a6dfafb0fc53"
GRADER = ".local/Autograde-Python-Grader-linux-arm64.pyz"
PACKAGES = "Engine/Python/packages/"
# First-party wrapper and build metadata do not exist in this form in Trial.
LOCAL = {
    "Engine/Proxy/bin/nginx": "aa60f8917c73b0c93a62a1bef07c981de64c24bf82de10a39edc05cf1654f81d",
    "Engine/Python/notices/private-python/runtime.json":
        "0b5f599afbfd053e3d956d1fc3010314abe84c395590b74e9db49445837bccec",
}
MOVED = {
    ".local/python/bin/python3.12": "Engine/Python/bin/python3",
    ".local/nginx/bin/nginx": "Engine/Proxy/libexec/nginx",
    ".runtime/Autograde-Institution-Python/source/release/server-requirements.txt":
        "Engine/Python/notices/private-python/server-requirements.txt",
    GRADER: "Grader.pyz",
}


def _check(condition, subject):
    if not condition:
        raise ValueError(f"Mac 실행 환경의 검토 원본과 일치하지 않습니다. {subject}")


def _hash(stream):
    digest = sha256()
    while data := stream.read(1 << 20):
        digest.update(data)
    return digest.hexdigest()


def _trial():
    with _regular(SETUP) as (stream, size):
        _check(0 < size <= 192 << 20 and _hash(stream) == demo.PINS[demo.SETUP], demo.SETUP)
        with ZipFile(stream) as setup:
            data = setup.read(TRIAL)
            _check(sha256(data).hexdigest() == TRIAL_SHA256, TRIAL)
    return ZipFile(BytesIO(data))


def _selected(name, info, package):
    # Match mac_rehearsal_runtime._records / _wheel, without using a local venv.
    if name == info + "/RECORD" or ".data/scripts/" in name:
        return False
    if package not in {"greenlet", "playwright"}:
        return True
    root, _, tail = name.partition("/")
    if root == info:
        return tail in {"METADATA", "WHEEL", "top_level.txt"} or tail.startswith("licenses/")
    if root != package:
        return False
    if package == "greenlet":
        return tail in {"__init__.py", "_greenlet.cpython-312-darwin.so"}
    return tail != "__main__.py" and not tail.startswith(("driver/package/bin/", "driver/package/types/"))


def _wheel(archive, expected):
    """Rebuild the reduced, sorted RECORD using the bytes of each selected member."""
    record, = [n for n in archive.namelist() if n.endswith(".dist-info/RECORD")]
    info = record.partition("/")[0]
    entries = []
    for member in archive.infolist():
        name = member.filename
        if member.is_dir() or not _selected(name, info, info.partition("-")[0]):
            continue
        _check(PACKAGES + name not in expected, name)
        with archive.open(member) as src:
            digest = _hash(src)
        expected[PACKAGES + name] = digest
        token = urlsafe_b64encode(bytes.fromhex(digest)).rstrip(b"=").decode("ascii")
        entries.append((name, "sha256=" + token, member.file_size))
    output = StringIO(newline="")
    csv.writer(output, lineterminator="\n").writerows([*sorted(entries), (record, "", "")])
    expected[PACKAGES + record] = sha256(output.getvalue().encode()).hexdigest()
    return PACKAGES + record


def _sources(trial):
    paths = dict(MOVED)
    expected = dict(LOCAL)
    for name in trial.namelist():
        if name.startswith("wheels/"):
            with ZipFile(BytesIO(trial.read(name))) as wheel:
                paths[name] = _wheel(wheel, expected)
            continue
        if name.startswith(".local/python/lib/"):
            paths[name] = "Engine/Python/" + name.removeprefix(".local/python/")
        elif name.startswith(".local/nginx/lib/"):
            paths[name] = "Engine/Proxy/" + name.removeprefix(".local/nginx/")
        elif name.startswith("notices/private-python/"):
            paths[name] = "Engine/Python/" + name
        elif name.startswith("notices/private-nginx/"):
            paths[name] = "Engine/Proxy/" + name
        if name in paths:
            with trial.open(name) as src:
                expected[paths[name]] = _hash(src)
    _check(len(expected) == 1512, "Python · Proxy · Grader.pyz")
    return paths, expected


def _verify(resources, expected):
    actual = {"Grader.pyz"}
    for directory in ("Engine/Python", "Engine/Proxy"):
        root = resources / directory
        _check(root.resolve(strict=True) == root.absolute(), directory)
        for path in root.rglob("*"):
            _check(not path.is_symlink(), path.name)
            if not path.is_dir():
                actual.add(path.relative_to(resources).as_posix())
    _check(actual == expected.keys(), "실행 파일 및 고지 목록")
    for name, digest in expected.items():
        with _regular(resources / name) as (stream, size):
            _check(size <= 192 << 20 and _hash(stream) == digest, name)


def _grader(path, notices):
    with _regular(path) as (stream, _), ZipFile(stream) as archive:
        inv = json.loads(archive.read("inventory.json"))
        _check(inv["arch"] == "arm64" and inv["os"] == "linux" and not inv["missing_notices"]
               and len(inv["notices"]) == inv["notice_count"] == 124, "Grader.pyz inventory")
        with archive.open("python.tar") as payload:
            _check(_hash(payload) == inv["archive_sha256"], "Grader.pyz python.tar")
        for name, digest in inv["notices"].items():
            _check(sha256(archive.read(name)).hexdigest() == digest == notices["graders/arm64/" + name], name)


def _notices(trial, pins, names, output):
    keys = []
    for name in names:
        key = "notices/" + pins[name] + ".txt"
        if key not in output:
            data = trial.read("notices/" + name)
            _check(data and sha256(data).hexdigest() == pins[name], name)
            output[key] = data
        if key not in keys:
            keys.append(key)
    return keys


def _component(item, paths, expected, common):
    group, name, source = item["group"], item["name"], item["source"]
    package, _, member = source.partition("!")
    origin = paths[package]
    kind = "mac-python"
    declaration = item["license"]
    names = list(item["notices"])
    issues = []
    if group == "runtime":
        kind = "mac-native"
        note = "실행기와 동봉 라이브러리를 Mac Trial 10.49.2 원본과 대조했습니다."
        if name == "CPython":
            issues.append("CPython 정적 연결 구성의 개별 버전 및 고지 범위 확인")
    elif group == "native":
        evidence = item["evidence"]
        if evidence["supplier_scope"] == "excluded":
            return None  # Supplier SBOM explicitly excludes these build inputs.
        kind = "mac-native"
        origin = PACKAGES + "cryptography/hazmat/bindings/_rust.abi3.so"
        declaration = evidence["declared"]
        note = "cryptography 50.0.2 wheel과 공급자 SBOM 기준입니다. 지문은 상위 네이티브 모듈입니다."
        if evidence["scope"] == "bundle":
            issues.append("상위 cryptography 고지의 하위 구성 적용 범위 확인")
        if evidence["supplier_scope"] != "required":
            issues.append("공급자 SBOM에서 포함 범위를 지정하지 않음")
    elif group in {"grader", "grader-pip"}:
        if declaration == "Debian 공통 원문":
            return None  # Shared notices are documents, not extra packages.
        kind = "mac-grader"
        note = "Linux arm64 채점기 전체 지문과 내부 python.tar 및 고지 124개를 대조했습니다."
        if declaration == "Debian 패키지":
            names.extend(common)
            note += " Debian 공통 원문은 참조용이며 개별 패키지의 적용 범위는 별도 확인이 필요합니다."
        elif group == "grader-pip":
            note += " pip 25.0.1 내장 목록과 기존 소스 고지를 연결했습니다."
            issues.append("pip 내장 모듈과 소스 고지의 대응 범위 확인")
    elif group == "pip":
        note = "CPython ensurepip의 pip wheel 지문입니다."
        if member:
            note += " 내장 구성 경로 " + member
    elif member:
        origin = PACKAGES + member
        note = "Playwright 원본 wheel과 앱에 포함된 파일의 지문을 대조했습니다."
        if group == "node":
            kind = "mac-native"
    else:
        note = "원본 wheel에서 설치 대상 파일과 RECORD를 재구성했습니다. 지문은 설치된 RECORD입니다."
    if declaration not in inventory._DECLARED:
        if declaration in ("PSFL", "Python-2.0 · CNRI-Python"):
            note += " 원본 표기 " + declaration
        declaration = ""
        issues.append("고지 원문에서 적용 라이선스 및 배포 조건 확인")
    if not names:
        issues.append("고지 원문 미확인")
    if not item["version"]:
        issues.append("구성 버전 미확인")
    return dict(group=kind, name=name, version=item["version"], origin=origin, evidence=expected[origin],
                note=note, declared=declaration, notices=names, issues=issues, targets=["mac-app"])


def collect(resources: Path, files: dict[str, bytes]) -> list[dict]:
    """Link notices to the checked Mac build, publishing no partial results on failure."""
    _check(resources.resolve(strict=True) == Path(os.path.abspath(resources)), "Resources")
    resources = resources.resolve(strict=True)
    copies = {}
    rows = []
    with _trial() as trial:
        paths, expected = _sources(trial)
        _verify(resources, expected)
        catalog = json.loads(trial.read("notices/components.json"))
        _grader(resources / "Grader.pyz", catalog["notices"])
        common = [n for r in catalog["components"] if r["group"] == "grader"
                  and r["license"] == "Debian 공통 원문" for n in r["notices"]]
        for item in catalog["components"]:
            if item["group"] in {"lab", "npm", "next"}:
                continue
            row = _component(item, paths, expected, common)
            if row:
                row["notices"] = _notices(trial, catalog["notices"], row["notices"], copies)
                rows.append(row)
    _check(all(key not in files or files[key] == data for key, data in copies.items()), "고지 파일 중복")
    files.update(copies)
    return rows
