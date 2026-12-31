"""Build the offline, same-edition school to operations updater for schema 29."""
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

from scripts import build_classwork_update as base
from scripts.build_readiness_update import _archive, _engine_pins, digest
from scripts.build_web_maintenance import replace_once
from scripts.institution_receiving.receive import _publish, _write
from scripts.portal_update import interruptions_release as release
from scripts.qa_files import _cli_path, _read, _require

LABEL = release.COMMITS[2][:12]
NAME = "Autograde-Update-" + LABEL + ".pyz"
FOLDER = "Autograde-Portal-Maintenance-" + LABEL
PIN = "4ee65105d6487c44cc507dfcc25ae76e7be88610eed7b0978edce823bee140e7"
ERROR = "학교판과 운영 점검판의 원본, 전환 도구와 지문을 대조하세요."


def _source(name):
    return _read(ROOT / "scripts/portal_update" / ("interruptions_" + name + ".py"), 32768)


def _grading(text):
    text = replace_once(text, "    snapshot = _verify_backup(root, args, current)",
                        "    snapshot = _verify_backup(root, args, current)\n"
                        "    grading = _grading_at_switch(root)")
    text = replace_once(text, "        evidence = dict(reviewed_transition=transition,",
                        "        if _grading_at_switch(root) != grading:\n"
                        "            raise ValueError(BACKUP_ERROR)\n"
                        "        evidence = dict(reviewed_transition=transition,")
    text = replace_once(text, "backup_checks=2, started=False,",
                        "backup_checks=2, grading_at_switch=grading, started=False,")
    return text.encode() + b"\n\n" + _source("grading")


def _commands(text):
    text = replace_once(text, "        check = result.get('schema_verification')", """        counts = result.get('grading_at_switch')
        if (type(counts) is not dict or set(counts) != {'waiting','running','interrupted','other_failures'}
                or any(type(v) is not int or not 0 <= v < 2**63 for v in counts.values())
                or sum(counts.values()) >= 2**63):
            raise ValueError(error)
        check = result.get('schema_verification')""")
    return replace_once(text, "    result['next_steps'] = steps", """    if status in ('upgraded', 'rolled-back') and any(counts.values()):
        steps.append('전환 시점의 대기·진행·중단·기타 실패 건수를 확인하세요. 수업 재개 전 점검기 2판으로 접수별 상태를 대조하세요.')
    result['next_steps'] = steps""").encode()


def _build():
    # Reuse only the already fingerprinted switch engine. Both releases have
    # the same DDL. The intermediate build is NOT an allowed source or target.
    start = release.COMMITS[1][:12]
    _require(base.release.COMMITS[1] == release.COMMITS[1]
             and release.TRANSITION == f"classwork-{start}-{LABEL}"
             and release.REVERSE == f"classwork-{LABEL}-{start}", ERROR)
    with ZipFile(BytesIO(base.package())) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    old_pins = _engine_pins(files)
    files["progress_release.py"] = _source("release")
    policy = files["engine/upgrade_web.py"].decode()
    for key in ("TRANSITION", "REVERSE", "RELEASES", "PAYLOADS", "EXAMPLES"):
        policy = replace_once(policy, f"{key} = {getattr(base.release, key)!r}",
                              f"{key} = {getattr(release, key)!r}")
    files["engine/upgrade_web.py"] = policy.replace(base.LABEL, LABEL).encode()
    files["engine/upgrade_release.py"] = _grading(files["engine/upgrade_release.py"].decode())
    checks = files["operator_checks.py"].decode().replace(base.LABEL, LABEL)
    files["operator_checks.py"] = _commands(checks)
    main = files["__main__.py"].decode().replace(base.LABEL, LABEL)
    files["__main__.py"] = replace_once(main, f"TOOLS = {old_pins!r}", f"TOOLS = {_engine_pins(files)!r}").encode()
    errors = files["assisted_diagnostics.py"].decode().replace(base.LABEL, LABEL)
    errors = replace_once(errors, "CATALOG = {", """CATALOG = {
    "UPD-GRADING": ("verification", "제출 처리 상태를 대조할 수 없습니다.",
        "백업과 제출 자료를 유지하세요. 서버와 채점 작업을 중지하고 제출 기록, DB 상태와 점검기 결과를 확인하세요."),""")
    errors = replace_once(errors, "    if message in PENDING:", """    if message.startswith("grading_state_unverified"):
        return "UPD-GRADING", None
    if message in PENDING:""")
    files["assisted_diagnostics.py"] = errors.encode()
    _require(all(base.LABEL.encode() not in data for data in files.values()), ERROR)
    return _archive(files, python=True)


def package():
    raw = _build()
    _require(digest(raw) == PIN, ERROR)
    return raw


def files():
    from scripts.portal_update.interruptions_guide import page
    data = {NAME: package(), **{name: page(mac=name == "Mac.html", pin=PIN, release=release)
                                for name in ("Mac.html", "START.html")}}
    data["SHA256SUMS"] = "".join(f"{digest(raw)}  {name}\n" for name, raw in sorted(data.items())).encode()
    return data


def build(output, *, check=False):
    _require(output.is_absolute() and output.name == FOLDER and ".." not in output.parts
             and output.parent.resolve(strict=True) == output.parent, ERROR)
    data = files()
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".operations-") as temp:
            stage = Path(temp) / FOLDER
            stage.mkdir(mode=0o700)
            for name, raw in data.items():
                _write(stage / name, raw)
            base.history._verify(stage, data)
            _publish(stage, output)
    base.history._verify(output, data)


def pack(output, *, check=False):
    build(output, check=True)
    dest = output.with_suffix(".zip")
    raw = _archive({FOLDER + "/" + name: body for name, body in files().items()})
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".operations-") as temp:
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
