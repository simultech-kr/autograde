"""Transfer reviewed Python 3.12 and Next dependencies to a teaching host.

Run with python3.12 -ISB. Both computers need matching release originals.
R10.49.18 starts a new dependency baseline for both editions. Older kits
retain their R10.47 standard or R10.49.3 Google ZIP. The Google edition
adds eight Python wheels. Neither ZIP includes a server, runner, npm
indexes, registry settings or credentials.
Only prepare may download files, unless --local-only is used.
"""
from __future__ import annotations

import argparse
import base64
from contextlib import contextmanager
from dataclasses import dataclass
import hashlib
import io
import json
import os
from pathlib import Path
import platform
import shlex
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import tomllib
import urllib.parse
import urllib.request
import zipfile


KIT = "Autograde-Institution-Python.tar.gz"
RUNNER = "check-python-institution.pyz"
WEB = "Web-Class.pyz"
PINS = {
    KIT: "40173da9e1d9fa5b4f6327c9431aeb7dff69e3a7f1911bb1321bad63f4b44b9d",
    RUNNER: "8e1eab205075eefe8cea8ab7f3e54f979a6476b45a46c10b69eb0f82e59b8af6",
}
BASELINE = "R10.47"
RELEASE_PAIRS = {
    BASELINE: PINS,
    "R10.48": {
        KIT: "2aaa94aa7a026416c1c536a8cfa6365533830664dbe52ed04eb11571ec7ee895",
        RUNNER: "873a91fec746a917a341ae9ac9f67b8a8057fd9a834ab79dc3182be10a8e6875",
    },
    "R10.48.1": {
        KIT: "e7b921160a03e1a2ced11b39f750ae249bb72a4edf711aed16cf850988775d30",
        RUNNER: "873a91fec746a917a341ae9ac9f67b8a8057fd9a834ab79dc3182be10a8e6875",
    },
}


@dataclass(frozen=True)
class WebRelease:
    kit: str
    wrapper: str
    checker: str
    google: bool
    previous: str | None = None
    restore: bool = False
    guidance: bool = False
    package_lock: str | None = None


# The new delivery ships the checker *inside* the web exercise. Bind both
# layers, each edition and (for the upgrade rehearsal) its exact previous kit.
WEB_493 = "c30d14899e7cd51907a725992c772cca83175f28d79948b490edbf0c2c4675aa"
QA_493 = "4f0d2ffcfcf2e61726b9da04406ab2234552527c5234f1f646b18c9e3933e92c"
WEB_U1 = "62c0c11c69866f380f0df076a817926a69ac2183cdcced7015e1addb31d584a7"
WEB_495 = "0ca5dd08a1f8ab61683b02863b3f7284de50ef59c6f06857b8ea6cec00a9281c"
WEB_496 = "199e78db3ad854b63adb57e3d7b640f873960466042fdbbcebe1130a690a2d16"
WEB_497 = "ef0b25499be46712d4a5c9872f27d2706da6eb67eaef32b281c4d6c44ed826c9"
WEB_499 = "9fe7fdef30e13930b073c98240c4cced99175e914f3bffa1ceafb9a2c64b253d"
WEB_4911 = "b7affea78c53e3c69a9bb105fdebd3c9e927f9bbd85c2e5375eacd6e28f5a222"
WEB_4913 = "e0ae9dd54084e07885b72f14ecd5c81048ca1d49463f97e26923885ca39bccbc"
QA_4913 = "c97066f81ae0094448a50e3f83422975672d6b8bd0222d0af0de73f52e5e8ed2"
WEB_4914 = "4e71cea8b3bbe666a2ba4578fe8c8b48055a3381ae06efd14fdb5ecc3531d9a9"
QA_4914 = QA_4913
WEB_4915 = "70df58cd73cf180875be0f1497e0fd8f19ab25e3fcfb5022e8d75cf6f32fb759"
QA_4915 = QA_4914
WEB_4916 = "2e922ca1484b18f9a2fbcf17dcc7765638e33343d529965ddde1f9f423c9c091"
QA_4916 = QA_4915
WEB_4917 = "c085738337c567e24ae089c9977c2482dfb5de9935cf1b5b56c9ab25807adfdc"
QA_4917 = QA_4916
WEB_4918 = "24ae86d0d17f0ce7052402fa064ae1cd55b775ab008df920de06978d741aa839"
QA_4918 = QA_4917
WEB_4910 = "0da32bc30d52871d4367e2a1411fc46248a7b0eb8dcd7888b59af654fe29e952"
QA_499 = "6ef85ac1ccbafc61e4ce50f48a73b86157f6c1982a486edb929809f5dcc35094"
QA_U1 = "8b5c8abf76bace0ad50bd50e5794982f8140f63603010be85fd73aa148dd47ec"
GOOGLE_BASELINE = "R10.49.3-google"
LOCK_4918 = "599c40078d5f7640daece09de146cc47852475b19b74f1cf66a7d0adead85bf6"
WEB_4919 = "d2d6b9310e310789876cdef3d56e57a2766275b9bb5ecdb5aa611d2acd1e55ac"
WEB_4920 = "829504ad962cd64acb64fa23ce77a667990816d3521c180251cc2860684d4076"
QA_4920 = "e09d49a1be340be882b8d545511508dbb435dbd553bbbb0d3f275713c90e3ca2"
WEB_RELEASES = {
    "R10.49.20-standard": WebRelease(
        "3bbe50ae66729bd025235a2f9073c281d0eae70861f7d52910ea478791abc385", WEB_4920, QA_4920, False,
        restore=True, guidance=True, package_lock=LOCK_4918),
    "R10.49.20-google": WebRelease(
        "c4dcbc561603d9fa6890c8f7b58ed9bb6cca4db5d77631e82376e79c6663b4e0", WEB_4920, QA_4920, True,
        restore=True, guidance=True, package_lock=LOCK_4918),
    "R10.49.19-standard": WebRelease(
        "ee152384e5e2b183fc8b087f69747bb5e8e72e06fc6d4192e4490dcdfd82ff68", WEB_4919, QA_4918, False,
        restore=True, guidance=True, package_lock=LOCK_4918),
    "R10.49.19-google": WebRelease(
        "c70d0b9279c31147cf19e6e0a4d8a5e1641020decc04fe0575d14e9bddc0cbf8", WEB_4919, QA_4918, True,
        restore=True, guidance=True, package_lock=LOCK_4918),
    "R10.49.18-standard": WebRelease(
        "eb4e277ab5f62c638b567f3b1253256f4bdcb1794978b0d2832adfc24a836989", WEB_4918, QA_4918, False,
        restore=True, guidance=True, package_lock=LOCK_4918),
    "R10.49.18-google": WebRelease(
        "6eaa4f595bcff55bbcf72919f9046c63f69848a5a051b59c944c003532e460b8", WEB_4918, QA_4918, True,
        restore=True, guidance=True, package_lock=LOCK_4918),
    "R10.49.17-standard": WebRelease(
        "5ab47ad97311481b63d1d8ddb729fd86d3e7ad047e19618eca0e67d9a8b8afb1", WEB_4917, QA_4917, False,
        restore=True, guidance=True),
    "R10.49.17-google": WebRelease(
        "f4b56028ae38476850e87cf7e298b48d74c90e2e592a775d6dc2070106377242", WEB_4917, QA_4917, True,
        restore=True, guidance=True),
    "R10.49.16-standard": WebRelease(
        "f9ea99e0c05196ef20712e3ec11fe33ec92b117ccc7664a3201219bec9d427a7", WEB_4916, QA_4916, False,
        restore=True, guidance=True),
    "R10.49.16-google": WebRelease(
        "aa4d064aeb2f9f4bd04c2a90452419df35bc58cf890e17fa7f1dad9fb3f2f5bf", WEB_4916, QA_4916, True,
        restore=True, guidance=True),
    "R10.49.15-standard": WebRelease(
        "e9a9a98827f3eb742d572d1be1c267adf7fa22bab1379e150815d1574168769c", WEB_4915, QA_4915, False,
        restore=True, guidance=True),
    "R10.49.15-google": WebRelease(
        "e09818681e1d64297a0cf7885c8045e6c8f26f7169e4a88e66f4fc69d74f1bab", WEB_4915, QA_4915, True,
        restore=True, guidance=True),
    "R10.49.14-standard": WebRelease(
        "d12e895dd5a5875cc495b1e6774b18d2ab31505ca9cd56522949599f24bf72cf", WEB_4914, QA_4914, False,
        restore=True, guidance=True),
    "R10.49.14-google": WebRelease(
        "b3d7a856844543ebc5006077a13c23ef82c6ae7797e317642ab9c03ff9c16443", WEB_4914, QA_4914, True,
        restore=True, guidance=True),
    "R10.49.13-standard": WebRelease(
        "dd2b90b541db4109d109ae5c5583e24610185d895b6947a58d304b748c50dec5", WEB_4913, QA_4913, False,
        restore=True, guidance=True),
    "R10.49.13-google": WebRelease(
        "e9fd367c242c59aacb8e49973420ad56c0d4b244f2a702079d6f3bfe701031fd", WEB_4913, QA_4913, True,
        restore=True, guidance=True),
    "R10.49.11-standard": WebRelease(
        "0b97891097c0d9faca1dcb2f63305095daa847337b0eb9f6dfff1e944e9631f9", WEB_4911, QA_499, False, restore=True),
    "R10.49.11-google": WebRelease(
        "ff7baa49ca869ba2ab455df2ec612ab01f02e970857d9d6e149b8dfba9df8bbe", WEB_4911, QA_499, True, restore=True),
    "R10.49.10-standard": WebRelease(
        "3f32fb0f5fac1c6e0023773b0865591732403471be19d2d9735b464dbf4ee242", WEB_4910, QA_499, False, restore=True),
    "R10.49.10-google": WebRelease(
        "b5d5d4ff5e17298911aa0282d5bb80938eb6f7c321cd3dd14d88a9074f748d72", WEB_4910, QA_499, True, restore=True),
    "R10.49.9-standard": WebRelease(
        "b62b75c505bc175d980b4c1b250509a3c4961d5783de27715375234590f2a324", WEB_499, QA_499, False, restore=True),
    "R10.49.9-google": WebRelease(
        "1136520f97df06bc7a4fb74220ab295e7fcb0af87407872c11ef8fda6f7cb0a7", WEB_499, QA_499, True, restore=True),
    "R10.49.7-standard": WebRelease(
        "4f80330480e14568c632050441ebae36ef069cfb6f53728d9bafa2a5c56469aa", WEB_497, QA_U1, False),
    "R10.49.7-google": WebRelease(
        "f7e198657825df7956c55feaab1cadc4b076f1a384a73a0f911eea24b177a931", WEB_497, QA_U1, True),
    "R10.49.6-standard": WebRelease(
        "a92ea98e88a330a6e540671e2eff72c0ff0fbfdd9a35eb99a6a0f72a0c2de959", WEB_496, QA_U1, False),
    "R10.49.6-google": WebRelease(
        "0536cd5d4b207d00bc8a643dccab9d0f3f5db03cee27b8322176cdc007116450", WEB_496, QA_U1, True),
    "R10.49.5-standard": WebRelease(
        "302f84a0ea3071809f9e7bb5daa5fffcd867ce9e61571ad9f9df84c282e2852f", WEB_495, QA_U1, False),
    "R10.49.5-google": WebRelease(
        "054e557b2a3f8c7869cc819ff6df084687747925340d7392d5692a42bec18fd2", WEB_495, QA_U1, True),
    "R10.49.3-standard": WebRelease(
        "4799c53b1ccd310042a8071a95cdacd4d1d31d5c4e7e1d791e59210b25190c5b", WEB_493, QA_493, False),
    GOOGLE_BASELINE: WebRelease(
        "7e1406f8854f3c8d628f4944d76748a6a8480d6c7fc4faedf17c48ecac18b24a", WEB_493, QA_493, True),
    "R10.49.3-u1-standard": WebRelease(
        "06cc15207b31e64d0c360f8ee3063c8bd0258c4a9ecc65c5d959a8e9e62fda38", WEB_U1, QA_U1, False,
        "c5f02bc35ee7c8d79312b127b12347625e136fd631354ea8d1feb293c82afc81"),
    "R10.49.3-u1-google": WebRelease(
        "2ba39df7ce17e706d025f47dd01efbaea6b601c4586a164f7b0bc89f7237785f", WEB_U1, QA_U1, True,
        "066e2ee360423edc060240698ab7d200131c297e6673dd585b788fb30737cce2"),
}
WEB_UV_LOCK = "97c916449cb3af8b2a2fc52040917196273a63122f385d24d4d3336d75482e53"
GOOGLE_REQUIREMENTS = "5db644b26eca1e20d7c85158b5b92027014a8973365c640d75e1ab662eb06f27"
GOOGLE_MANIFEST_PINS = {
    "ubuntu-amd64": "a29a8f7e4d3ce32f4f5ef3c26d56ade19950ffff960c1618cade19110c0e5c2a",
    "macos-arm64": "33571dc7aa08e4af0b376721040212c2c13773a606bf8c5328c133cd74be005c",
}
MANIFEST_PINS_4918 = {
    "R10.49.18-standard": {
        "macos-arm64": "9c18bcb666627ae5700cd68b91a914e9c6b3ffb29110a302ab80b1becaaceeae",
        "ubuntu-amd64": "cdcff242d0c4b3867dd75383ed57982b1aee0714550777d3bd4d875963d34364",
    },
    "R10.49.18-google": {
        "macos-arm64": "e6ecefe9b46167ec9985554d67fffb29a75162da929968c09caa6245b2a53a32",
        "ubuntu-amd64": "00ccad65738bc7453404054f008d867f3c2378a9475c4c64d853977dae27ea24",
    },
}
# Do not admit a new server by matching just the selected wheel/tarball count.
# Every dependency input and both platform manifests must match the baseline.
LOCK_PINS = {
    "qa-requirements.txt": "a9b45fd1379d4d31cd7765c0a8b53b547b42762ba359d6aaaf0af949e726f428",
    "server-requirements.txt": "3f9e5e63df35cf0a22732bf6e1c943e58ca073f444f2ef11efded90bd5f257e4",
    "package.json": "3c4b984eadc04ccb20a2fb3ddcfdcc0d1449a1744d70680f2401d0217323a9fc",
    "package-lock.json": "3918492571672e7b6b8471cb97b9799499680a4cc28f765736ef8f3f6a861554",
    "uv.lock": "b93609241cfcbecff6933138257cbd873d169f639c5b9e59ac8e03671b8390a9",
}
MANIFEST_PINS = {
    "ubuntu-amd64": "49e9ef1e3535e44c24477044470158ef3a7c5da5fb1c1127550d37c12dbc96d8",
    "macos-arm64": "7afa4f3460e62bcff67fb1489fb5a40a33cebd7bd508af659562b9c734f37c1f",
}
TARGETS = {
    "ubuntu-amd64": ("linux", "x64", "glibc", "linux-x64-gnu", "linux-x64",
                     "manylinux2014_x86_64.manylinux_2_17_x86_64", "manylinux_2_34_x86_64"),
    "macos-arm64": ("darwin", "arm64", "", "darwin-arm64", "darwin-arm64",
                    "macosx_11_0_arm64", "macosx_11_0_arm64"),
}
MANIFEST = "dependencies.json"
# R10.47 has two transitive optional dependencies exclusive to the FreeBSD
# and WebContainers Sharp fallbacks. npm may prune both on native hosts.
WASM_ONLY = frozenset(("node_modules/@emnapi/runtime", "node_modules/@img/sharp-wasm32"))
MAX_FILE = 128 << 20
MAX_BUNDLE = 256 << 20


class Stop(Exception):
    pass


def check(condition, message):
    if not condition:
        raise Stop(message)


def _location(path):
    absolute = path.absolute()
    check(absolute.resolve() == absolute and not any(ord(c) < 32 for c in str(absolute)),
          "연결 경로를 제외한 실제 폴더를 지정하세요.")
    return absolute


def _new(path):
    dest = _location(path)
    check(dest.parent.is_dir() and not os.path.lexists(dest),
          "결과 경로가 이미 있거나 상위 폴더가 없습니다. 새 경로를 지정하세요.")
    return dest


def _input(path, limit):
    path = _location(path)
    info = path.lstat()
    check(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 0 < info.st_size <= limit,
          "파일 크기와 링크 여부를 확인하세요.")
    stream = os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb")
    if not os.path.samestat(info, os.fstat(stream.fileno())):
        stream.close()
        raise Stop("검사 중 파일이 변경되었습니다.")
    return stream


def local(path, limit):
    with _input(path, limit) as stream:
        data = stream.read(limit + 1)
    check(0 < len(data) <= limit, "파일 크기 제한을 확인하세요.")
    return data


def _server_locks(payload):
    result = {}
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as kit:
        for name in ("release/server-requirements.txt", "web/package.json", "web/package-lock.json", "uv.lock"):
            member = kit.getmember("Autograde-Institution-Python/source/" + name)
            check(member.isreg() and 0 < member.size < 1 << 20, "설치 명세를 확인하세요.")
            result[Path(name).name] = kit.extractfile(member).read()
    return result


def _google(files):
    return hashlib.sha256(files["server-requirements.txt"]).hexdigest() == GOOGLE_REQUIREMENTS


def baseline(files):
    """Choose the pack from authenticated lock bytes, independent of the host."""
    google = _google(files)
    if hashlib.sha256(files["package-lock.json"]).hexdigest() == LOCK_4918:
        return "R10.49.18-google" if google else "R10.49.18-standard"
    return GOOGLE_BASELINE if google else BASELINE


def reviewed_release(folder):
    """Authenticate complete originals before opening any nested archive."""
    check(os.path.lexists(folder / KIT),
          f"{KIT} 파일을 찾을 수 없습니다. --release에는 선택한 standard 또는 google 폴더를 지정하세요.")
    payload = local(folder / KIT, 16 << 20)
    digest = hashlib.sha256(payload).hexdigest()
    expected = LOCK_PINS.copy()
    label = next((name for name, r in WEB_RELEASES.items() if r.kit == digest), None)
    release = WEB_RELEASES.get(label)
    mismatch = "SHA-256을 확인하세요. 서버와 점검기는 같은 버전의 원본을 사용하세요."
    if release:
        check(os.path.lexists(folder / WEB), f"서버와 같은 폴더에 원본 {WEB} 파일을 두세요.")
        wrapper = local(folder / WEB, 16 << 20)
        check(hashlib.sha256(wrapper).hexdigest() == release.wrapper, f"{WEB}의 {mismatch}")
        with zipfile.ZipFile(io.BytesIO(wrapper)) as archive:
            checker = archive.read(RUNNER)
        check(hashlib.sha256(checker).hexdigest() == release.checker, f"내장 점검기의 {mismatch}")
        expected["uv.lock"] = WEB_UV_LOCK
        if release.package_lock is not None:
            expected["package-lock.json"] = release.package_lock
        if release.google:
            expected["server-requirements.txt"] = GOOGLE_REQUIREMENTS
    else:
        pairs = {name: pins for name, pins in RELEASE_PAIRS.items() if pins[KIT] == digest}
        check(pairs, f"{KIT}의 {mismatch}")
        checker = local(folder / RUNNER, 16 << 20)
        pin = hashlib.sha256(checker).hexdigest()
        label = next((name for name, pins in pairs.items() if pins[RUNNER] == pin), None)
        check(label, f"{RUNNER}의 {mismatch}")
    result = _server_locks(payload)
    if release and release.previous:
        check(os.path.lexists(folder / "previous" / KIT), "갱신 시험에는 previous 폴더와 기존 서버 원본이 필요합니다.")
        original = local(folder / "previous" / KIT, 16 << 20)
        check(hashlib.sha256(original).hexdigest() == release.previous and _server_locks(original) == result,
              "갱신 시험의 previous 폴더에 같은 판의 기존 서버 원본을 두세요.")
    with zipfile.ZipFile(io.BytesIO(checker)) as qa:
        result["qa-requirements.txt"] = qa.read("qa-requirements.txt")
    check({name: hashlib.sha256(data).hexdigest() for name, data in result.items()} == expected,
          "설치본의 의존성 파일 5개가 공통 기준과 일치하지 않습니다.")
    origin = baseline(result)
    if origin == BASELINE:
        pins = MANIFEST_PINS
    elif origin == GOOGLE_BASELINE:
        pins = GOOGLE_MANIFEST_PINS
    else:
        pins = MANIFEST_PINS_4918[origin]
    check({t: hashlib.sha256(manifest(t, dependencies(result, t)[0], origin=origin)).hexdigest()
           for t in TARGETS} == pins,
          "장비별 패키지 목록이 공통 기준과 일치하지 않습니다.")
    return label, result


def release_files(folder):
    """Keep the original dependency mapping for callers preparing local files."""
    return reviewed_release(folder)[1]


@dataclass(frozen=True)
class Package:
    member: str
    url: str
    digest: str
    algorithm: str

    def verify(self, data):
        check(hashlib.new(self.algorithm, data).hexdigest() == self.digest,
              f"지문 불일치 · {self.member} 원본을 다시 준비하세요.")

    def cache_member(self):
        h = self.digest
        return Path("npm/_cacache/content-v2") / self.algorithm / h[:2] / h[2:4] / h[4:]


def dependencies(files, target):
    system, cpu, libc, swc, sharp, cffi, crypto = TARGETS[target]
    native = {f"cffi-2.1.1-cp312-cp312-{cffi}.whl", f"cryptography-50.0.2-cp311-abi3-{crypto}.whl"}
    required = (files["qa-requirements.txt"] + files["server-requirements.txt"]).decode()
    wheels = []
    for package in tomllib.loads(files["uv.lock"].decode())["package"]:
        for wheel in package.get("wheels", []):
            name = wheel["url"].rsplit("/", 1)[1]
            if name.endswith("-none-any.whl"):
                # These two entries are only selected by Python <3.11.
                if name.startswith(("pycparser-3.11-", "typing_extensions-")):
                    continue
            elif name not in native:
                continue
            if "--hash=" + wheel["hash"] in required:
                wheels.append(Package("wheels/" + name, wheel["url"], wheel["hash"].removeprefix("sha256:"), "sha256"))
    modules = {}
    for entry, spec in json.loads(files["package-lock.json"])["packages"].items():
        if not entry or any(key in spec and value not in spec[key] for key, value in
                            (("os", system), ("cpu", cpu), ("libc", libc))):
            continue
        check(entry.startswith("node_modules/") and spec["integrity"].startswith("sha512-"), "npm 명세를 확인하세요.")
        url = spec["resolved"]
        name = entry.removeprefix("node_modules/") + "/" + url.rsplit("/", 1)[1]
        modules[entry] = Package("npm/" + name, url, base64.b64decode(spec["integrity"][7:], validate=True).hex(), "sha512")
    packages = sorted(wheels + list(modules.values()), key=lambda x: x.member)
    count = 25 if _google(files) else 17
    check(len(wheels) == count and len(modules) == 68 and len(set(p.member for p in packages)) == count + 68
          and all("node_modules/" + name in modules for name in
                  (f"@next/swc-{swc}", f"@img/sharp-{sharp}", f"@img/sharp-libvips-{sharp}")),
          "대상 장비와 Python·Next.js 의존성 목록을 확인하세요.")
    return packages, modules


def manifest(target, packages, *, google=False, origin=None):
    # The ZIP names the first release using this exact set of locks. Keep
    # google=True for callers reconstructing the original Google baseline.
    if origin is None:
        origin = GOOGLE_BASELINE if google else BASELINE
    originals = PINS
    if origin != BASELINE:
        release = WEB_RELEASES[origin]
        originals = {KIT: release.kit, WEB: release.wrapper, RUNNER: release.checker}
    info = dict(schema="autograde.python.offline-dependencies.v1", release=origin,
                originals=originals,
                target=target, python="3.12", files={p.member: p.algorithm + ":" + p.digest for p in packages},
                production_approved=False, license_review_complete=False)
    return (json.dumps(info, sort_keys=True, indent=2) + "\n").encode()


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        raise Stop("패키지 주소가 변경되었습니다. 확인한 원본을 로컬에서 제공하세요.")


def fetch(package):
    url = urllib.parse.urlsplit(package.url)
    host = "files.pythonhosted.org" if package.algorithm == "sha256" else "registry.npmjs.org"
    check(url.scheme == "https" and url.netloc == host and not url.query and not url.fragment,
          "승인된 원본 주소만 사용할 수 있습니다.")
    try:
        with urllib.request.build_opener(NoRedirect()).open(package.url, timeout=45) as response:
            data = response.read(MAX_FILE + 1)
    except (OSError, ValueError):
        raise Stop(f"내려받기 실패 · {package.member}의 원본을 제공하거나 연결 상태를 확인하세요.") from None
    check(0 < len(data) <= MAX_FILE, "패키지 크기 제한을 확인하세요.")
    return data


def obtain(package, options):
    choices = []
    name = package.member.partition("/")[2]
    if package.algorithm == "sha256":
        if options.wheelhouse:
            choices.append(options.wheelhouse / name)
    else:
        if options.tarballs:
            choices.extend((options.tarballs / name, options.tarballs / Path(name).name))
        if options.npm_cache:
            choices.append(options.npm_cache / package.cache_member().relative_to("npm"))
    for item in choices:
        if os.path.lexists(item):
            return local(item, MAX_FILE)
    check(not options.local_only, f"로컬 파일 없음 · {package.member}")
    return fetch(package)


def write_member(archive, name, data):
    item = zipfile.ZipInfo(name)
    item.external_attr = 0o100600 << 16
    archive.writestr(item, data)


def _read_manifest(archive):
    names = archive.namelist()
    check(len(names) == len(set(names)) and MANIFEST in names and
          all(m.orig_filename == m.filename and stat.S_ISREG(m.external_attr >> 16)
              and m.compress_type == zipfile.ZIP_STORED and 0 < m.file_size <= MAX_FILE
              and m.file_size == m.compress_size and not m.flag_bits & 1 for m in archive.infolist())
          and archive.getinfo(MANIFEST).file_size <= 65536, "전달 ZIP의 구성과 중복 파일을 확인하세요.")
    return archive.read(MANIFEST)


@contextmanager
def _reuse(path, files, target):
    """Use only verified members shared with this edition's previous lock."""
    if path is None:
        yield None, {}
        return
    with _input(path, MAX_BUNDLE) as source, zipfile.ZipFile(source) as previous:
        meta = _read_manifest(previous)
        pins = GOOGLE_MANIFEST_PINS if _google(files) else MANIFEST_PINS
        check(hashlib.sha256(meta).hexdigest() == pins[target],
              "재사용할 ZIP은 같은 판과 장비의 이전 의존성 묶음이어야 합니다.")
        members = json.loads(meta)["files"]
        check(set(previous.namelist()) == {MANIFEST, *members}, "재사용할 ZIP의 파일 목록이 다릅니다.")
        yield previous, members


def prepare(files, options):
    output = _new(options.output)
    for source in (options.tarballs, options.npm_cache, options.wheelhouse):
        if source:
            check(_location(source).is_dir(), "패키지 원본 폴더를 확인하세요.")
    packages, _ = dependencies(files, options.target)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "class.zip"
        with (_reuse(getattr(options, "reuse", None), files, options.target) as (previous, members),
              zipfile.ZipFile(stage, "x") as archive):
            write_member(archive, MANIFEST, manifest(options.target, packages, origin=baseline(files)))
            for package in packages:
                if previous and members.get(package.member) == package.algorithm + ":" + package.digest:
                    data = previous.read(package.member)
                else:
                    data = obtain(package, options)
                package.verify(data)
                write_member(archive, package.member, data)
        result = verify(files, stage)
        os.link(stage, output)
    return result


def verify(files, path, cache=None):
    with _input(path, MAX_BUNDLE) as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
        stream.seek(0)
        with zipfile.ZipFile(stream) as archive:
            meta = _read_manifest(archive)
            for target in TARGETS:
                packages, _ = dependencies(files, target)
                if meta == manifest(target, packages, origin=baseline(files)):
                    break
            else:
                edition = "Google 선택판" if _google(files) else "표준판"
                raise Stop(f"장비 종류와 의존성 명세를 확인하세요. {edition}용 {baseline(files)} 기준 ZIP을 선택하세요.")
            check(set(archive.namelist()) == {MANIFEST, *(p.member for p in packages)}, "전달 ZIP의 파일 목록이 다릅니다.")
            if cache:
                check(host() == target, "장비와 맞는 전달 ZIP을 선택하세요.")
            for p in packages:
                data = archive.read(p.member)
                p.verify(data)
                if cache:
                    # Use only names derived from reviewed locks, never member paths.
                    dest = cache / (Path(p.member) if p.algorithm == "sha256" else p.cache_member())
                    dest.parent.mkdir(exist_ok=True, parents=True)
                    with dest.open("xb") as handle:
                        handle.write(data)
    return dict(target=target, sha256=digest, wheels=sum(p.algorithm == "sha256" for p in packages),
                npm_tarballs=sum(p.algorithm == "sha512" for p in packages), production_approved=False)


def host():
    machine = platform.machine()
    if sys.platform == "darwin" and machine == "arm64":
        return "macos-arm64"
    if sys.platform == "linux" and machine == "x86_64":
        system = platform.freedesktop_os_release()
        if system.get("ID") == "ubuntu" and system.get("VERSION_ID") == "24.04":
            return "ubuntu-amd64"
    raise Stop("Ubuntu 24.04 x86-64 또는 Apple Silicon Mac에서 활성화하세요.")


def exports(cache):
    return dict(PIP_CONFIG_FILE=os.devnull, PIP_FIND_LINKS=(cache / "wheels").as_uri(), PIP_NO_INDEX="1",
                PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_CACHE_DIR="1", npm_config_cache=str(cache / "npm"),
                npm_config_offline="true", npm_config_audit="false", npm_config_fund="false",
                npm_config_prefer_online="false", npm_config_update_notifier="false",
                npm_config_userconfig=os.devnull, NEXT_TELEMETRY_DISABLED="1")


def command(args, env, cwd, name):
    try:
        run = subprocess.run(args, env=env, cwd=cwd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, timeout=360)
    except (OSError, subprocess.TimeoutExpired):
        raise Stop(f"{name} 실행 실패 · 도구와 여유 공간을 확인하세요.") from None
    check(run.returncode == 0, f"{name} 실패 · 설치 도구 버전, 전달 ZIP과 장비 종류를 확인하세요.")


def probe(files, target, cache, work):
    _, modules = dependencies(files, target)
    env = dict(PATH=os.environ["PATH"], HOME=str(work), **exports(cache))
    for name, data in files.items():
        (work / name).write_bytes(data)
    command([sys.executable, "-IB", "-m", "venv", "env"], env, work, "Python 가상환경")
    py = work / "env/bin/python"
    command([py, "-IB", "-m", "pip", "install", "--require-hashes", "--only-binary=:all:",
             "-r", "server-requirements.txt", "-r", "qa-requirements.txt"], env, work, "Python 패키지 설치")
    command([py, "-IB", "-m", "pip", "check"], env, work, "Python 의존성 점검")
    command([py, "-IB", "-c", "from cryptography.fernet import Fernet; import cffi, pytest, openpyxl, uvicorn"],
            env, work, "Python 모듈 로딩")
    if _google(files):
        command([py, "-IB", "-c", "import requests; from google.auth.transport.requests import Request; "
                 "from google.oauth2.id_token import verify_oauth2_token"], env, work, "Google 인증 모듈 로딩")
    command(["node", "-e", "const [major,minor]=process.versions.node.split('.').map(Number);"
             "if(process.version.includes('-')||!(major===26||(major===24&&minor>=15)))process.exit(1)"],
            env, work, "Node.js 24.15 이상 24.x 또는 26.x 버전 확인")
    command(["npm", "ci", "--offline", "--include=dev", "--include=optional", "--ignore-scripts"],
            env, work, "Next.js 패키지 설치")
    lock = json.loads(files["package-lock.json"])["packages"]
    for entry in modules:
        path = work / entry / "package.json"
        if entry in WASM_ONLY and lock[entry].get("optional") and not path.exists():
            continue
        check(path.is_file() and json.loads(path.read_bytes())["version"] == lock[entry]["version"],
              f"필수 npm 패키지 누락 또는 버전 오류 · {entry}")
    _, _, _, swc, sharp, _, _ = TARGETS[target]
    command(["node", "-e", f"require('@next/swc-{swc}');require('@img/sharp-{sharp}/sharp.node');require('sharp');require('next')"],
            env, work, "Next.js SWC와 Sharp 네이티브 모듈 로딩")


def activate(files, bundle, path):
    check(os.geteuid() != 0, "sudo 없이 설치 전용 일반 사용자로 실행하세요.")
    cache = _new(path)
    cache.mkdir(mode=0o700)
    try:
        result = verify(files, bundle, cache)
        with tempfile.TemporaryDirectory() as tmp:
            probe(files, result["target"], cache, Path(tmp).resolve())
        (cache / "verified.json").write_text(json.dumps(result) + "\n")
    except BaseException:
        shutil.rmtree(cache)
        raise
    print(f"Python {result['wheels']}개와 npm {result['npm_tarballs']}개 오프라인 설치 및 모듈 점검 통과 · 현재 서버에 한정",
          file=sys.stderr)
    for key, value in exports(cache).items():
        print(f"export {key}={shlex.quote(value)}")


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    supported = ", ".join([*RELEASE_PAIRS, *WEB_RELEASES])
    commands = parser.add_subparsers(dest="action", required=True)
    for name in ("prepare", "verify", "activate"):
        cmd = commands.add_parser(name, allow_abbrev=False)
        cmd.add_argument("--release", type=Path, required=True, help="서버 tar.gz와 해당 버전 점검기 pyz 폴더 (" + supported + ")")
        if name == "prepare":
            cmd.add_argument("--target", choices=TARGETS, required=True)
            cmd.add_argument("--output", type=Path, required=True)
            cmd.add_argument("--wheelhouse", type=Path)
            cmd.add_argument("--npm-cache", type=Path)
            cmd.add_argument("--tarballs", type=Path)
            cmd.add_argument("--reuse", type=Path, help="같은 판·장비의 기존 R10.47 표준판 또는 R10.49.3 Google 의존성 ZIP을 재사용")
            cmd.add_argument("--local-only", action="store_true", help="내려받지 않고 지정한 폴더에서만 준비")
        else:
            cmd.add_argument("--bundle", type=Path, required=True)
            if name == "activate":
                cmd.add_argument("--cache", type=Path, required=True, help="활성화할 새 캐시 폴더")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        check(sys.version_info[:2] == (3, 12) and sys.implementation.name == "cpython",
              "CPython 3.12에서 실행하세요.")
        release, files = reviewed_release(args.release)
        if args.action == "activate":
            activate(files, args.bundle, args.cache)
        else:
            result = prepare(files, args) if args.action == "prepare" else verify(files, args.bundle)
            print(json.dumps(dict(result, release=release, dependency_baseline=baseline(files)), sort_keys=True))
    except Stop as exc:
        print(exc, file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError, zipfile.BadZipFile, tarfile.TarError, RuntimeError):
        print("서버와 점검기 원본, 전달 파일과 폴더 권한을 확인하세요. 지원 버전은 " + supported + "입니다.", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
