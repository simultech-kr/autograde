"""Package the reviewed 3d1ca87cd4ba ↔ 7e38d1d20d87 offline updates."""
from argparse import ArgumentParser
from io import BytesIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_deadlines_update as previous, build_operations_history_update as history
from scripts.build_deadlines_update import _take
from scripts.build_readiness_update import _archive, _engine_pins, digest
from scripts.build_web_maintenance import replace_once
from scripts.institution_receiving.receive import _publish, _write
from scripts.portal_update import classwork_release as release
from scripts.qa_files import _cli_path, _read, _require

LABEL = release.COMMITS[2][:12]
NAME = "Autograde-Update-" + LABEL + ".pyz"
FOLDER = "Autograde-Portal-Maintenance-" + LABEL
PIN = "9e7e9a89113b6f818ad0127eedf4beccf7bf193ad143460a403a2b31eb091122"
ERROR = "수업 갱신판의 전환 도구와 입력 파일을 대조하세요."


def _source(name):
    return _read(ROOT / "scripts/portal_update" / ("classwork_" + name + ".py"), 32768).decode()


def _engine(text):
    shared = text[:text.index("from upgrade_compatibility import")] + (
        "from upgrade_compatibility import _fingerprint as _manifest_digest, _server as _wheel_payload\n\n")
    shared += _take(text, """PARTS RECORD JOURNAL BACKUP_ERROR _folder _regular _read _slot _hash
        _fingerprint _lock _maintenance _offline_state _verify_backup _verify_installed_package _release
        _GUIDANCE_DDL _verify_guidance_ddl _sync _publish _move _id verify_pending verify_backup_names
        _recover _CHECK_NEXT _check_next _runtime_check switch""")
    shared = replace_once(shared, "    active = _read(root / RECORD)",
                          "    active = _recovery_record(root, outgoing, log, prior, expected_source)")
    return shared + _source("engine")


def _policy(text):
    common = text[text.index("import json"):text.index("# Generated from")]
    common += "".join(f"{name} = {getattr(release, name)!r}\n"
                      for name in ("TRANSITION", "REVERSE", "RELEASES", "PAYLOADS", "EXAMPLES"))
    common += "tree._EXAMPLES.update(EXAMPLES)\n\n" + _take(text, "_review")
    common = replace_once(common, "e0d6c0c18db4 또는 3405e7cc80d5", "3d1ca87cd4ba 또는 " + LABEL)
    return common + _source("compatibility")


def _build():
    start = release.COMMITS[1][:12]
    _require(previous.release.COMMITS[2] == release.COMMITS[1]
             and release.TRANSITION == f"classwork-{start}-{LABEL}"
             and release.REVERSE == f"classwork-{LABEL}-{start}", ERROR)
    for pin, (edition, version) in previous.release.RELEASES.items():
        if version == 2:
            _require(release.RELEASES[pin] == (edition, 1) and all(
                getattr(previous.release, key)[edition, 2] == getattr(release, key)[edition, 1]
                for key in ("PAYLOADS", "EXAMPLES", "INSTALLERS")), ERROR)
    # The last migration kit is one-way. Reuse the sealed bidirectional engine,
    # with the prior kit verifying the source release and shared components.
    with ZipFile(BytesIO(history.package())) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    with ZipFile(BytesIO(previous.package())) as prior:
        for name in ("upgrade_backup", "upgrade_compatibility", "upgrade_tree"):
            path = f"engine/{name}.py"
            _require(files[path] == prior.read(path), ERROR)
    pins = _engine_pins(files)
    files["progress_release.py"] = _source("release").encode()
    files["engine/upgrade_release.py"] = _engine(files["engine/upgrade_release.py"].decode()).encode()
    files["engine/upgrade_web.py"] = _policy(files["engine/upgrade_web.py"].decode()).encode()
    checks = files["operator_checks.py"].decode()
    checks = checks[:checks.index('"""Pure routing')] + _source("commands") + "\n" + _take(checks, "result_line")
    files["operator_checks.py"] = checks.replace("e0d6c0c18db4 또는 3405e7cc80d5", "3d1ca87cd4ba 또는 " + LABEL).encode()
    main = files["__main__.py"].decode()
    main = replace_once(main, f"TOOLS = {pins!r}", f"TOOLS = {_engine_pins(files)!r}")
    main = main[:main.index('    if result.get("status")')] + '    return reply\n\n\n' + main[main.index("def main():"):]
    files["__main__.py"] = main.replace("3405e7cc80d5", LABEL).encode()
    errors = files["assisted_diagnostics.py"].decode().replace("3405e7cc80d5", LABEL)
    errors = errors.replace("e0d6c0c18db4", release.COMMITS[1][:12])
    errors = replace_once(errors, "CATALOG = {", """CATALOG = {
    "UPD-SCHEMA": ("migration", "스키마 29와 명단 초기화 상태를 확인하지 못했습니다.",
        "기존 백업을 보관하세요. 서버와 쓰기 작업을 중지하고 DB 상태, 최신 백업, 명단 초기화 기록과 여유 공간을 확인하세요. 명단을 다시 가져오지 마세요."),
    "UPD-SLOT": ("rollback", "이번 도구로 갱신한 직전 설치본을 확인할 수 없습니다.",
        "복귀를 중단하세요. 설치 기록과 보관한 프로그램을 대조하세요. 스키마 28의 프로그램은 실행할 수 없습니다."),""")
    errors = replace_once(errors, "    if message in PENDING:", """    if message.startswith((
            "설치 기록에서 이번 전환과", "이 도구로 갱신한 직전", "보관한 이전 버전의 실행 파일")):
        return "UPD-SLOT", None
    if message.startswith(("backup_mismatch · report_history_mismatch · ",
                           "backup_mismatch · assignment_history_mismatch · ")):
        return "UPD-BACKUP-STALE", None
    if message.startswith((
            "schema_source_unverified", "roster_initialization_missing")):
        return "UPD-SCHEMA", None
    if message in PENDING:""")
    files["assisted_diagnostics.py"] = errors.encode()
    return _archive(files, python=True)


def package():
    raw = _build()
    _require(digest(raw) == PIN, ERROR)
    return raw


def files():
    from scripts.portal_update.classwork_guide import page
    data = {NAME: package(), **{name: page(mac=name == "Mac.html", pin=PIN, release=release)
                                for name in ("Mac.html", "START.html")}}
    data["SHA256SUMS"] = "".join(f"{digest(raw)}  {name}\n" for name, raw in sorted(data.items())).encode()
    return data


def build(output, *, check=False):
    _require(output.is_absolute() and output.name == FOLDER and ".." not in output.parts
             and output.parent.resolve(strict=True) == output.parent, ERROR)
    data = files()
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".classwork-") as temp:
            stage = Path(temp) / FOLDER
            stage.mkdir(mode=0o700)
            for name, raw in data.items():
                _write(stage / name, raw)
            history._verify(stage, data)
            _publish(stage, output)
    history._verify(output, data)


def pack(output, *, check=False):
    build(output, check=True)
    dest = output.with_suffix(".zip")
    raw = _archive({FOLDER + "/" + name: body for name, body in files().items()})
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".classwork-") as temp:
            stage = Path(temp) / dest.name
            _write(stage, raw)
            _require(_read(stage, len(raw)) == raw, ERROR)
            _publish(stage, dest)
    _require(_read(dest, len(raw)) == raw, ERROR)
    return digest(raw), dest.name


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--pack", action="store_true")
    args = cli.parse_args()
    try:
        if args.pack:
            print(*pack(args.output, check=args.check), sep="  ")
        else:
            build(args.output, check=args.check)
    except (OSError, ValueError) as exc:
        cli.error(str(exc))
    print(PIN, NAME, sep="  ")
