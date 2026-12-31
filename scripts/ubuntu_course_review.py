"""Create one offline, portable Ubuntu preflight and review page for the reviewed course kit."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_publication_handoff as delivery, ubuntu_course_preflight as tool
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _cli_path, _read, _require
from scripts.ubuntu_release import BOARD, COURSE, SEAT, resolve


HERE = Path(__file__).resolve().parent
RELEASES = (COURSE, BOARD, SEAT)
TEMPLATE = HERE / "portal_installer/ubuntu_course_review.html"
PROGRAM = HERE / "ubuntu_course_preflight.py"
ERROR = "점검기와 기관 배포 목록의 버전·파일 지문을 확인하세요."


def probe_bytes(catalog, *, release=COURSE):
    """Check the independent probe against both the release pin and the verified ZIP catalog."""
    _require(release in RELEASES, ERROR)
    if release == COURSE:
        return _read(PROGRAM, 32768)
    from scripts import build_guided_delivery as guided
    pins = {BOARD: guided.BOARD_PINS, SEAT: guided.SEAT_PINS}[release]
    probe = _read(catalog.parent / f"Autograde-Ubuntu-Preflight-{release}.py", 32768)
    _require(sha256(probe).hexdigest() == pins[PROGRAM.name]
             and probe == guided.preflight(catalog.parent, release=release), ERROR)
    return probe


def _board_page(page, release=BOARD):
    # Keep the earlier portable page byte-for-byte intact. A board handoff has
    # two ZIPs, authenticated together, and installation begins only after prepare.
    replacements = (
        ("<title>설치 전 점검 · Autograde</title>",
         f"<title>서버 설치 전 점검 · {release} · Autograde</title>"),
        ('<p id="folder" hidden>설치 ZIP 원본을 점검기 옆의 <code>delivery</code> 폴더에 놓으세요. 압축을 풀 필요가 없습니다.</p>',
         '''<p id="selection" class="tip" role="status"></p>
<p id="folder" hidden>설치 ZIP을 점검기 옆의 <code>delivery</code> 폴더에 원래 이름으로 넣으세요.
이 단계에서는 서버 환경과 설치 ZIP 한 개만 점검합니다. 두 ZIP 모두 압축을 풀지 마세요.</p>'''),
        ("별도로 받은 발행자 지문과 검증 도구로 ZIP 서명을 확인한 후 <code>START.html</code>의 설치 절차를 진행하세요.",
         f'''별도 경로에서 받은 <code>RECEIVE.html</code>을 열고 같은 버전과 서버 CPU, 로그인 방식을 선택하세요.</p>
<ol id="handover">
<li><code>delivery</code> 폴더에 설치 ZIP, <code>Autograde-Tools-{release}.zip</code>, <code>delivery.json.sig</code>, <code>publisher.pub</code>를 준비하세요.</li>
<li>별도 경로에서 발행자 공개키 지문과 독립 수령 도구를 확인하세요. 수령 안내서의 <strong>02 서명 확인</strong>에서 <code>Receive.pyz prepare</code> 명령을 복사해 실행하세요.</li>
<li>전달 목록 서명과 두 ZIP의 내용 확인이 끝나면 새로 만들어진 <code>autograde-new/START.html</code>을 여세요.</li>
</ol>
<p>점검 기록에 나오는 설치 안내는 위 수령 절차를 마친 뒤에 따르세요.'''),
        ('  const file=$("kit").value;', '''  const file=$("kit").value;
  const [edition,arch]=file.slice(0,-4).split("-").slice(-2);
  $("selection").textContent="선택한 판 · "+release+" · "+(file?
    editions[edition]+" · "+chips[arch]+" ("+arch+")":"서버 환경만 확인 · 설치 ZIP 미선택");'''),
        ('[chips[data.arch]||"CPU 미확인",zip,',
         '[release,data.arch?chips[data.arch]+" ("+data.arch+")":"CPU 미확인",zip,'),
        ("발행자 지문과 ZIP 서명을 별도로 검증하고 설치 안내를 따르세요.",
         "RECEIVE.html에서 같은 판을 선택하세요. Receive.pyz prepare로 전달 목록 서명과 설치·도구 ZIP의 내용을 확인한 뒤 새 폴더의 START.html을 여세요."),
        ("설치 ZIP을 받은 후 점검 범위에서 해당 판을 선택하고 다시 확인하세요.",
         "RECEIVE.html에서 서버 CPU와 로그인 방식에 맞는 판을 확인하세요. 설치 ZIP을 받은 뒤 점검 범위에서 해당 판을 선택해 다시 확인하세요."),
    )
    for old, new in replacements:
        _require(page.count(old) == 1, ERROR)
        page = page.replace(old, new)
    if release == SEAT:
        from scripts.build_guided_delivery import SEAT_CATALOG_PIN
        anchor = '<ol id="handover">'
        _require(page.count(anchor) == 1, ERROR)
        page = page.replace(anchor, f"""<details id="intake">
<summary>독립 수령 도구 확인 · {release}</summary>
<p><code>Autograde-Ubuntu-Intake-{release}</code> 폴더의 <code>SHA256SUMS</code> 파일 지문을
별도로 확인한 값과 대조하세요. 값이 다르면 중단하고 같은 판의 수령 도구를 다시 받으세요.</p>
<p>SHA-256 · <code>{SEAT_CATALOG_PIN}</code></p></details>
{anchor}""")
        next_step = "점검 기록에 나오는 설치 안내는 위 수령 절차를 마친 뒤에 따르세요."
        _require(page.count(next_step) == 1, ERROR)
        page = page.replace(next_step, f"설치 후 <code>Autograde-Ubuntu-Handover-{release}.html</code>에서 "
                            "설치 기록을 대조하고 시험 계정 두 개로 공용 좌석 교대를 확인하세요.")
    return page


def render(catalog, *, release=COURSE):
    _require(release in RELEASES, ERROR)
    profile = resolve(release)
    raw = _read(catalog / "delivery.json", 65536)
    delivery.shared._verify_catalog(catalog, delivery._approved_files(raw, profile))
    packages = []
    for arch in delivery.ARCHES:
        for edition in delivery.EDITIONS:
            name = delivery.filename(edition, arch, release=release)
            row = delivery.trust._select(raw, name, "institution")
            _require(row["release"] == release, ERROR)
            if release == COURSE:
                _require(tool.RELEASE == release and tool.KITS[edition, arch] == (row["size"], row["sha256"]), ERROR)
            packages.append(name)
    probe = probe_bytes(catalog, release=release)
    page = _read(TEMPLATE, 32768).decode()
    if release in (BOARD, SEAT):
        page = _board_page(page, release)
    for token, value in (("@@VERSION@@", release), ("@@PACKAGES@@", json.dumps(packages)),
                         ("@@TOOL@@", b64encode(probe).decode()), ("@@PIN@@", sha256(probe).hexdigest())):
        _require(page.count(token) == 1, ERROR)
        page = page.replace(token, value)
    _require(page.count("<script>") == page.count("</script>") == page.count("@@HASH@@") == 1, ERROR)
    script = page.split("<script>")[1].split("</script>")[0]
    return page.replace("@@HASH@@", b64encode(sha256(script.encode()).digest()).decode()).encode()


def main():
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--catalog", type=_cli_path, required=True)
    cli.add_argument("--release", action="append", choices=RELEASES)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path)
    mode.add_argument("--verify", type=_cli_path)
    args = cli.parse_args()
    if args.release and len(args.release) != 1:
        cli.error("--release는 한 번만 지정하세요.")
    release = args.release[0] if args.release else COURSE
    os.umask(0o077)
    target = args.output or args.verify
    _require(target.suffix == ".html" and target.parent.resolve(strict=True) == target.parent
             and not target.is_relative_to(args.catalog), ERROR)
    page = render(args.catalog, release=release)
    if args.output:
        _write(target, page)
    _require(_read(target, len(page)) == page, ERROR)
    print(sha256(page).hexdigest(), target.name)


if __name__ == "__main__":
    main()
