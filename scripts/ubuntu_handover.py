"""Generate the offline staff handover sheet from an approved Ubuntu intake and portal inventory."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_guided_delivery as intake
from scripts import build_publication_operations as server
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import BOARD, SEAT, resolve

TEMPLATE = ROOT / "scripts/portal_installer/ubuntu_handover.html"
RELEASES = (BOARD, SEAT)
ERROR = "배포 목록과 설치판, 점검표 파일을 확인하세요."


def binding(media, catalog, release):
    profile = resolve(release)
    manifest = intake.catalog(media, catalog, check=True, release=release)
    raw = _read(catalog / "delivery.json", 65536)
    _require(sha256(raw).hexdigest() == manifest, ERROR)
    tools = intake._tool_name(release)
    rows = {r["name"]: r["sha256"] for r in json.loads(raw)["artifacts"]}
    editions = {}
    for edition, archive in server.reviewed(media, release=release).items():
        files = server.verified_server(BytesIO(archive), edition, profile.servers[edition])
        index = json.loads(files["source/.autograde-source-manifest.json"])
        wheel, = (key for key in index if key.endswith(".whl"))
        installed = dict(manifest_sha256=profile.manifests[edition], wheel_sha256=index[wheel],
                         python_files=sum(k.startswith("src/autograde/") for k in index), source_files=len(index))
        for cpu in ("amd64", "arm64"):
            name = intake.classroom.filename(edition, cpu, release=release)
            editions[f"{edition}-{cpu}"] = dict(installed=installed, artifacts={name: rows[name], tools: rows[tools]})
    return dict(release=release, manifest=manifest, editions=editions)


def _seat_tasks(page):
    """Keep the reviewed board checklist unchanged and split the shared-seat trial into three checks."""
    old = ' ["개인 자료와 좌석 교대","다른 학생의 성적과 개인 자료가 보이지 않습니다. IDE를 종료하고 다음 학생이 로그인했을 때 이전 코드와 로그인 정보가 남지 않았습니다."],'
    _require(page.count(old) == page.count('<ol id="tasks">') == 1, ERROR)
    page = page.replace(old, """ ["첫 학생의 개인 자료","두 시험 계정에 서로 다른 자료와 점수를 배정했습니다. 첫 계정에서 본인 자료와 점수만 보이고 비공개 항목은 보이지 않습니다."],
 ["로그아웃 취소와 완료","작성 중에 로그아웃을 취소해 답안이 남아 있는지 확인했습니다. 답안을 저장하고 로그아웃한 뒤 뒤로 가기와 새로고침으로 개인 기록이 다시 열리지 않습니다."],
 ["공용 좌석 교대 · 다음 학생","IDE를 종료하고 같은 PC와 브라우저에서 다음 학생으로 로그인했습니다. 이전 학생의 로그인 정보, 코드, 제출 이력, 점수와 개인 자료가 보이지 않습니다."],""")
    return page.replace('<ol id="tasks">', """<p id="seat-warning"><strong>공용 좌석 확인</strong> · 다른 학생의 기록이 보이면
즉시 좌석 사용을 중단하고 담당자에게 알리세요. 점검표에 실제 학생 정보는 남기지 마세요.</p>
<ol id="tasks">""")


def render(media, catalog, release=BOARD):
    pinned = binding(media, catalog, release)
    page = _read(TEMPLATE, 65536).decode()
    if release == SEAT:
        page = _seat_tasks(page)
    data = json.dumps(pinned, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    _require("<" not in data and ">" not in data, ERROR)
    for key, value in (("@@RELEASE@@", release), ("@@DATA@@", data)):
        _require(page.count(key) == 1, ERROR)
        page = page.replace(key, value)
    for tag in ("style", "script"):
        start, stop, key = f"<{tag}>", f"</{tag}>", f"@@{tag.upper()}@@"
        _require(page.count(start) == page.count(stop) == page.count(key) == 1, ERROR)
        content = page.split(start)[1].split(stop)[0]
        page = page.replace(key, b64encode(sha256(content.encode()).digest()).decode())
    _require("@@" not in page, ERROR)
    return page.encode()


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--catalog", type=_cli_path, required=True)
    cli.add_argument("--release", choices=RELEASES, required=True, action="append")
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = cli.parse_args()
    if len(args.release) != 1:
        cli.error("--release는 한 번만 지정하세요.")
    os.umask(0o077)
    release, = args.release
    target = args.output or args.verify
    _require(target.name == f"Autograde-Ubuntu-Handover-{release}.html"
             and target.parent == target.parent.resolve(strict=True)
             and not target.is_relative_to(args.catalog.resolve(strict=True)), ERROR)
    if args.output:
        intake.classroom._new(args.media, target, args.catalog, *intake.assistant._protected(args.media))
    page = render(args.media, args.catalog, release)
    if args.output:
        _write(target, page)
    _require(_read(target, 65536) == page, ERROR)
    print(sha256(page).hexdigest(), target.name)


if __name__ == "__main__":
    main()
