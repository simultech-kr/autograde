"""Derive Mac classroom notices from its actual Python wheels without importing payloads."""
from __future__ import annotations

from email.parser import BytesHeaderParser
from hashlib import sha256
from io import BytesIO
import json
import re
from zipfile import BadZipFile, ZipFile

if __package__:
    from .mac_trial_wheel import verify_wheel
else:
    from mac_trial_wheel import verify_wheel


_PIP = ".local/python/lib/python3.12/ensurepip/_bundled/pip-26.3.1-py3-none-any.whl"
_PIP_PIN = "5a08f47025d7d2502ca1434017098ba9ad26ab253cbfde8065aa4accc0d22afb"
_SERVER = {"cffi", "click", "cryptography", "defusedxml", "dill", "et-xmlfile", "h11", "openpyxl",
           "pycparser", "pyjevsim", "python-multipart", "uvicorn"}
_BROWSER = {"greenlet": "3.5.6", "playwright": "1.66.0"}
_DRIVER = "playwright/driver/"
# Measured from the Node in the reviewed Playwright 1.66.0 macOS arm64 wheel
# (build_mac_trial.BROWSER). The build and release stages authenticate native code
# separately. Hold all *other* RECORD lines constant across Developer ID signing.
_PLAYWRIGHT = "wheels/playwright-1.66.0-py3-none-macosx_11_0_arm64.whl"
_RECORD_PIN = "f6e7f205d6c4186c00348fdc9e0cf5f214dfc0d7fa41dffe7f9279407e349a74"
_NODE_LICENSE_PIN = "8e603aa87c70d36e497004f0dec63111511cb61b7d65ace12e10ea791599286c"
_NOTICE = re.compile(r"(?:licen[cs]e|notice|copying|authors|thirdpartynotices)(?:[.][a-z0-9]+)?"
                     r"|[a-z0-9._-]+[.]license", re.I | re.ASCII)


def _check(condition):
    if not condition:
        raise ValueError("Mac 시연용 Python 패키지의 버전과 고지 원문을 확인하세요.")


def _canonical(name):
    _check(isinstance(name, str) and re.fullmatch(r"[A-Za-z0-9]+(?:[._-][A-Za-z0-9]+)*", name))
    return re.sub(r"[._-]", "-", name).lower()


def _text(wheel, name):
    _check(0 < wheel.getinfo(name).file_size <= 2 << 20)
    data = wheel.read(name)
    _check(data.decode("utf-8").strip() and b"\0" not in data)
    return data


def _metadata(wheel, source):
    paths = [name for name in wheel.namelist() if name.endswith(".dist-info/METADATA")]
    _check(len(paths) == 1)
    info = paths[0].split("/")[0]
    meta = BytesHeaderParser().parsebytes(_text(wheel, paths[0]))
    _check(len(meta.get_all("Name", ())) == len(meta.get_all("Version", ())) == 1)
    name, version = _canonical(meta["Name"]), meta["Version"]
    _check(re.fullmatch(r"[0-9]+(?:\.[0-9]+)+", version))
    prefix = f"{name.replace('-', '_')}-{version}"
    _check(info == prefix + ".dist-info" and source.rsplit("/", 1)[-1].startswith(prefix + "-"))
    declaration = meta.get("License-Expression") or meta.get("License") or ""
    _check(isinstance(declaration, str) and len(declaration) <= 120 and declaration.isprintable())
    for filename in meta.get_all("License-File", ()):
        _check(_NOTICE.fullmatch(filename.rsplit("/", 1)[-1]))
        _check(any(info + prefix + filename in wheel.namelist() for prefix in ("/", "/licenses/")))
    return info, name, version, declaration


def _pip_vendors(wheel):
    """Cross-check the manifest and its local CycloneDX inventory, including aliases."""
    versions = {}
    for line in _text(wheel, "pip/_vendor/vendor.txt").decode().splitlines():
        name, _, version = line.strip().partition("==")
        name = _canonical(name)
        _check(name not in versions and re.fullmatch(r"\d+(?:\.\d+)+", version, re.ASCII))
        versions[name] = version
    components = json.loads(_text(wheel, "pip/_vendor/bom.cdx.json"))["components"]
    declared = [(_canonical(c["name"]), c["version"]) for c in components if c["name"] != "pip"]
    _check(len(versions) == len(declared) == 18 and versions == dict(declared))
    return versions


def _driver(wheel, source, info, version, notices, add):
    _check(source == _PLAYWRIGHT)
    node = _DRIVER + "node"
    record = wheel.read(info + "/RECORD").splitlines(keepends=True)
    stable = b"".join(line for line in record if not line.startswith((node + ",").encode()))
    _check(sha256(stable).hexdigest() == _RECORD_PIN and wheel.getinfo(node).file_size > 0)
    license_path = _DRIVER + "LICENSE"
    _check(sha256(_text(wheel, license_path)).hexdigest() == _NODE_LICENSE_PIN)
    add("node", "Node.js", "26.15.0", "", node, [license_path])
    package = _DRIVER + "package/"
    metadata = package + "package.json"
    core = json.loads(_text(wheel, metadata))
    _check((core["name"], core["version"], core["license"]) == ("playwright-core", version, "Apache-2.0"))
    paths = sorted(p for p in notices if p.startswith(package))
    _check({p.removeprefix(package) for p in paths} == {
        "LICENSE", "NOTICE", "ThirdPartyNotices.txt", "lib/serverRegistry.js.LICENSE",
        "lib/utilsBundle.js.LICENSE", "lib/webp_codec.LICENSE"})
    add("browser", core["name"], version, core["license"], metadata, paths)


def _collect_wheel(wheel, source, existing, rows, files):
    info, name, version, declaration = _metadata(wheel, source)
    notices = {p for p in wheel.namelist() if _NOTICE.fullmatch(p.rsplit("/", 1)[-1])}
    remaining = set(notices)

    def add(group, package, release, license_name, member, paths):
        _check(paths)
        folder = f"{_canonical(package)}-{release}"
        links = []
        for pos, path in enumerate(paths, 1):
            _check(path in remaining)
            remaining.remove(path)
            raw = _text(wheel, path)
            link = existing.get((folder, raw)) if group == "python" else None
            if not link:
                leaf = path.rsplit("/", 1)[-1].removesuffix(".txt")
                link = f"trial/python/{folder}/{pos:02}-{leaf}.txt"
                _check(link not in files)
                files[link] = raw
            links.append(link)
        rows.append(dict(group=group, name=package, version=release, license=license_name,
                         source=source + ("!" + member if member else ""), notices=links))

    direct = sorted(p for p in notices if p.startswith(info + "/") and "/_vendor/" not in p)
    if source == _PIP:
        _check((name, version) == ("pip", "26.3.1"))
        add("pip", name, version, declaration, "", direct)
        for vendor, release in sorted(_pip_vendors(wheel).items()):
            module = "pkg_resources" if vendor == "setuptools" else vendor.replace("-", "_")
            prefix = f"pip/_vendor/{module}/"
            paths = sorted(p for p in notices if p.startswith(prefix))
            for path in paths:
                mirror = info + "/licenses/src/" + path
                _check(mirror in remaining and _text(wheel, path) == _text(wheel, mirror))
                remaining.remove(mirror)
            entry = prefix + "__init__.py"
            wheel.getinfo(entry)
            add("pip", vendor, release, "", entry, paths)
    elif name in _BROWSER:
        _check(version == _BROWSER[name])
        add("browser", name, version, declaration, "", direct)
        if name == "playwright":
            _driver(wheel, source, info, version, notices, add)
    else:
        _check(name in _SERVER)
        add("python", name, version, declaration, "", direct)
    _check(not remaining)
    return name


def collect(archive: ZipFile, index: dict) -> tuple[list[dict], dict[str, bytes]]:
    """Return component rows and new UTF-8 texts with paths relative to notices/."""
    try:
        inputs = {name for name in index if name.startswith("wheels/")}
        _check(len(inputs) == 14 and _PIP in index)
        existing = {}
        for key in sorted(index):
            match = re.fullmatch(r"notices/wheels/([a-z0-9.-]+)/[a-zA-Z0-9._-]+\.txt", key)
            if match and 0 < archive.getinfo(key).file_size <= 2 << 20:
                existing[(match[1], archive.read(key))] = key.removeprefix("notices/")
        rows, files, seen = [], {}, set()
        for source in sorted(inputs | {_PIP}):
            _check(source == _PIP or re.fullmatch(r"wheels/[A-Za-z0-9._-]+\.whl", source))
            _check(0 < archive.getinfo(source).file_size <= 192 << 20)
            data = archive.read(source)
            if source == _PIP:
                _check(sha256(data).hexdigest() == _PIP_PIN)
            verify_wheel(data)
            with ZipFile(BytesIO(data)) as wheel:
                seen.add(_collect_wheel(wheel, source, existing, rows, files))
        _check(seen == _SERVER | _BROWSER.keys() | {"pip"})
        return rows, files
    except (BadZipFile, KeyError, IndexError, AttributeError, TypeError, UnicodeError) as exc:
        raise ValueError("Mac 시연용 Python 고지 자료를 읽을 수 없습니다.") from exc
