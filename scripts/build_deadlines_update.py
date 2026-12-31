"""Package the reviewed 3405e7cc80d5 → 3d1ca87cd4ba offline migration."""
from argparse import ArgumentParser
import ast
from io import BytesIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_operations_history_update as previous
from scripts.build_readiness_update import _archive, _engine_pins, digest
from scripts.build_web_maintenance import replace_once
from scripts.institution_receiving.receive import _publish, _write
from scripts.portal_update import deadlines_release as release
from scripts.qa_files import _cli_path, _read, _require

LABEL = release.COMMITS[2][:12]
NAME = "Autograde-Update-" + LABEL + ".pyz"
FOLDER = "Autograde-Portal-Maintenance-" + LABEL
PIN = "913257b525d742f64c3808f584e9bd81b3338cc5c0ca8d20bc6cffbdbd7bb6e6"
ERROR = "학생별 마감판의 전환 도구와 입력 파일을 대조하세요."


def _source(name):
    return _read(ROOT / "scripts/portal_update" / ("deadlines_" + name + ".py"), 32768).decode()


def _take(text, names):
    """Select whole functions (including decorators) from the sealed, tested engine."""
    lines = text.splitlines(keepends=True)
    parts = {}
    for node in ast.parse(text).body:
        if isinstance(node, ast.FunctionDef):
            start = min(x.lineno for x in [node, *node.decorator_list])
            parts[node.name] = "".join(lines[start - 1:node.end_lineno])
        if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name):
            parts[node.targets[0].id] = "".join(lines[node.lineno - 1:node.end_lineno])
    return "\n\n".join(parts[name] for name in names.split()) + "\n\n"


def _engine(text):
    # Do not inherit the schema-28 rollback path or its policy.
    shared = text[:text.index("from upgrade_compatibility import")] + (
        "from upgrade_compatibility import _fingerprint as _manifest_digest, _server as _wheel_payload\n\n")
    shared += _take(text, """PARTS RECORD JOURNAL BACKUP_ERROR _folder _regular _read _slot _hash
        _fingerprint _lock _maintenance _offline_state _verify_backup _verify_installed_package _release
        _GUIDANCE_DDL _verify_guidance_ddl _check_migration_source _rehearse_migration
        _sync _publish _move _id _recover _CHECK_NEXT _check_next _runtime_check""")
    shared = replace_once(shared, "from_schema=27, to_schema=28", "from_schema=28, to_schema=29")
    shared = replace_once(shared, "스키마 27 이력", "스키마 28 이력")
    shared = replace_once(shared, "*, schema=27", "*, schema")
    # A failed switch must never place the old binary over an already migrated DB.
    shared = replace_once(shared, "        if active != prior and active != {",
                          "        _check_migration_source(root, schema=28)\n        if active != prior and active != {")
    return shared + _source("engine")


def _policy(text):
    common = text[text.index("import json"):text.index("# Generated from")]
    common += "".join(f"{name} = {getattr(release, name)!r}\n"
                      for name in ("TRANSITION", "RELEASES", "PAYLOADS", "EXAMPLES"))
    common += "tree._EXAMPLES.update(EXAMPLES)\n\n" + _take(text, "_review")
    common = replace_once(common, "e0d6c0c18db4 또는 3405e7cc80d5", "3405e7cc80d5 또는 3d1ca87cd4ba")
    common = replace_once(common, "    return pair, manifest, digest", """
    for name in ("autograde/student_deadlines.py", "autograde/instructor_student_deadlines.py"):
        if (name in payload) != (pair[1] == 2):
            raise ValueError("설치판의 학생별 마감 기능을 확인하세요.")
    return pair, manifest, digest""")
    return common + _source("compatibility")


def _build():
    _require(previous.release.COMMITS[2] == release.COMMITS[1] and release.REVERSE is None, ERROR)
    for pin, (edition, version) in previous.release.RELEASES.items():
        if version == 2:
            _require(release.RELEASES[pin] == (edition, 1) and all(
                getattr(previous.release, key)[edition, 2] == getattr(release, key)[edition, 1]
                for key in ("PAYLOADS", "EXAMPLES", "INSTALLERS")), ERROR)
    with ZipFile(BytesIO(previous.package())) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    pins = _engine_pins(files)
    files["progress_release.py"] = _source("release").encode()
    files["engine/upgrade_release.py"] = _engine(files["engine/upgrade_release.py"].decode()).encode()
    files["engine/upgrade_web.py"] = _policy(files["engine/upgrade_web.py"].decode()).encode()
    checks = files["operator_checks.py"].decode()
    checks = checks[:checks.index('"""Pure routing')] + _source("commands") + "\n" + _take(checks, "result_line")
    files["operator_checks.py"] = checks.replace("e0d6c0c18db4 또는 3405e7cc80d5", "3405e7cc80d5 또는 " + LABEL).encode()
    main = files["__main__.py"].decode()
    main = replace_once(main, f"TOOLS = {pins!r}", f"TOOLS = {_engine_pins(files)!r}")
    main = main[:main.index('    if result.get("status")')] + '    return reply\n\n\n' + main[main.index("def main():"):]
    main = main.replace("프로그램 갱신 및 직전 설치본 복귀", "학생별 마감판 갱신 및 중단 복구")
    main = main.replace('"rollback-plan", "rollback", ', '').replace('args.action not in ("upgrade", "rollback")',
                                                                   'args.action != "upgrade"')
    files["__main__.py"] = main.replace("upgrade 또는 rollback에", "upgrade에").replace("3405e7cc80d5", LABEL).encode()
    errors = files["assisted_diagnostics.py"].decode().replace("3405e7cc80d5", LABEL)
    errors = errors.replace("upgrade 또는 rollback에", "upgrade에").replace('"rollback-plan", "rollback", ', '')
    errors = replace_once(errors, "CATALOG = {", """CATALOG = {
    "UPD-SCHEMA": ("migration", "스키마 28의 상태 또는 복제본 이전을 확인하지 못했습니다.",
        "기존 백업을 보관하세요. 서버와 쓰기 작업을 중지하고 DB 상태, 최신 백업, 명단 초기화 기록과 여유 공간을 확인하세요. 명단을 다시 가져오지 마세요."),""")
    errors = replace_once(errors, "    if message in PENDING:", """    if message.startswith((
            "schema_rehearsal_failed", "schema_source_unverified", "roster_initialization_missing")):
        return "UPD-SCHEMA", None
    if message in PENDING:""")
    files["assisted_diagnostics.py"] = errors.encode()
    return _archive(files, python=True)


def package():
    raw = _build()
    _require(digest(raw) == PIN, ERROR)
    return raw


def files():
    from scripts.portal_update.deadlines_guide import page
    data = {NAME: package(), **{name: page(mac=name == "Mac.html", pin=PIN, release=release)
                                for name in ("Mac.html", "START.html")}}
    data["SHA256SUMS"] = "".join(f"{digest(raw)}  {name}\n" for name, raw in sorted(data.items())).encode()
    return data


def build(output, *, check=False):
    _require(output.is_absolute() and output.name == FOLDER and ".." not in output.parts
             and output.parent.resolve(strict=True) == output.parent, ERROR)
    data = files()
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".deadlines-") as temp:
            stage = Path(temp) / FOLDER
            stage.mkdir(mode=0o700)
            for name, raw in data.items():
                _write(stage / name, raw)
            previous._verify(stage, data)
            _publish(stage, output)
    previous._verify(output, data)


def pack(output, *, check=False):
    build(output, check=True)
    dest = output.with_suffix(".zip")
    raw = _archive({FOLDER + "/" + name: body for name, body in files().items()})
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".deadlines-") as temp:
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
