"""Package signed intake, interruption diagnostics and live checks for the one-way deadline upgrade."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_deadlines_delivery as supplier, build_deadlines_inspect as helpkit, build_deadlines_site as site
from scripts.build_web_maintenance import replace_once
from scripts.portal_desk.profile import bind, ERROR
from scripts.qa_files import _cli_path, _require

VERSION = supplier.kit.LABEL
PREVIOUS = supplier.kit.release.COMMITS[1][:12]
KITS = {
    "intake": (supplier.FOLDER, "d2134958d0a791e5ce10e39fbb9c188538278fae07e64ffec17db1c6fbd10e91",
               ("delivery.json", supplier.TOOL)),
    "site": (site.FOLDER, "e761ea2ee8a181519a29b1044127a2bb76f5f5a0bef0e83e94ebecad3268d042",
             (site.COMMAND, "START.html")),
    "help": (helpkit.FOLDER, "68b89a3032fc43ed306c101bb0e08ef47c87fb20a62ab3acc4f1983fa6b1da71",
             (helpkit.COMMAND, "START-HERE.md")),
}
MANIFESTS = helpkit.manifests()
_require(MANIFESTS[VERSION] == site.MANIFESTS and PREVIOUS == helpkit.PREVIOUS
         and supplier.kit.release.REVERSE is None, ERROR)
desk = bind(before=PREVIOUS, after=VERSION, manifests=MANIFESTS, counts=supplier.intake.COUNTS,
            packages=KITS, site_page="c8fcb860bbef79c60d43c7d67229b7474d8125ce6b63960f34c3d1872578eb99")
FOLDER, verify = desk.FOLDER, desk.verify
ARCHIVE = "99fcd73f135b5be21c85227c6f92213e231a23196a1345fd5dc1c249edbbf68e"
_template = desk._read


def _read(path, limit):
    raw = _template(path, limit)
    if path.parent != desk.ASSETS or path.name not in ("desk.js", "start.html", "desk.css"):
        return raw
    text = raw.decode()
    if path.name == "desk.css":
        text += """
#migration{border-top:1px solid var(--line);margin-top:18px;padding-top:16px}
#migration ol{margin:10px 0 16px;padding-inline-start:1.4em}
#migration li+li{margin-top:6px}
#migration p:last-child{border-left:3px solid var(--green);background:var(--mint);padding:12px}
#migration strong{display:block;margin-bottom:4px}
"""
    elif path.name == "start.html":
        text = replace_once(text, "전산 담당자용 · 시험 서버에서 진행할 작업을 선택하세요.",
                            "학생별 마감판 · 처음 설치하거나 기존 수업을 갱신한 뒤, 교수자와 함께 확인하세요.")
        text = replace_once(text, 'data-mode="help" aria-pressed="false">설치 중단 점검',
                            'data-mode="help" aria-pressed="false">신규 설치 오류 점검')
        text = replace_once(text, '<p id="result"></p>', '''<p id="result"></p>
        <div id="migration" hidden>
          <p><strong>갱신 후 수업을 다시 열기까지</strong></p>
          <ol>
            <li>접수를 닫고 채점이 끝나면 서버를 중지합니다. 새 백업을 만들고 복원 연습을 마칩니다.</li>
            <li>프로그램 교체 직후 DB는 28입니다. 첫 기동에서 29로 이전되면 구판으로 열 수 없습니다.</li>
            <li>접수 이력과 점수, 개인 마감, 보고서를 대조하고 백업과 재시작을 확인합니다.</li>
          </ol>
          <p><strong>갱신이 중단됐나요?</strong> 자동 재시작과 서버를 중지하고 전환 작업이 끝났는지 확인하세요.
          같은 갱신 도구와 대상 ZIP으로 안내서의 <code>recover-upgrade</code> 절차를 따르세요.
          이 명령은 이전한 DB를 되돌리지 않습니다.</p>
        </div>''')
    else:
        text = replace_once(text, "Ubuntu는 인수 자료 준비만 검증했습니다. 설치와 갱신은 시험 장비에서만 진행하세요.",
                            "Ubuntu ARM64 가상 서버에서 설치·갱신을 확인했습니다. AMD64는 시험 장비에서 설치와 기동을 확인하세요.")
        text = replace_once(text, "복원 또는 갱신 도중이라면 원래 절차로 돌아가세요.",
                            "기존 수업의 갱신이 멈췄다면 ‘서버 갱신’에서 중단 복구 절차를 확인하세요.")
        text = replace_once(text, '$("result").textContent = result;',
                            '$("result").textContent = result;\n    $("migration").hidden = mode !== "upgrade";')
        text = replace_once(text, "보고서 작성과 코드 접수, 점검 이력", "개인 마감, 점수 공개, 보고서와 점검 이력")
        text = replace_once(text, "수업을 중지한 뒤 새 백업과 복원 연습을 완료하세요.",
                            "계획이 현재 설치판과 일치하는지 먼저 확인하세요.")
    _require(len(text.encode()) <= limit, ERROR)
    return text.encode()


desk._read = _read


def files(media):
    entries = desk.files(media)
    for name, pin in (("intake/delivery.json", supplier.CATALOG), ("site/" + site.COMMAND, site.PIN),
                      ("help/" + helpkit.COMMAND, helpkit.PIN)):
        _require(sha256(entries[name]).hexdigest() == pin, ERROR)
    return entries


def _assemble(media, tools, folder, *, check):
    record = supplier.publish(media, tools / supplier.FOLDER, verify=True)
    _require(record["ok"] and record["release"] == VERSION and not record["orders_created"]
             and record["manifest_sha256"] == supplier.CATALOG and record["sha256sums"] == supplier.SUMS, ERROR)
    for tool in (site, helpkit):
        message = tool.build(tools / tool.FOLDER, check=True)
        _require(message["verified"] and message["release"] == VERSION, ERROR)
    entries = files(tools)
    _require(sha256(entries["intake/" + supplier.TOOL]).hexdigest() == record["tool_sha256"]
             and sha256(desk.archive(entries)).hexdigest() == ARCHIVE, ERROR)
    result = desk.build(tools, folder, check=check)
    _require(result["zip_sha256"] == ARCHIVE, ERROR)
    return dict(result, previous=PREVIOUS, reviewed_installers=2, catalog_sha256=supplier.CATALOG,
                orders_created=0, rollback_supported=False)


def build(media, folder, *, check=False, from_installers=False):
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir()
             and folder.is_absolute() and folder.name == FOLDER and folder.parent.resolve(strict=True) == folder.parent
             and (folder.parent == media or not folder.is_relative_to(media))
             and not media.is_relative_to(folder), ERROR)
    if not from_installers:
        return _assemble(media, media, folder, check=check)

    # Recreate only the small tools. Do not copy the installers, sign orders,
    # or fill in missing files in the reviewed media or the target of --check.
    with TemporaryDirectory(prefix="ag-deadlines-tools-") as temp:
        tools = Path(temp).resolve(strict=True)
        supplier.publish(media, tools / supplier.FOLDER)
        supplier.bundle(media, tools / supplier.FOLDER)
        for tool in (site, helpkit):
            tool.build(tools / tool.FOLDER)
        result = _assemble(media, tools, folder, check=check)
    _require(not os.path.lexists(tools), ERROR)
    return dict(result, staged_kits=len(KITS), temporary_removed=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--output", type=_cli_path, required=True)
    cli.add_argument("--check", action="store_true")
    cli.add_argument("--from-installers", action="store_true",
                     help="검토를 마친 설치·갱신 자료에서 소형 도구 세 개를 임시로 생성합니다.")
    args = cli.parse_args()
    os.umask(0o077)
    try:
        result = build(args.media, args.output, check=args.check, from_installers=args.from_installers)
    except (OSError, ValueError, RuntimeError, KeyError):
        cli.error(ERROR)
    print(json.dumps(result, sort_keys=True, indent=2))
