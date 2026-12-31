"""Assemble a same-edition gradebook updater from the independently pinned maintenance engine."""
from argparse import ArgumentParser
from hashlib import sha256
from html import escape
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_assisted_update as previous
from scripts.build_web_maintenance import replace_once
from scripts.institution_receiving.receive import _write
from scripts.portal_update import connection_release as old, gradebook_release as release
from scripts.qa_files import _cli_path, _read, _require

LABEL = release.COMMITS[2][:12]
NAME = "Autograde-Update-" + LABEL + ".pyz"
FOLDER = "Autograde-Portal-Maintenance-" + LABEL
PIN = "7bd6e8e2d88a2522af49dc9f77a652f806060fd6cb00c1106a8852bb4b407598"
ERROR = "성적표 복원 갱신 도구와 설치판의 지문을 다시 확인하세요."
DRAFT = "직전 판에서 처리할 수 없는 복원 초안이 남아 있습니다."
CHECK = "성적표 복원 초안을 확인할 수 없습니다."
ACTION = ("현재 판에서 교수자가 각 분반의 복원 초안을 검토한 뒤 삭제하거나 공개가 필요한 항목만 직접 공개하세요. "
          "다시 중지한 뒤 복귀 계획과 새 백업·복원 연습을 확인하세요.")
ADVICE = {
    "UPD-GRADEBOOK-DRAFT": ("gradebook", DRAFT, ACTION),
    "UPD-GRADEBOOK-CHECK": ("gradebook", CHECK,
                            "서버와 채점 작업자의 종료를 확인하고 현재 판에서 성적표와 백업 상태를 점검하세요. "
                            "DB를 직접 수정하지 마세요."),
}

# Runs under the existing maintenance locks, for both the preview and the actual
# switch. Rechecked at the transaction boundary, just before installation.json.
# The former server does not understand the student identity binding on drafts.
_GUARD = '''
def _check_gradebook_drafts(root):
    try:
        with _offline_state(root) as (db, _):
            expected = {"course_gradebooks", "course_gradebook_state", "course_gradebook_rows"}
            schema = db.execute("SELECT name,type FROM sqlite_schema")
            tables = {name: kind for name, kind in schema if name.lower() in expected}
            if not tables:
                return
            if tables != dict.fromkeys(expected, "table"):
                raise ValueError
            for revision, raw in db.execute(
                    "SELECT base_revision,columns_json FROM course_gradebooks WHERE status='draft'"):
                if type(revision) is not int or type(raw) is not str:
                    raise ValueError
                columns = json.loads(raw, object_pairs_hook=_feedback_object)
                if not isinstance(columns, list) or not columns or not all(type(c) is dict for c in columns):
                    raise ValueError
                if revision < 0 or any("_restore" in c for c in columns):
                    raise RuntimeError(@DRAFT@)
    except (OSError, sqlite3.Error, ValueError, TypeError, RecursionError):
        raise ValueError(@CHECK@) from None


def _verify_downgrade(root, compatibility):
    if compatibility.get("reviewed_transition") == REVERSE:
        _check_gradebook_drafts(root)'''.replace("@DRAFT@", repr(DRAFT)).replace("@CHECK@", repr(CHECK))


def digest(data):
    return sha256(data).hexdigest()


def versions(source):
    _require(release.COMMITS[1] == old.COMMITS[2], ERROR)
    return source.replace(old.COMMITS[2][:12], LABEL).replace(old.COMMITS[1][:12], release.COMMITS[1][:12])


def _engine(source):
    # Only the snapshot constants and version labels differ in the tree policy.
    source = versions(source)
    for key in ("TRANSITION", "REVERSE", "RELEASES", "PAYLOADS", "EXAMPLES"):
        source = replace_once(source, versions(f"{key} = {getattr(old, key)!r}"), f"{key} = {getattr(release, key)!r}")
    return source


def _diagnostics(source):
    source = versions(source)
    source = replace_once(source, "CATALOG = {", "CATALOG = {\n" + "".join(
        f"    {name!r}: {entry!r},\n" for name, entry in ADVICE.items()))
    test = "    if message in PENDING:"
    return replace_once(source, test, "".join(
        f"    if phase == 'engine' and message == {entry[1]!r}:\n        return {name!r}, None\n"
        for name, entry in ADVICE.items()) + test)


def _entry(source, contents):
    old_tools = {k[7:]: digest(body) for k, body in sorted(contents.items()) if k.startswith("engine/")}
    contents["engine/upgrade_web.py"] = _engine(contents["engine/upgrade_web.py"].decode()).encode()
    switcher = versions(contents["engine/upgrade_release.py"].decode())
    contents["engine/upgrade_release.py"] = replace_once(
        switcher, "def _verify_downgrade(root, compatibility):", _GUARD).encode()
    tools = {k[7:]: digest(body) for k, body in sorted(contents.items()) if k.startswith("engine/")}
    source = replace_once(versions(source), f"TOOLS = {old_tools!r}", f"TOOLS = {tools!r}")
    source = replace_once(source,
        "교수자 재로그인과 학생의 IDE 연결 관리를 확인하세요. 새 브라우저 로그인만으로 IDE가 해제되지는 않습니다.",
        "성적표 관리에서 공개 이력과 학생별 점수를 대조하세요. 복귀 전에는 복원 초안을 검토하고 정리하세요.")
    return replace_once(source,
        "직전 판에는 학생용 IDE 연결 해제 화면이 없습니다. 해제한 연결의 접근 거부와 갱신 후 받은 제출물을 확인하세요.",
        "직전 판은 성적표 복원을 지원하지 않습니다. 공개한 점수와 갱신 후 받은 제출물을 확인하세요.")


def _build():
    # Reuse the already verified transaction, runtime checks and diagnostics,
    # without changing the original tool or its module-level release selection.
    with ZipFile(BytesIO(previous.package())) as source:
        contents = {name: source.read(name) for name in source.namelist()}
    contents["progress_release.py"] = _read(ROOT / "scripts/portal_update/gradebook_release.py", 8192)
    contents["operator_checks.py"] = versions(contents["operator_checks.py"].decode()).encode()
    contents["assisted_diagnostics.py"] = _diagnostics(contents["assisted_diagnostics.py"].decode()).encode()
    contents["__main__.py"] = _entry(contents["__main__.py"].decode(), contents)
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, body in sorted(contents.items()):
            compile(body, name, "exec", dont_inherit=True)
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, body)
    return stream.getvalue()


def package():
    raw = _build()
    _require(digest(raw) == PIN, ERROR)
    return raw


def guide(template):
    page = versions(template.decode()).replace(previous.PIN, PIN)
    for edition in ("standard", "google"):
        page = replace_once(page, old.INSTALLERS[edition, 2], release.INSTALLERS[edition, 2])
    page = replace_once(page,
        "학생은 다른 자리에서 이전 IDE 연결을 끊을 수 있습니다. Google 연동판에서는 교수자가 포털에 로그인한 채 Classroom 조회를 종료할 수 있습니다.",
        "교수자가 성적표의 이전 공개 항목을 비공개 초안으로 복원할 수 있습니다. 학생에게 공개하려면 별도로 확인해야 합니다.")
    page = replace_once(page, '<div id="UPD-ROOT">', "".join(
        f'<div id="{code}"><dt><code>{code}</code><small>{stage}</small></dt>'
        f'<dd><b>{escape(message)}</b>{escape(action)}</dd></div>\n'
        for code, (stage, message, action) in ADVICE.items()) + '<div id="UPD-ROOT">')
    page = replace_once(page, '<li><b>Google 연동을 사용한다면</b>',
        '<li><b>성적표 복원</b> · 갱신판의 모의 수업에서 교수자가 이전 공개본을 비공개 초안으로 복원하세요. '
        '원래 공개한 열만 복사됐는지, 학생 점수는 그대로인지 확인하고 시험 초안을 삭제하세요.</li>\n'
        '<li><b>Google 연동을 사용한다면</b>')
    page = replace_once(page, '<h2>직전 판으로 복귀</h2>', '<h2>직전 판으로 복귀</h2>\n'
        f'<p class="gate"><b>복원 초안이 남아 있으면 복귀가 중단됩니다.</b> {ACTION}</p>')
    page = page.replace(" 대책을 마련할 때까지 공용 좌석을 열지 마세요.", "")
    return replace_once(page, "직전 판에서는 학생이 직접 IDE 연결을 해제할 수 없습니다.",
                        "직전 판에서는 성적표의 이전 공개본을 초안으로 복원할 수 없습니다.").encode()


def files():
    original = previous.files()
    data = {NAME: package()}
    for name in ("Mac.html", "START.html"):
        data[name] = guide(original[name])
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
    """Only ship the two operator pages, checksum list and updater, never a classroom."""
    build(output, check=True)
    dest = output.with_suffix(".zip")
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, payload in sorted(files().items()):
            entry = ZipInfo(FOLDER + "/" + name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, payload)
    raw = stream.getvalue()
    if not check:
        _write(dest, raw)
    _require(_read(dest, len(raw)) == raw, ERROR)
    return digest(raw), dest.name


if __name__ == "__main__":
    os.umask(0o077)
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--pack", action="store_true",
                     help="기존 안내 폴더 옆에 갱신 도구 ZIP을 만듭니다. --check와 함께 쓰면 대조만 합니다.")
    args = cli.parse_args()
    try:
        if args.pack:
            print(*pack(args.output, check=args.check), sep="  ")
        else:
            build(args.output, check=args.check)
    except (OSError, ValueError) as exc:
        cli.error(str(exc))
    print(PIN, NAME, sep="  ")
