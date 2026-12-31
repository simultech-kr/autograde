"""Complete a tested Mac classroom staging folder without copying its application ZIP."""
import argparse
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.delivery_signature.verify import _require
from scripts.ide.build_macos_seat import APP, COMPACT, DEFAULT, EXTENSIONS, Extension, PATCH, VERSION
from scripts.ide.check_macos_progress import (
    BUILTIN,
    MAC,
    MAC_LIST,
    MAC_PIN,
    _compare,
    _contents,
)
from scripts.ide.package_macos_seat import (
    PROGRESS_VERSION,
    TOOLS,
    ZIP,
    _digest,
    _guide,
    _report,
)
from scripts.ide.seat_receipts import match, verify_captures
from scripts.qa_files import _cli_path, _read

PORTALS = {
    "standard": "b7f164e80a69014a61b347dd65bf4047dd560309f67b1a456f24d7c8e22fb5e2",
    "google": "2fa957cf32cbde8f1be21e648d15814b27bb73f027757eb7980c1cb91a4e7b58",
}
COMMIT = "f4ae05bfd427eeef722bf56fd221c8a52adb49fa"
FAIL = "두 설치판의 좌석 시험, 점수 기록, 빌드 지문과 자동 정리 결과를 확인하세요."


def guide(*, extension=DEFAULT):
    _require(isinstance(extension, Extension), FAIL)
    html = _guide(PROGRESS_VERSION).decode()
    edits = {
        PROGRESS_VERSION: extension.version,
        "Mac에서는 창을 닫아도 앱이 계속 실행될 수 있습니다.":
            '</p><p class="note"><b>마지막 창을 닫으면</b> 이 Mac의 임시 실습 폴더와 강의자료, IDE 로그인 정보가 '
            '정리됩니다. 저장 여부가 확실하지 않으면 <b>취소</b>를 선택하고 서버 저장부터 확인하세요. '
            '창이 여러 개라면 하나만 닫아서는 실습이 끝나지 않습니다.</p>'
            '<p>실습 종료를 확인하고 자리를 넘겨주세요. 오류가 뜨면 다음 학생이 로그인하기 전에 담당자에게 알려주세요.',
        "<b>작업 서버 저장 확인</b>": "<b>서버 저장 확인됨</b>",
        "전송 중 연결이 끊겼다면 다시 제출하기 전에": "전송 중 연결이 끊겼다면 창을 열어 두세요. 다시 제출하기 전에",
        "직전 요청이 접수됐는지 확인하세요.":
            '직전 요청이 접수됐는지 확인하세요. 같은 답안이 이미 접수됐다는 안내가 뜨면 '
            '<b>기존 접수 확인</b>으로 결과를 볼 수 있습니다. '
            '<b>같은 답안 새로 제출</b>은 제출 횟수를 늘릴 수 있습니다.',
        "저장 시각과 버전을 확인하세요.": "저장 시각과 버전을 확인하세요. 저장본은 새 폴더에서 열립니다. "
                                   "마지막으로 서버 저장이 확인된 이후의 수정은 복구되지 않을 수 있습니다.",
    }
    if extension is Extension.RECOVERY:
        edits["직전 요청이 접수됐는지 확인하세요."] = (
            '직전 요청이 접수됐는지 확인하세요.</p>'
            '<h3>채점이 중단됐다면</h3>'
            '<p><b>채점 중단 · 접수 유지</b>가 보이면 기존 접수번호를 교수자에게 알려 주세요. '
            '채점이 재개되면 학습 홈의 <b>이번 제출 결과 확인</b>을 누르고 접수번호가 같은지 확인하세요. '
            '결과 창에 <b>결과 다시 확인</b>이 보이면 해당 창에서도 조회할 수 있습니다.</p>'
            '<p>제출 확인창이 열려 있다면 <b>기존 접수 확인</b>을 선택하세요. '
            '웹에서 제출한 답안도 다시 보내지 않고 조회할 수 있습니다.</p>'
            '<p>웹과 IDE의 파일 묶음은 같은 코드도 다를 수 있습니다. 파일이 같으면 <b>같은 답안 새로 제출</b>, '
            '다르거나 일치 여부를 확인할 수 없으면 <b>현재 답안 새로 제출</b>이 표시됩니다. '
            '두 버튼 모두 새 접수번호가 필요할 때만 사용하세요.</p>'
            '<p>서버가 다시 시작돼 로그인이 풀렸다면 학생 포털에 다시 로그인한 뒤 해당 수업의 <b>내 점수</b>를 여세요.')
    for old, new in edits.items():
        _require(html.count(old) == 1, "Mac 실습 안내 원본을 확인하세요.")
        html = html.replace(old, new)
    return html.replace("로그아웃하세요. </p>", "로그아웃하세요.</p>").encode()


def _proof(folder, *, extension=DEFAULT):
    record = _report(folder / "summary.json")
    match(record, {"passed": True, "production_approved": False, "synthetic": True, "extension": extension.version})
    _require(type(record.get("scratch_removed")) is bool and "busy_scratch" not in record, FAIL)
    original = _report(folder / "verified.json")
    retained = record.get("retained_empty_directories")
    if record["scratch_removed"]:
        expected = dict(original, scratch_removed=True)
    else:
        _require(type(retained) is int and retained in (4, 7) and
                 (retained == 4 or record.get("replacement_restore") is True), FAIL)
        expected = dict(original, scratch_removed=False, retained_empty_directories=retained)
    _require(json.dumps(record, sort_keys=True) == json.dumps(expected, sort_keys=True), FAIL)
    return record


def verify(build, trials, pin, *, extension=DEFAULT):
    _require(isinstance(extension, Extension), FAIL)
    match(build, {"passed": True, "scratch_removed": True, "production_approved": False, "signing": "ad-hoc",
                      "extension": extension.version, "archive_sha256": pin, "base_sha256": MAC_PIN, "vsix_sha256": extension.pin,
                      "editor_privacy": COMPACT, "runtime_files": 245})
    match(build.get("updated_files"), PATCH)
    cdhash = build.get("mac_cdhash")
    _require(type(cdhash) is str and re.fullmatch("[0-9a-f]{64}", cdhash), FAIL)
    common = {"mac_cdhash": cdhash, "mac_ide_sha256": pin}
    match(_proof(trials / "shared", extension=extension), dict(**common, python_probe=True, extractions=1,
                                         matched_runtime_files=245, vsix_sha256=extension.pin, scratch_removed=True))
    expected = [["A", 60, None], ["A", 100, 60], ["A", 60, 100], ["B", 100, None], ["A", 100, 100]]
    for edition, server in PORTALS.items():
        record = _proof(trials / edition, extension=extension)
        match(record, dict(**common, archive_sha256=server, source_commit=COMMIT, platform="macos",
                           operator_zip=edition, students=2, empty_after_exit=4, starter_checks=4,
                           clean_exits=3, interrupted_exits=1, terminal_checks=2, unique_receipts=5,
                           saved_dirty_editor=True, replacement_restore=True, no_duplicate_save=True,
                           recovery_checks=2, deferred_restore=True, tools_after_refresh=True, clean_login_forms=4,
                           isolated_seat_roots=2, cancelled_window_closes=2, confirmed_window_closes=2, save_after_cancel=True,
                           guarded_receipts=5, reopened_scores=[[60, 100], [60, 100]]))
        scores = record["scores"]
        actual = [[row[k] for k in ("seat", "score", "previous_best")] for row in scores]
        _require(json.dumps(actual) == json.dumps(expected), FAIL)
        verify_captures(trials / edition, record)
    return cdhash


def compare_editor(original, candidate):
    """Validate the changed app even if a compiler footer changes in a later build."""
    base = APP + "Contents/Resources/editor/app/out/"
    marker = b"\n//# sourceMappingURL=data:application/json;base64,"
    files = removed = saved = 0
    with ZipFile(original) as before, ZipFile(candidate) as after:
        def entries(archive):
            names = [n for n in archive.namelist() if n.startswith(base) and n.endswith(".js")]
            _require(names and len(names) == len(set(names)), FAIL)
            return set(names)

        paths = entries(before)
        _require(paths == entries(after) and all(APP + name in paths for name in PATCH), FAIL)
        for name in paths:
            old, new = before.read(name), after.read(name)
            code, sep, tail = old.rpartition(marker)
            _require(marker not in new, FAIL)
            if sep:
                removed += 1
                saved += len(sep) + len(tail) - 1
            member = name.removeprefix(APP)
            if member in PATCH:
                _require(hashlib.sha256(new).hexdigest() == PATCH[member], FAIL)
            else:
                _require(new == (code + b"\n" if sep else old), FAIL)
            files += 1
    _require(removed == COMPACT["removedInlineMaps"] and saved == COMPACT["removedMapBytes"], FAIL)
    return {"modules": files, "changed_code": len(PATCH), "removed_maps": removed, "removed_bytes": saved}


def checked_probes(base_kit, source):
    """Ship only the same three reviewed preflight files used for both releases."""
    manifest = _read(base_kit / "SHA256SUMS", 4096)
    _require(hashlib.sha256(manifest).hexdigest() == MAC_LIST, FAIL)
    files = {}
    for name in TOOLS:
        data = _read(source / name, 1 << 20)
        key = f"mac-check/{name}"
        line = f"{hashlib.sha256(data).hexdigest()}  {key}".encode("ascii")
        _require(line in manifest.splitlines(), FAIL)
        files[key] = data
    return files


def write_extras(folder, files):
    """Resume an interrupted handoff only for complete, byte-identical files."""
    checks = folder / "mac-check"
    if os.path.lexists(checks):
        _require(checks.is_dir() and not checks.is_symlink()
                 and all("mac-check/" + p.name in files for p in checks.iterdir()), FAIL)
    else:
        checks.mkdir(mode=0o700)
    for name, data in files.items():
        path = folder / name
        if os.path.lexists(path):
            _require(_read(path, 1 << 20) == data and
                     (not name.endswith(".command") or os.access(path, os.X_OK)), FAIL)
    for name, data in files.items():
        path = folder / name
        if not os.path.lexists(path):
            with path.open("xb") as fp:
                fp.write(data)
                if name.endswith(".command"):
                    os.fchmod(fp.fileno(), 0o700)
                fp.flush()
                os.fsync(fp.fileno())


def finish(folder, trials, media, *, extension=DEFAULT):
    _require(folder.resolve(strict=True) == folder and folder.is_dir()
             and {ZIP, "mac-build.json"} <= {p.name for p in folder.iterdir()}
             <= {ZIP, "mac-build.json", "mac-check", "START.html"},
             "빌드 직후의 전용 폴더만 지정하세요. 기존 배포 폴더는 변경하지 않습니다.")
    build = folder / "mac-build.json"
    pins = {ZIP: _digest(folder / ZIP), build.name: _digest(build)}
    cdhash = verify(_report(build), trials, pins[ZIP], extension=extension)
    original, vsix = media / MAC / ZIP, media / extension.file
    _require(_digest(original) == MAC_PIN and _digest(vsix) == extension.pin, FAIL)
    comparison = compare_editor(original, folder / ZIP)
    _compare(_contents(folder / ZIP, BUILTIN, version=extension.version),
             _contents(vsix, "extension/", version=extension.version))
    files = checked_probes(media / MAC, Path(__file__).parent)
    files["mac-check/ad-hoc-demo.cdhash"] = (cdhash + "\n").encode("ascii")
    files["START.html"] = guide(extension=extension)
    write_extras(folder, files)
    pins.update({name: hashlib.sha256(data).hexdigest() for name, data in files.items()})
    _require(all(_digest(folder / name) == digest for name, digest in pins.items()), FAIL)
    with (folder / "SHA256SUMS").open("x", encoding="ascii") as manifest:
        for name, digest in sorted(pins.items()):
            manifest.write(f"{digest}  {name}\n")
    return {"extension": extension.version, "archive_sha256": pins[ZIP], "production_approved": False, "editor": comparison,
                "checksums_sha256": _digest(folder / "SHA256SUMS")}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", required=True, type=_cli_path)
    parser.add_argument("--trials", required=True, type=_cli_path)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--extension", choices=EXTENSIONS, default=VERSION)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(finish(args.build, args.trials, args.media, extension=EXTENSIONS[args.extension]), sort_keys=True))
    except (ValueError, OSError, TypeError, KeyError) as error:
        parser.exit(1, f"Mac 전달본 생성 중단 · {error}\n")
