"""Prepare the offline, same-edition readiness ↔ operations-history upgrade and recovery tool."""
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

from scripts import build_readiness_update as previous
from scripts.build_readiness_update import _archive, _engine_pins, digest
from scripts.build_web_maintenance import replace_once
from scripts.institution_receiving.receive import _publish, _write
from scripts.portal_update import operations_history_release as release
from scripts.qa_files import _cli_path, _read, _require


LABEL = release.COMMITS[2][:12]
NAME = "Autograde-Update-" + LABEL + ".pyz"
FOLDER = "Autograde-Portal-Maintenance-" + LABEL
PIN = "fad4b5175ae781c7a8e8dc7520b1464e0454a22f075f9630876d43b35e807c59"
ERROR = "운영 이력 검토판의 전환 도구와 설치 자료를 확인하세요."


def _labels(text):
    # Move the destination first. The new origin is the old destination.
    for key in (2, 1):
        text = text.replace(previous.release.COMMITS[key][:12], release.COMMITS[key][:12])
    return text


def _check_pair():
    old = previous.release
    expected = {(edition, key) for edition in ("standard", "google") for key in (1, 2)}
    _require(old.COMMITS[2] == release.COMMITS[1] and len(release.RELEASES) == 4
             and set(release.RELEASES.values()) == expected, ERROR)
    _require({pin: (edition, 1) for pin, (edition, version) in old.RELEASES.items() if version == 2}
             == {pin: pair for pin, pair in release.RELEASES.items() if pair[1] == 1}, ERROR)
    for name in ("INSTALLERS", "PAYLOADS", "EXAMPLES"):
        values = getattr(release, name)
        _require(values.keys() == expected and all(values[edition, 1] == getattr(old, name)[edition, 2]
                 for edition in ("standard", "google")), ERROR)


def _build():
    _check_pair()
    # Keep the previously sealed switch, lock, journal, backup and recovery algorithms.
    with ZipFile(BytesIO(previous.package())) as packet:
        contents = {name: packet.read(name) for name in packet.namelist()}
    pins = _engine_pins(contents)
    contents["progress_release.py"] = _read(Path(release.__file__), 8192)
    for name in ("engine/upgrade_release.py", "operator_checks.py", "assisted_diagnostics.py"):
        contents[name] = _labels(contents[name].decode()).encode()
    policy = _labels(contents["engine/upgrade_web.py"].decode())
    for key in ("TRANSITION", "REVERSE", "RELEASES", "PAYLOADS", "EXAMPLES"):
        original = _labels(f"{key} = {getattr(previous.release, key)!r}")
        policy = replace_once(policy, original, f"{key} = {getattr(release, key)!r}")
    contents["engine/upgrade_web.py"] = policy.encode()
    main = replace_once(_labels(contents["__main__.py"].decode()),
                        f"TOOLS = {pins!r}", f"TOOLS = {_engine_pins(contents)!r}")
    main = replace_once(main,
        "관리자가 준비 상태를 점검한 뒤 교수자가 수업 개요에서 수업 서버 상태를 확인하세요.",
        "개인 관리자가 준비 상태 점검을 마치고 점검 이력을 확인하세요. 교수자는 학생별 보고서와 코드 접수를 대조하세요.")
    main = replace_once(main,
        "제출물과 성적표 초안을 대조하세요. 직전 판에서는 관리자가 제출 기록과 저장 공간을 직접 점검하세요.",
        "제출물·보고서와 성적표 초안을 대조하세요. 직전 판에서는 점검을 다시 실행하고 지원 요약을 따로 보관하세요.")
    contents["__main__.py"] = main.encode()
    return _archive(contents, python=True)


def package():
    raw = _build()
    _require(digest(raw) == PIN, ERROR)
    return raw


def guide(source):
    page = _labels(source.decode()).replace(previous.PIN, PIN)
    for edition in ("standard", "google"):
        page = replace_once(page, previous.release.INSTALLERS[edition, 2], release.INSTALLERS[edition, 2])
    page = replace_once(page,
        "교수자가 수업 개요에서 제출 기록 조회 문제, 저장 공간 부족과 채점 지연을 확인할 수 있습니다.",
        "개인 관리자는 점검 이력에서 직전 점검과 달라진 항목을 찾고, 교수자는 실습 보고서와 코드 접수를 각각 확인할 수 있습니다.")
    page = replace_once(page, "<li><b>성적표</b>",
        "<li><b>점검 이력</b> · 갱신 후 개인 관리자 계정으로 서버·실습실 운영 → 수업 준비 → 점검 이력을 엽니다. "
        "완료 시각과 결과를 확인하세요. 시간 초과와 확인 보류가 있으면 해당 경로를 점검한 뒤 다시 검사하세요.</li>\n"
        "<li><b>학생별 작성 현황</b> · 교수자가 실습 보고서 관리에서 보고서 미저장과 코드 미제출을 따로 확인합니다. "
        "초안이 저장되어도 코드가 접수된 것은 아닙니다. 기존 보고서의 최근 저장 이력과 과제 접수증을 대조하세요.</li>\n"
        "<li><b>성적표</b>")
    page = replace_once(page, "<h2>직전 판으로 복귀</h2>",
        "<h2>직전 판으로 복귀</h2>\n"
        "<p><b>복귀 전에</b> · 서버를 중지하기 전에 필요한 경우 개인 관리자가 <b>점검 이력 저장 (TXT)</b>으로 "
        "최근 10건을 보관하세요. 서버를 재시작하면 메모리에 있던 점검 이력이 초기화됩니다.</p>")
    page = replace_once(page,
        "직전 판에서는 수업 개요가 정상이어도 관리자가 제출 기록, 저장 공간과 채점 지연을 직접 점검하세요.",
        "직전 판에서는 점검 이력과 학생별 작성 현황 필터를 사용할 수 없습니다. "
        "준비 상태를 다시 점검하고 지원 요약을 보관하세요. 저장한 학생의 작성본과 코드 접수증을 대조하세요.")
    return page.encode()


def files():
    original = previous.files()
    result = {NAME: package(), **{name: guide(original[name]) for name in ("Mac.html", "START.html")}}
    result["SHA256SUMS"] = "".join(f"{digest(raw)}  {name}\n" for name, raw in sorted(result.items())).encode()
    return result


def _verify(folder, data):
    _require(folder.resolve(strict=True) == folder and set(os.listdir(folder)) == data.keys()
             and all(_read(folder / name, len(raw)) == raw for name, raw in data.items()), ERROR)


def _check_path(output):
    _require(output.is_absolute() and output.name == FOLDER and ".." not in output.parts
             and output.parent.resolve(strict=True) == output.parent, f"실제 경로 아래 {FOLDER} 폴더를 지정하세요.")


def build(output, *, check=False):
    _check_path(output)
    data = files()
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".history-") as folder:
            stage = Path(folder) / FOLDER
            stage.mkdir(mode=0o700)
            for name, raw in data.items():
                _write(stage / name, raw)
            _verify(stage, data)
            _publish(stage, output)
    _verify(output, data)


def pack(output, *, check=False):
    _check_path(output)
    data = files()
    _verify(output, data)
    dest = output.with_suffix(".zip")
    raw = _archive({FOLDER + "/" + name: body for name, body in data.items()})
    if not check:
        with TemporaryDirectory(dir=output.parent, prefix=".history-") as folder:
            stage = Path(folder) / dest.name
            _write(stage, raw)
            _require(_read(stage, len(raw)) == raw, ERROR)
            _verify(output, data)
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
