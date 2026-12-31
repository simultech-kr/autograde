"""Autograde Python 기관 평가판 · 프로그램 갱신 및 직전 설치본 복귀."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory, gettempdir
from zipfile import BadZipFile, ZipFile

from operator_checks import checked, installed, check_route, result_line, verify_result
from prepare import prepare, verified_server
from progress_release import ARCHIVES, COMMITS, INSTALLERS

TOOLS = {}


def stage(installer, edition, work):
    # Hash and unpack the same bytes. Neither the ZIP's entry point nor the
    # installed application is imported by this process.
    raw = checked(installer, INSTALLERS[edition, 2], 34 << 20)
    files = verified_server(BytesIO(raw), edition, ARCHIVES[edition])
    source = prepare(files, work / "kit").parent / "source"
    # Run the installer from a private copy, never edit the candidate tree.
    support = work / "maintenance/scripts"
    engine = support / "deploy"
    engine.mkdir(parents=True)
    for name in ("deploy.py", "deployment_config.py", "installation_profile.py", "supervisor.py", "upgrade_schema.py"):
        (engine / name).write_bytes(files["source/scripts/deploy/" + name])
    (support / "next_semver_rebuild.py").write_bytes(files["source/scripts/next_semver_rebuild.py"])
    with ZipFile(sys.argv[0]) as bundle:
        for name, pin in TOOLS.items():
            data = bundle.read("engine/" + name)
            if sha256(data).hexdigest() != pin:
                raise ValueError("갱신 도구가 변경됐습니다. 원본 파일을 다시 확인하세요.")
            (engine / name).write_bytes(data)
    return engine / "deploy.py", source


def run(args):
    if (sys.version_info[:2] != (3, 12) or sqlite3.sqlite_version_info < (3, 37)
            or os.name != "posix" or not os.geteuid() or not sys.flags.isolated or not sys.flags.no_site):
        raise ValueError("설치 소유자 계정에서 Python 3.12 -ISB와 SQLite 3.37 이상을 사용하세요.")
    root = args.root
    temp = Path(gettempdir()).resolve(strict=True)
    if (not root.is_absolute() or root.resolve(strict=True) != root or root.stat().st_uid != os.getuid()
            or temp.is_relative_to(root) or Path(sys.argv[0]).resolve().is_relative_to(root)
            or Path(sys.executable).absolute().is_relative_to(root) or args.installer.absolute().is_relative_to(root)):
        raise ValueError("설치 폴더의 실제 절대 경로를 확인하세요. Python, 갱신 도구, 설치 ZIP과 임시 폴더는 외부에 두세요.")
    edition, before = installed(root, args.action)
    extra = []
    if args.backup is not None or args.backup_sha256 is not None:
        if (args.action not in ("upgrade", "rollback") or not args.backup
                or not re.fullmatch("[a-fA-F0-9]{64}", args.backup_sha256 or "")):
            raise ValueError("upgrade 또는 rollback에 --backup과 --backup-sha256을 함께 지정하세요.")
        backup = args.backup.absolute()
        if backup.is_relative_to(root) or backup.resolve(strict=True) != backup or not backup.is_file():
            raise ValueError("설치 폴더 밖에 저장한 최신 백업의 실제 경로를 확인하세요.")
        extra = ["--backup", backup, "--backup-sha256", args.backup_sha256]
    check_route(before, 2, args.action, bool(extra))
    with TemporaryDirectory(dir=temp) as work:
        tool, source = stage(args.installer.absolute(), edition, Path(work))
        cmd = [sys.executable, "-ESB", tool, args.action, "--profile", root / "deployment.json",
               "--source-root", source, *extra]
        reply = result_line(subprocess.run(cmd, cwd=work, capture_output=True))
    if not reply["ok"]:
        return reply
    result = reply["result"]
    after_edition, after = installed(root, "upgrade-plan")
    if edition != after_edition:
        raise ValueError("설치판이 변경되었습니다. 서버를 중지하고 설치 기록을 점검하세요.")
    verify_result(args.action, result, before, after)
    result.update(edition=edition, inspected_version=COMMITS[before][:12], production_approved=False)
    if result.get("status") in ("upgraded", "rolled-back", "previous-restored", "switch-completed"):
        result["next_steps"] = [
            "서버를 중지한 채 현재 설치판에서 새 백업과 복원 연습을 완료하세요.",
            "시험망에서 교수자와 학생으로 접속해 기존 제출물과 최신 점수, 이전 최고점을 대조하세요.",
        ]
    return reply


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--root", type=Path, required=True, help="기존 설치 폴더의 절대 경로")
    parser.add_argument("--installer", type=Path, required=True, help="같은 판의 98d4db2c0858 설치 ZIP")
    parser.add_argument("action", choices=("upgrade-plan", "upgrade", "rollback-plan", "rollback", "recover-upgrade"),
                        nargs="?", default="upgrade-plan")
    parser.add_argument("--backup", type=Path)
    parser.add_argument("--backup-sha256")
    try:
        reply = run(parser.parse_args())
    except (OSError, ValueError, TypeError, KeyError, RecursionError, RuntimeError, tarfile.TarError, BadZipFile) as exc:
        message = str(exc) if type(exc) is ValueError else "설치 경로, 권한, 압축 파일과 전환 기록을 확인하세요."
        reply = {"ok": False, "message": message}
    print(json.dumps(reply, ensure_ascii=False), file=sys.stdout if reply["ok"] else sys.stderr)
    return 0 if reply["ok"] else 1


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
