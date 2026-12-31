"""Prepare reviewed Autograde Python Mac builds for internal distribution testing.

Rehearsal never emits a redistributable file. Signing requires an explicit
Developer ID and tests the relocated, signed copy before emitting a new ZIP.
No submission to a notary service takes place here.
"""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import plistlib
import re
import shutil
import stat
import struct
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import mac_trial_sign as signing
from scripts import bicycle_mac_payload as payload
from scripts.delivery_signature.verify import _regular
from scripts.verify_bicycle_delivery import APP, fingerprint, relative

IDENTIFIER = "kr.simultech.autograde.bicycle.rehearsal"
LAUNCHER = "Contents/MacOS/AutogradePython"
ENGINE = "Contents/Resources/Engine/"
NODE = ENGINE + "Python/packages/playwright/driver/node"
EXECUTABLES = frozenset([LAUNCHER, NODE, ENGINE + "Python/bin/python3",
                         ENGINE + "Proxy/bin/nginx", ENGINE + "Proxy/libexec/nginx"])
TICKET = "Contents/CodeResources"
STAGES = ["ENGINE", "FILES", "PORTAL", "BROWSER", "AUTHOR", "SAVE", "FIRST", "RETRY", "CLEAN", "PASSED"]
RUNTIME_ERRORS = frozenset({
    "BUSY", "CANCEL", "VERIFY", "RUNTIME", "WORKSPACE", "LOCATION", "MISSING", "DOCKER",
    "PLATFORM", "REMOTE", "SPACE", "CONFLICT", "PROBE", "STORE", "LOAD", "GRADER", "CHROME", "CLEANUP",
})
NATIVES, SLICES = 72, 73


def _pinned_copy(source, work):
    file = work / "original.zip"
    with _regular(source) as (reader, size):
        possible = [r for r in payload.RELEASES if r.size == size]
        if not possible or source.suffix != ".zip":
            versions = ", ".join(r.version for r in payload.RELEASES)
            raise ValueError(f"검토한 Mac 원본 ZIP이 필요합니다. 지원 버전은 {versions}입니다.")
        with file.open("xb") as stream:
            shutil.copyfileobj(reader, stream, 1 << 20)
    digest = fingerprint(file)
    matched = [r for r in possible if r.archive == digest]
    if len(matched) != 1:
        raise ValueError("교수자 시연 원본 ZIP의 검증값이 다릅니다.")
    return file, matched[0]


def _members(archive, stapled):
    """Validate all headers before extraction. Do not interpret links or resource forks."""
    rows = archive.infolist()
    shapes = [r for r in payload.RELEASES if r.files + r.directories + int(stapled) == len(rows)]
    if (not shapes or archive.comment
            or min(row.header_offset for row in rows) != 0
            or sum(row.file_size for row in rows) > 480 << 20):
        raise ValueError("앱 파일 개수 또는 크기 오류")
    # ditto writes an ordinary single-disk ZIP without a comment. Bind the
    # central directory to EOF so appended bytes are not silently carried.
    stream = archive.fp
    end = stream.seek(-22, os.SEEK_END)
    magic, disk, first, count, total, length, start, comment = struct.unpack("<4s4H2IH", stream.read(22))
    if (magic != b"PK\x05\x06" or disk or first or comment or count != total or total != len(rows)
            or start != archive.start_dir or start + length != end
            or sum(46 + len(row.filename.encode()) + len(row.extra) for row in rows) != length):
        raise ValueError("앱 ZIP의 파일 목록과 끝 위치가 다릅니다.")
    directories, seen = set(), set()
    ticket = False
    for row in rows:
        name = relative(row.filename.removesuffix("/"))
        mode = row.external_attr >> 16
        if (name.casefold() in seen or row.orig_filename != row.filename
                or not name.isascii() or len(name) > 256 or row.flag_bits & ~8 or row.comment
                or row.compress_type not in (0, 8) or mode & 0o7022
                or (row.extra and not (len(row.extra) == 12 and row.extra[:4] == b"UX\x08\0"))):
            raise ValueError("허용되지 않은 앱 ZIP 항목")
        seen.add(name.casefold())
        if name != APP and not name.startswith(APP + "/Contents/") and name != APP + "/Contents":
            raise ValueError("앱 폴더 밖의 항목입니다.")
        if row.is_dir():
            if not stat.S_ISDIR(mode) or row.file_size:
                raise ValueError("앱 폴더 형식 오류")
            directories.add(name)
        else:
            key = name.removeprefix(APP + "/")
            if (not stat.S_ISREG(mode) or name in (APP, APP + "/Contents")
                    or bool(mode & 0o111) != (key in EXECUTABLES) or row.file_size > 160 << 20):
                raise ValueError("앱 파일 형식 또는 권한 오류")
            ticket |= key == TICKET
    if not any(len(directories) == r.directories for r in shapes) or ticket != stapled:
        raise ValueError("앱 폴더 개수 또는 공증 티켓 상태 오류")
    if any(str(Path(row.filename).parent) not in directories for row in rows if row.filename != APP + "/"):
        raise ValueError("앱 폴더 구조 오류")
    return rows


def extract_candidate(archive: Path, directory: Path, *, stapled=False) -> Path:
    """Read a private ZIP copy into a fresh private directory, never a user's installed app."""
    if (not stat.S_ISDIR(directory.lstat().st_mode) or any(directory.iterdir())
            or not stat.S_ISREG(archive.lstat().st_mode) or not 0 < archive.stat().st_size <= 320 << 20):
        raise ValueError("빈 임시 폴더와 검증할 ZIP을 확인하세요.")
    with ZipFile(archive) as source:
        rows = _members(source, stapled)
        for row in sorted(rows, key=lambda r: r.filename):
            path = directory / row.filename
            if row.is_dir():
                path.mkdir(mode=0o700)
            else:
                with source.open(row) as reader, path.open("xb") as writer:
                    shutil.copyfileobj(reader, writer, 1 << 20)
                path.chmod(0o700 if row.external_attr >> 16 & 0o111 else 0o600)
    return directory / APP


def _identifier(name):
    return IDENTIFIER if name == LAUNCHER else IDENTIFIER + ".runtime." + sha256(name.encode()).hexdigest()[:24]


def _seal(app, names, key, entitlements):
    from scripts import bicycle_mac_records as records
    if len(names) != NATIVES or not {NODE, LAUNCHER}.issubset(names):
        raise ValueError("서명 대상 목록을 확인하세요.")
    entitlements.write_bytes(plistlib.dumps(signing.JIT))
    for name in sorted(set(names) - {LAUNCHER}):
        signing.sign_native(app / name, _identifier(name), key, entitlements if name == NODE else None)
    records.refresh(app)
    signing.sign_native(app, IDENTIFIER, key)


def _inspect(app, team, *, stapled=False):
    from scripts import bicycle_mac_records as records
    release, names = payload.identify(app, stapled=stapled)
    if len(names) != NATIVES or set(names) & EXECUTABLES != EXECUTABLES - {ENGINE + "Proxy/bin/nginx"}:
        raise ValueError("예상한 네이티브 실행 파일을 확인하세요.")
    slices = 0
    for name in names:
        binary = app / name
        slices += signing.verify_native(app if name == LAUNCHER else binary, binary, name, team,
                                        _identifier(name), signing.JIT if name == NODE else {})
    if slices != SLICES:
        raise ValueError("검증한 아키텍처 수가 다릅니다.")
    signing._run(signing.CODESIGN, "--verify", "--strict", "--deep", "--all-architectures", app)
    return dict(**release.info(),
                signature="developer-id" if team else "ad-hoc", native_files=len(names),
                architecture_signatures=slices, entitlements={NODE: signing.JIT},
                signed_components=records.describe(app), updated_records=sorted(records.RECORDS),
                production_approved=False)


def verify_signed(app: Path, team: str, *, stapled=False):
    """The notary must never accept an ad-hoc rehearsal."""
    signing._team(team)
    details = signing._run(signing.CODESIGN, "--display", "--verbose=3", app).stderr.splitlines()
    if b"Signature=adhoc" in details:
        raise ValueError("이 ZIP은 임시 서명한 내부 시연본입니다. Developer ID로 서명한 후보 ZIP을 사용하세요.")
    return _inspect(app, team, stapled=stapled)


def _host():
    if (platform.system() != "Darwin" or platform.machine() != "arm64" or sys.version_info[:2] != (3, 12)
            or int(platform.mac_ver()[0].split(".")[0]) < 15 or os.geteuid() == 0):
        raise ValueError("macOS 15 이상 Apple Silicon에서 일반 사용자와 Python 3.12로 실행하세요.")


def preflight(source):
    """Inspect signing prerequisites without running the app, using a key or contacting Apple."""
    _host()
    tools = {}
    for program in ("notarytool", "stapler"):
        try:
            signing._run("/usr/bin/xcrun", "--find", program)
            tools[program] = True
        except ValueError:
            tools[program] = False
    # Return no keychain aliases, names, certificate fingerprints or team IDs.
    raw = signing._run("/usr/bin/security", "find-identity", "-v", "-p", "codesigning").stdout
    identities = len(re.findall(rb'^\s*\d+\) [A-F0-9]{40} "Developer ID Application: .+ \([A-Z0-9]{10}\)"\s*$',
                                raw, re.M))
    with TemporaryDirectory() as folder:
        work = Path(folder).resolve()
        original, release = _pinned_copy(source.parent.resolve(strict=True) / source.name, work)
        scratch = work / "input"
        scratch.mkdir(mode=0o700)
        app = extract_candidate(original, scratch)
        names = _original(app, release)
        signing._run(signing.CODESIGN, "--verify", "--strict", "--deep", app)
        data = signing._run(signing.CODESIGN, "--display", "--entitlements", "-", "--xml", app / NODE)
        entitlements = plistlib.loads(data.stdout)
    issues = []
    if not identities:
        issues.append("이 Mac에 유효한 Developer ID Application 서명 인증서와 개인 키 쌍이 없습니다.")
    if not all(tools.values()):
        issues.append("공증을 진행할 Mac에서 notarytool 및 stapler 설치 상태를 확인하세요.")
    return dict(**release.info(), source_signature="ad-hoc",
                native_files=len(names), developer_id_identities=identities, tools=tools,
                original_node_entitlements=sorted(entitlements), target_node_entitlements=sorted(signing.JIT),
                issues=issues, local_prerequisites_found=not issues, production_approved=False,
                submitted=False, classroom_checked=False)


def _original(app, release):
    found, names = payload.identify(app, original=True)
    if found != release:
        raise ValueError("원본 ZIP과 앱 버전이 일치하지 않습니다.")
    return names


def _classroom(app, *, section_stages=None, workbook_stages=None):
    # No credentials, local server config, or shell selection is inherited by the test.
    env = dict(HOME=str(Path.home()), PATH="/usr/bin:/bin:/usr/sbin:/sbin",
               TMPDIR=os.environ.get("TMPDIR", "/tmp"), LANG="en_US.UTF-8")
    if section_stages is not None and workbook_stages is not None:
        raise ValueError("분반 수업과 수업 묶음은 따로 점검하세요.")
    option, expected = "--check", STAGES
    if section_stages is not None:
        option, expected = "--sections-check", list(section_stages)
    if workbook_stages is not None:
        option, expected = "--workbook-check", list(workbook_stages)
    result = subprocess.run([app / LAUNCHER, option], cwd=app.parent, env=env, capture_output=True,
                            stdin=subprocess.DEVNULL, timeout=540, text=True)
    lines = result.stdout.splitlines()
    if result.returncode or lines != expected:
        # Only echo a known failure or the first missing checkpoint. A release
        # can fail after emitting its checkpoint, before the next one starts.
        allowed = {"FAIL-" + code for code in RUNTIME_ERRORS.union(expected)}
        stage = next((s for s in reversed(lines) if s in allowed), "UNKNOWN")
        missing = (stage.removeprefix("FAIL-") if stage != "UNKNOWN" else
                   next((s for i, s in enumerate(expected) if i >= len(lines) or lines[i] != s), None))
        hint = ""
        if missing == "CHECKRESTORE":
            hint = " 임시본 자동 저장과 다시 열기 단계(CHECKRESTORE)를 확인하세요."
        elif workbook_stages is not None and missing in {"PREVIEW", "CHECKDRAFT", "CHECKGRADE", "CHECKRESULTS"}:
            hint = f" 수업 묶음의 {missing} 단계부터 확인하세요."
        elif missing and stage == "UNKNOWN":
            hint = f" {missing} 단계부터 확인하세요."
        raise ValueError(f"서명 후 임시 수업 점검 실패 ({stage}).{hint} 후보 ZIP을 만들지 않습니다.")
    return lines


def _lessons(app, release):
    # Only run the protocols pinned alongside this release's payload.
    regular = _classroom(app)
    sections = (_classroom(app, section_stages=release.section_stages)
                if release.section_stages is not None else None)
    workbook = (_classroom(app, workbook_stages=release.workbook_stages)
                if release.workbook_stages is not None else None)
    if release.quiz_classroom:
        # The launcher checks the bundled ZIP via the IDE API. Separately exercise
        # browser submissions on the exact same signed runtimes before export.
        from scripts.build_bicycle_mac import _quiz_trial
        env = dict(HOME=str(Path.home()), PATH="/usr/bin:/bin:/usr/sbin:/sbin",
                   TMPDIR=os.environ.get("TMPDIR", "/tmp"), LANG="en_US.UTF-8")
        _quiz_trial(app / "Contents/Resources", app.parent, env)
    return regular, sections, workbook


def _pack_and_move(app, work):
    archive = work / "candidate.zip"
    signing._run("/usr/bin/ditto", "-c", "-k", "--keepParent", "--norsrc", app, archive)
    moved = work / "수업 점검"
    moved.mkdir(mode=0o700)
    return archive, extract_candidate(archive, moved)


def _publish(source, output, digest):
    # Link the complete verified file on the destination volume without replacement.
    with TemporaryDirectory(dir=output.parent) as folder:
        copy = Path(folder) / "candidate.zip"
        shutil.copyfile(source, copy)
        copy.chmod(0o600)
        if fingerprint(copy) != digest:
            raise ValueError("출력 전 서명 ZIP 검증값이 변경됐습니다.")
        os.link(copy, output)


def _exercise_node(original, sealed, work, release):
    """Test the restricted Node in a separate test-only copy of the original classroom.

    Ad hoc signatures have no team ID. A hardened Python interpreter cannot load
    the ad hoc extension modules. Do not disable library validation to force a pass.
    """
    from scripts import bicycle_mac_records as records
    scratch = work / "로컬 실습"
    scratch.mkdir(mode=0o700)
    lesson = extract_candidate(original, scratch)
    _original(lesson, release)
    shutil.copyfile(sealed / NODE, lesson / NODE)
    records.refresh(lesson)
    signing.sign_native(lesson, IDENTIFIER, None)
    payload.audit(lesson)
    signing.verify_native(lesson / NODE, lesson / NODE, NODE, None, _identifier(NODE), signing.JIT)
    result = _lessons(lesson, release)
    payload.audit(lesson)
    signing._run(signing.CODESIGN, "--verify", "--deep", "--strict", lesson)
    return result


def build(source, *, rehearsal, team=None, identity=None, output=None):
    if rehearsal:
        if any(field is not None for field in (team, identity, output)):
            raise ValueError("리허설에는 인증서와 출력 경로를 지정하지 마세요.")
    else:
        if output is None or output.suffix != ".zip" or os.path.lexists(output) or not output.parent.is_dir():
            raise ValueError("비어 있는 새 출력 ZIP 경로가 필요합니다.")
        signing._identity(team, identity)
    _host()
    with TemporaryDirectory() as folder:
        work = Path(folder).resolve()
        original, release = _pinned_copy(source.parent.resolve(strict=True) / source.name, work)
        scratch = work / "staged"
        scratch.mkdir(mode=0o700)
        app = extract_candidate(original, scratch)
        names = _original(app, release)
        signing._run(signing.CODESIGN, "--verify", "--strict", "--deep", app)
        _seal(app, names, identity, work / "runtime.plist")
        archive, moved = _pack_and_move(app, work)
        before = fingerprint(archive)
        report = _inspect(moved, None) if rehearsal else verify_signed(moved, team)
        if report.get("source_sha256") != release.archive:
            raise ValueError("서명 전후 앱 버전이 다릅니다.")
        if rehearsal:
            stages, sections, workbook = _exercise_node(original, moved, work, release)
            return dict(report, rehearsal=True, node_rehearsal_stages=stages, node_section_stages=sections,
                        node_workbook_stages=workbook, node_quiz_browser_checked=release.quiz_classroom,
                        full_signed_classroom=False,
                        exported=False, submitted=False)
        stages, sections, workbook = _lessons(moved, release)
        if verify_signed(moved, team) != report or fingerprint(archive) != before:
            raise ValueError("실행 후 서명 또는 구성품 검증값이 변경됐습니다.")
        _publish(archive, output, before)
        return dict(report, rehearsal=False, full_signed_classroom=True, classroom_stages=stages, section_stages=sections,
                    workbook_stages=workbook, quiz_browser_checked=release.quiz_classroom,
                    exported=True, sha256=before, submitted=False, notarized=False)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("preflight", "rehearse", "sign"):
        command = actions.add_parser(action, allow_abbrev=False)
        command.add_argument("--archive", type=Path, required=True)
        if action == "sign":
            command.add_argument("--team-id", required=True)
            command.add_argument("--identity", required=True, help="Developer ID Application certificate fingerprint")
            command.add_argument("--output", required=True, type=Path)
    args = parser.parse_args(argv)
    try:
        if args.action == "preflight":
            report = preflight(args.archive)
            print(json.dumps(report, ensure_ascii=False, sort_keys=True))
            return 0 if report["local_prerequisites_found"] else 1
        report = build(args.archive, rehearsal=args.action == "rehearse", team=getattr(args, "team_id", None),
                       identity=getattr(args, "identity", None), output=getattr(args, "output", None))
    except (OSError, ValueError, BadZipFile, subprocess.SubprocessError) as exc:
        parser.error(str(exc))
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    sys.exit(main())
