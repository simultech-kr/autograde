"""Build the offline updater for the two reviewed, draft-compatible portal versions."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_assisted_update as template
from scripts.build_web_maintenance import replace_once
from scripts.institution_receiving.receive import _write
from scripts.portal_update import connection_release as origin, gradebook_release as previous
from scripts.portal_update import readiness_release as release
from scripts.qa_files import _cli_path, _read, _require


LABEL = release.COMMITS[2][:12]
NAME = "Autograde-Update-" + LABEL + ".pyz"
FOLDER = "Autograde-Portal-Maintenance-" + LABEL
PIN = "cd49fe6017bfc958807366361ae4f396fa0199e471d83ddb763b8c613745bfcf"
ERROR = "수업 준비 점검판의 갱신 도구와 배포 목록을 확인하세요."


def digest(blob):
    return sha256(blob).hexdigest()


def _archive(contents, *, python=False):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, data in sorted(contents.items()):
            if python:
                compile(data, name, "exec", dont_inherit=True)
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, data)
    return stream.getvalue()


def _labels(text):
    for key in (1, 2):
        text = text.replace(origin.COMMITS[key][:12], release.COMMITS[key][:12])
    return text


def _engine_pins(contents):
    return {name[7:]: digest(body) for name, body in sorted(contents.items()) if name.startswith("engine/")}


def _build():
    # Only these two snapshots share the restored-draft semantics. Never widen
    # the downgrade policy of the earlier gradebook updater.
    _require(previous.COMMITS[2] == release.COMMITS[1], ERROR)
    for fingerprint, (edition, version) in previous.RELEASES.items():
        if version == 2:
            _require(release.RELEASES.get(fingerprint) == (edition, 1)
                     and release.INSTALLERS[edition, 1] == previous.INSTALLERS[edition, 2]
                     and release.PAYLOADS[edition, 1] == previous.PAYLOADS[edition, 2]
                     and release.EXAMPLES[edition, 1] == previous.EXAMPLES[edition, 2], ERROR)
    with ZipFile(BytesIO(template.package())) as archive:
        contents = {key: archive.read(key) for key in archive.namelist()}
    old_pins = _engine_pins(contents)
    contents["progress_release.py"] = _read(ROOT / "scripts/portal_update/readiness_release.py", 8192)
    for name in ("engine/upgrade_release.py", "operator_checks.py", "assisted_diagnostics.py"):
        contents[name] = _labels(contents[name].decode()).encode()
    policy = contents["engine/upgrade_web.py"].decode()
    for key in ("TRANSITION", "REVERSE", "RELEASES", "PAYLOADS", "EXAMPLES"):
        policy = replace_once(policy, f"{key} = {getattr(origin, key)!r}", f"{key} = {getattr(release, key)!r}")
    contents["engine/upgrade_web.py"] = _labels(policy).encode()
    main = replace_once(_labels(contents["__main__.py"].decode()),
                        f"TOOLS = {old_pins!r}", f"TOOLS = {_engine_pins(contents)!r}")
    main = replace_once(main,
        "교수자 재로그인과 학생의 IDE 연결 관리를 확인하세요. 새 브라우저 로그인만으로 IDE가 해제되지는 않습니다.",
        "관리자가 준비 상태를 점검한 뒤 교수자가 수업 개요에서 수업 서버 상태를 확인하세요.")
    main = replace_once(main,
        "직전 판에는 학생용 IDE 연결 해제 화면이 없습니다. 해제한 연결의 접근 거부와 갱신 후 받은 제출물을 확인하세요.",
        "제출물과 성적표 초안을 대조하세요. 직전 판에서는 관리자가 제출 기록과 저장 공간을 직접 점검하세요.")
    contents["__main__.py"] = main.encode()
    return _archive(contents, python=True)


def package():
    blob = _build()
    _require(digest(blob) == PIN, ERROR)
    return blob


def guide(source):
    page = _labels(source.decode()).replace(template.PIN, PIN)
    for edition in ("standard", "google"):
        page = replace_once(page, origin.INSTALLERS[edition, 2], release.INSTALLERS[edition, 2])
    page = replace_once(page,
        "학생은 다른 자리에서 이전 IDE 연결을 끊을 수 있습니다. Google 연동판에서는 교수자가 포털에 로그인한 채 Classroom 조회를 종료할 수 있습니다.",
        "교수자가 수업 개요에서 제출 기록 조회 문제, 저장 공간 부족과 채점 지연을 확인할 수 있습니다.")
    page = replace_once(page,
        "<p><b>이전 도구의 시험 결과</b> · Ubuntu AMD64 에뮬레이션 첫 시험에서는 오래된 백업을 거부한 뒤 갱신 명령이 실패했습니다.\n"
        "원인은 확인되지 않았습니다. 같은 설치 파일로 두 판 모두 재시험을 통과했습니다.</p>",
        "<p><b>학생 제출이 진행 중이면</b> · 작업을 중단하고 채점 완료와 접수 이력을 먼저 확인하세요. "
        "점수나 접수가 누락됐다면 기존 답안과 백업을 보존하세요.</p>")
    page = replace_once(page, "<li><b>과제와 성적</b>",
        "<li><b>수업 서버</b> · 관리자가 서버·실습실 운영에서 준비 상태 점검을 실행합니다. "
        "담당 교수자 계정으로 수업 개요를 열어 항목과 시각을 확인하세요. "
        "5분이 지나 다시 점검 필요가 표시되면 관리자가 점검한 뒤 새로고침하세요.</li>\n"
        "<li><b>성적표</b> · 공개 점수와 미공개 복원 초안을 각각 대조하세요. "
        "갱신과 복귀를 위해 초안을 공개하거나 삭제할 필요가 없습니다.</li>\n"
        "<li><b>과제와 성적</b>")
    page = page.replace(" 대책을 마련할 때까지 공용 좌석을 열지 마세요.", "")
    return replace_once(page, "직전 판에서는 학생이 직접 IDE 연결을 해제할 수 없습니다.",
        "직전 판에서는 수업 개요가 정상이어도 관리자가 제출 기록, 저장 공간과 채점 지연을 직접 점검하세요. "
        "성적표의 비공개 초안과 학생에게 보이는 점수를 각각 대조하세요.").encode()


def files():
    original = template.files()
    data = {NAME: package(), **{name: guide(original[name]) for name in ("Mac.html", "START.html")}}
    data["SHA256SUMS"] = "".join(f"{digest(blob)}  {name}\n" for name, blob in sorted(data.items())).encode()
    return data


def build(output, *, check=False):
    _require(output.is_absolute() and output.name == FOLDER and output.parent.resolve(strict=True) == output.parent
             and ".." not in output.parts, f"실제 경로 아래 {FOLDER} 폴더를 지정하세요.")
    data = files()
    if not check:
        output.mkdir(mode=0o700)
        for name, blob in data.items():
            _write(output / name, blob)
    _require(output.resolve(strict=True) == output and set(os.listdir(output)) == data.keys()
             and all(_read(output / name, len(blob)) == blob for name, blob in data.items()), ERROR)


def pack(output, *, check=False):
    build(output, check=True)
    dest = output.with_suffix(".zip")
    raw = _archive({FOLDER + "/" + name: blob for name, blob in files().items()})
    if not check:
        _write(dest, raw)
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
