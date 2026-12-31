"""Assemble a separate Apple Silicon classroom trial from verified, read-only inputs.

The compact installer supplies Python, the classroom server, Nginx, Playwright,
the isolated grader and the native launcher. The static profile contains none
of the original Next output or npm execution tree. Sign only for local tests.
"""
from __future__ import annotations

import argparse
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
from tarfile import open as open_tar
import tempfile
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED


HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import mac_portal_static as portal
    import mac_static_notices as notices
    import mac_trial_runtime as runtime
    import mac_trial_compat as compat
    from portal_trial import install, live_entry, trial
finally:
    sys.path.pop(0)


VERSION, BUILD = "10.49.4", "1049.4"
LIVE = "10.49.7"
RESUME = "10.49.8"
FACULTY = "10.49.14"
BUILDS = {VERSION: BUILD, LIVE: "1049.7", RESUME: "1049.8", FACULTY: "1049.14"}
# The Mac trial uses the standard edition. Replace the WHOLE server tree,
# including the release wheel and recorded sources for the React bundle.
SERVER_SHA = "4f80330480e14568c632050441ebae36ef069cfb6f53728d9bafa2a5c56469aa"
SERVER_INDEX = "312a6bd10904172ebbc8cb526653e448a15d0cbe00c905ca8754c832fa4594a6"
SERVER_MANIFEST = "192f3269c1d12b6f3d89bb31667ece425cbcf8fff2f00c14cc28caac55af6565"
# The archive, full file+mode inventory, and source manifest travel together.
# Never accept a reviewed .7 archive in the .8 profile or vice versa.
SERVERS = {
    FACULTY: ("d12e895dd5a5875cc495b1e6774b18d2ab31505ca9cd56522949599f24bf72cf",
              "2730d9099e47cd80531f9bf3dab21a0b791da9c33a095efd3e745730bb6a75e7",
              "197953f600fc9309326899c2c42e18325cdb2a6fb2fe54311146deb4937e1579"),
    LIVE: (SERVER_SHA, SERVER_INDEX, SERVER_MANIFEST),
    RESUME: ("e9635d9bd7b8cdfc7ebf64f7d5deaacda891ac809126f21627a87f4b7d0e355f",
             "97a7fab163556cad47cda2b84f3e78f185d31b513e7e5f10dbb9ca07fa59ee9c",
             "f95e22f993eada6f0b009a32d9e77e1ba5d029768c2994e43610880f9abaea59"),
}
LIVE_BASE = "a13b08ecff87f9eeb2de3d50a1cc5478815e75544bbe88f84172abb11de73162"
PARENT = "367a807937955a43fbd6edf621b4e65c104a7e238ae64a7ada17a6dfafb0fc53"
PARENT_INDEX = "8481c749f69c81ff259c24d192da4e78d9f2a06888d3eec84e60b4849501390e"
BASE = "c0ed3e4eabe60e68731c4c87e65afd7aeb3f037618fde8024ad1f3490b26be18"
LAUNCHER = "8da8dfbf283491dd283a6e105e5e8cd316fc398f01ebbee80f8006e7f1e8cd80"
FACULTY_LAUNCHER = "0e137256b4858760fb34d5314dbc3398cb6140bdb73eb75af5723665071f2b68"
FACULTY_ZIP = "262839e3ac85903f3c7bfbbd78cdd98297697c3f6aab237a7aa2c6cead966e90"
APP = install.APP + "/Contents/"
RES = APP + "Resources/"
PLIST = APP + "Info.plist"
EXE = APP + "MacOS/AutogradeTrial"
SIGNATURE = APP + "_CodeSignature/CodeResources"
STATIC = ".runtime/static-portal/"
SOURCE = ".runtime/Autograde-Institution-Python/source/"
INSTITUTION = ".runtime/Autograde-Institution-Python/"
SHIMS = {SOURCE + name for name in ("scripts/demo_python_class.py", "tests/isolated/classroom_https.py")}
WEB = SOURCE + "web/"
OLD_PORTAL = (WEB + "node_modules/", WEB + ".next/")
START = "notices/START.html"
CODE = {RES + "trial.py": "portal_trial/trial.py", RES + "static_proxy.py": "portal_trial/static_proxy.py",
        RES + "mac_portal_static.py": "mac_portal_static.py"}


def digest(data):
    return sha256(data).hexdigest()


def check(ok, message="설치본을 구성하는 원본과 검증값을 확인하세요."):
    if not ok:
        raise ValueError(message)


def encoded(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":")).encode()


def _server_member(key):
    return key.startswith(INSTITUTION) and key not in SHIMS


def _server_index(entries, release=LIVE):
    _, index, manifest = SERVERS[release]
    check(len(entries) == (400 if release == FACULTY else 391) and digest(encoded(entries)) == index,
          "기관 서버 구성 파일과 권한을 확인하세요.")
    check(entries.get(SOURCE + ".autograde-source-manifest.json") == [manifest, False])


def _server(path, release=LIVE):
    check(path is not None and path.is_file() and path.resolve(strict=True) == path.absolute(),
          f"R{release} 표준판 Autograde-Institution-Python.tar.gz를 지정하세요.")
    with path.open("rb") as stream:
        data = stream.read((32 << 20) + 1)
    check(digest(data) == SERVERS[release][0], f"R{release} 표준판의 서버 원본과 SHA-256이 다릅니다.")
    # Only read regular files in memory after matching the reviewed archive.
    files, entries = {}, {}
    with open_tar(fileobj=BytesIO(data), mode="r:gz") as archive:
        for item in archive:
            name = ".runtime/" + item.name
            check(_server_member(name) and item.isfile() and item.mode in (0o600, 0o700)
                  and name not in entries and ".." not in item.name.split("/"))
            raw = archive.extractfile(item).read()
            files[name] = raw
            entries[name] = [digest(raw), item.mode == 0o700]
    _server_index(entries, release)
    return files, entries


def _base(entries, release=VERSION):
    if release in SERVERS:
        _server_index({k: v for k, v in entries.items() if _server_member(k)}, release)
        entries = {k: v for k, v in entries.items() if not _server_member(k)}
    size, pin = (1250, LIVE_BASE) if release in SERVERS else (1641, BASE)
    check(len(entries) == size and digest(encoded(entries)) == pin,
          "기존 채점기, 수업 원본 또는 실행 환경이 변경됐습니다.")


def _entry(pin, release=VERSION):
    data = (HERE / "portal_trial/install.py").read_bytes()
    check(digest(data) == "7844b2e116620ea0ae7602f319593a25e8562554bee84137b5a90a01906c4ba8")
    return (data.replace(install.INDEX.encode(), pin.encode())
            .replace(b"10.49.2", release.encode()).replace(b"1049.2", BUILDS[release].encode()))


def _samples(read):
    result = {}
    for key, pin in live_entry.SAMPLES.items():
        raw = read(key)
        check(digest(raw) == pin, "교수자 과제와 학생용 실습 자료가 검토한 판과 다릅니다.")
        result[RES + "Samples/" + key] = raw
    return result


def _faculty_samples(path, server):
    check(path is not None and path.is_file() and path.resolve(strict=True) == path.absolute()
          and path.stat().st_size <= 45 << 20, "--faculty로 같은 판의 교수자 ZIP을 지정하세요.")
    raw = path.read_bytes()
    check(digest(raw) == FACULTY_ZIP, "교수자용 시연 ZIP의 SHA-256을 확인하세요.")
    with ZipFile(BytesIO(raw)) as archive:
        def read(key):
            if key in ("1-60.py", "2-100.py"):
                path = "partial.py" if key == "1-60.py" else "solution.py"
                return server[SOURCE + "src/autograde/workshops/python_bicycle/instructor/" + path]
            return archive.read(key if key.startswith("student/") else "instructor-only/" + key)
        return _samples(read)


def _changes(original, static, release=VERSION):
    doc = json.loads(static["inventory.json"])
    web = notices.inventory_pin(release)
    check(digest(static["inventory.json"]) == web and trial.STATIC_WEB == notices.INVENTORY_SHA256)
    extra = notices.documents(original, doc, static, release=release)
    extra.update({STATIC + key: data for key, data in static.items()})
    extra.update({name: (HERE / path).read_bytes() for name, path in CODE.items()})
    if release in SERVERS:
        extra[RES + "guide.html"] = (HERE / "portal_trial/guide.html").read_bytes()
        launcher = extra[RES + "trial.py"]
        manifest = SERVERS[release][2]
        pins = [(trial.STATIC_WEB, web), (trial.PINS[".autograde-source-manifest.json"], manifest)]
        if release in (RESUME, FACULTY):
            # Bind the separate combined-publication capability check to this
            # manifest too. Keep the original .7 launcher reproducible.
            pins.append((SERVER_MANIFEST, manifest))
            guide = extra[RES + "guide.html"]
            marker = b'<li><h3 id="result-step">'
            check(guide.count(marker) == 1)
            end = guide.index(b"</li>", guide.index(marker)) + len(b"</li>")
            extra[RES + "guide.html"] = guide[:end] + (HERE / "portal_trial/resume.html").read_bytes() + guide[end:]
        for old, new in pins:
            check(launcher.count(old.encode()) == 1, "실행기의 포털 및 서버 검증값을 확인하세요.")
            launcher = launcher.replace(old.encode(), new.encode())
        extra[RES + "trial.py"] = launcher
    if release == FACULTY:
        for item in ("faculty_live.py", "portal_trial/live_entry.py", "portal_trial/live_supervisor.py",
                     "faculty_tryout/live-desk.html"):
            extra[RES + Path(item).name] = (HERE / item).read_bytes()
    extra[RES + "Notices.sha256"] = digest(extra[START]).encode()
    extra[RES + "settings.json"] = encoded(dict(layout="portable-v1", web=web))
    return extra


def _run(*args):
    subprocess.run(["/usr/bin/codesign", *args], check=True, timeout=60, stdin=subprocess.DEVNULL)


def _restore_app(folder, archive, index, changes=None, release=VERSION):
    app = folder / install.APP
    for name in (set(index) | set(changes or {})):
        if not name.startswith(APP):
            continue
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        raw = changes[name] if changes and name in changes else archive.read(name)
        path.write_bytes(raw)
        path.chmod(0o700 if name == EXE else 0o600)
    if changes:
        if release == FACULTY:
            subprocess.run(["/usr/bin/xcrun", "swiftc", "-target", "arm64-apple-macosx15.0",
                            "-O", "-framework", "AppKit", "-DFACULTY_LIVE", "-o", folder / EXE,
                            "scripts/portal_trial/Launcher.swift"], cwd=HERE.parent, check=True, timeout=180)
            (folder / EXE).chmod(0o700)
        info = plistlib.loads((folder / PLIST).read_bytes())
        check(info["CFBundleShortVersionString"] == "10.49.2" and info["CFBundleVersion"] == "1049.2")
        info.update(CFBundleShortVersionString=release, CFBundleVersion=BUILDS[release])
        (folder / PLIST).write_bytes(plistlib.dumps(info))
        _run("--force", "--sign", "-", app)
    _run("--verify", "--strict", app)
    info = plistlib.loads((folder / PLIST).read_bytes())
    check(info.get("CFBundleShortVersionString") == release and info.get("CFBundleVersion") == BUILDS[release]
          and info.get("CFBundleExecutable") == "AutogradeTrial"
          and info.get("CFBundleIdentifier") == "kr.simultech.autograde.python.trial"
          and info.get("LSMinimumSystemVersion") == "15.0")
    # Verify machine code independently, removing the signature only from a
    # temporary copy. Re-signing must not silently introduce a new launcher.
    unsigned = folder / "launcher-check"
    unsigned.write_bytes((folder / EXE).read_bytes())
    _run("--remove-signature", unsigned)
    check(digest(unsigned.read_bytes()) == (FACULTY_LAUNCHER if release == FACULTY else LAUNCHER),
          "Mac 실행기의 컴파일 결과가 검토한 실행 파일과 다릅니다.")
    return {name: (folder / name).read_bytes() for name in (PLIST, EXE, SIGNATURE)}


def verify(archive, index, release=VERSION):
    """Validate both original inventory and replacements, including the signed application."""
    check(not any(p.startswith(OLD_PORTAL) for p in index))
    pin = digest(archive.read("index.json"))
    check(archive.read("__main__.py") == _entry(pin, release) and install.inventory(archive, pin) == index)
    static = {k[len(STATIC):]: archive.read(k) for k in index if k.startswith(STATIC)}
    additions = _changes(archive.read("notices/original-10.49.2.html"), static, release)
    if release == FACULTY:
        additions.update(_samples(lambda name: archive.read(RES + "Samples/" + name)))
    if release == VERSION and index.get(RES + "trial.py") == [
            "c7b59659f33ab9abf9f93d156e475b56c2cc8026d7bcfbe87017a9afe4abbde9", False]:
        # Historical installer predates the combined publication controls.
        additions[RES + "trial.py"] = archive.read(RES + "trial.py")
    inherited = {k: v for k, v in index.items() if k not in additions and k not in (PLIST, EXE, SIGNATURE)}
    _base(inherited, release)
    for name, raw in additions.items():
        check(index.get(name) == [digest(raw), False])
    check(index[EXE][1] and not index[PLIST][1] and not index[SIGNATURE][1])
    install.transfer(archive, index)
    runtime.verify(index)
    native = compat.audit_payload(archive, index, install.MINIMUM)
    with tempfile.TemporaryDirectory() as tmp:
        _restore_app(Path(tmp), archive, index, release=release)
    return len(native)


def _static(path, release=VERSION):
    web = notices.inventory_pin(release)
    portal.load(path, web)
    files = {"inventory.json": portal._read(path / "inventory.json", web)}
    for name, pin in json.loads(files["inventory.json"])["files"].items():
        files[name] = portal._read(path / name, pin)
    return files


def _write(out, name, data):
    entry = ZipInfo(name)
    entry.create_system = 3
    entry.external_attr = 0o100600 << 16
    out.writestr(entry, data, compress_type=ZIP_DEFLATED, compresslevel=3)


def build(compact, static, output, *, release=VERSION, server=None, faculty=None):
    check(output.suffix == ".pyz" and output.parent.resolve(strict=True) == output.absolute().parent
          and not os.path.lexists(output), "기존 폴더에서 새 .pyz 이름을 지정하세요.")
    check(compact.resolve(strict=True) == compact.absolute() and compact.is_file())
    check(release in BUILDS and (server is not None) == (release in SERVERS),
          "--server로 같은 판의 표준판 서버를 지정하세요. 10.49.4에서는 생략하세요.")
    check((release == FACULTY) == (faculty is not None), "10.49.14에만 --faculty로 교수자 ZIP을 지정하세요.")
    files = _static(static, release)
    server_files, server_entries = _server(server, release) if release in SERVERS else ({}, {})
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        folder = Path(scratch)
        staged = folder / "classroom.pyz"
        with compact.open("rb") as stream:
            check(file_digest(stream, "sha256").hexdigest() == PARENT, "10.49.2 경량 설치 원본을 확인하세요.")
            stream.seek(0)
            with ZipFile(stream) as parent:
                old = install.inventory(parent, PARENT_INDEX)
                install.transfer(parent, old)
                extra = _changes(parent.read(START), files, release)
                if release == FACULTY:
                    extra.update(_faculty_samples(faculty, server_files))
                extra.update(_restore_app(folder, parent, old, extra, release))
                keep = {k: v for k, v in old.items() if k not in extra and not k.startswith(OLD_PORTAL)
                        and not (release in SERVERS and _server_member(k))}
                keep.update(server_entries)
                _base(keep, release)
                # Source inputs in the Mac profile must match the code used
                # to compile the portal. npm production packages have separate pins.
                for name, pin in json.loads(files["inventory.json"])["inputs"].items():
                    if not name.startswith("web/node_modules/"):
                        check(keep[SOURCE + name][0] == pin)
                entries = keep | {k: [digest(v), k == EXE] for k, v in extra.items()}
                index = encoded(entries)
                with ZipFile(staged, "x") as archive:
                    for key in sorted(entries):
                        raw = extra[key] if key in extra else server_files[key] if key in server_files else parent.read(key)
                        _write(archive, key, raw)
                    _write(archive, "index.json", index)
                    _write(archive, "__main__.py", _entry(digest(index), release))
        with ZipFile(staged) as archive:
            count = verify(archive, entries, release)
        staged.chmod(0o600)
        with staged.open("rb") as stream:
            pin = file_digest(stream, "sha256").hexdigest()
        os.link(staged, output)
    return dict(sha256=pin, native_images=count, files=len(entries), release=release, production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for arg in ("compact", "static", "output"):
        parser.add_argument("--" + arg, required=True, type=Path)
    parser.add_argument("--release", choices=BUILDS, default=VERSION)
    parser.add_argument("--server", type=Path, help="해당 버전의 표준판 Autograde-Institution-Python.tar.gz")
    parser.add_argument("--faculty", type=Path, help="10.49.14 교수자 전용 ZIP")
    print(json.dumps(build(**vars(parser.parse_args()))))
