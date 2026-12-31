"""Assemble the private, offline Python teaching demonstration from reviewed local inputs."""
import argparse
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_publication_room as field
from scripts.build_ubuntu_room import publish, verify_members
from scripts.ubuntu_prepare_4927 import offline
from scripts.ubuntu_room import checked

NAME = "Autograde-Python-Teaching-Demo"
WORKSHOP = ("Autograde-Python-Score-Workshop-1.0.html",
            "36243aa7b482ee47c3784e85c40f2a3ad2f97a75befd360923408161e207f22b")
CLASSROOM_SHA256 = "294d6b7735398a1b88e72f5e42358e67bd4442297d44e0ec3624a1d2dccebe01"
INPUTS = {
    "practice.html": ("Autograde-Python-Workshop-1.5.html",
                      "b335474ff0a6b6428af1dcf730c75934bf8e3091786ca946ea612048b4022cc9"),
    "scores.html": ("Autograde-Python-Score-Demo-1.7.html",
                    "40a8bc6b3052b3abb880d2adff279552dcf3c0d44e9933cfb542588493234622"),
    "score-input.xlsx": ("Autograde-Python-990001-990002.xlsx",
                         "8312a64246af5be4e39832a86d14825cd79354b2527b045562e74337ab7a1c29"),
}


def render(records):
    trials = {}
    for item in records:
        edition, cpu, workers = field.field_briefing.identity(item, target=38)
        if edition != "standard":
            continue
        if cpu != "aarch64" or workers in trials:
            raise ValueError("Ubuntu ARM64 표준판 각 조건의 결과가 하나씩 필요합니다.")
        sample = item["runs"][0]["web_capacity"]
        trials[workers] = {key: sample[key + "_visible_seconds"]["max"] for key in ("first", "final")}
    if sorted(trials) != [4, 8]:
        raise ValueError("채점 작업자 4개와 8개의 측정 결과가 필요합니다.")
    return _render_panel(38, trials)


def _standard_runs(records, target):
    if target not in (39, 40, 41):
        raise ValueError("수업 시연에 지원되는 측정 기록을 선택하세요.")
    captures = []
    for record in records:
        edition, cpu, workers = field.field_briefing.identity(record, target=target)
        if edition == "standard" and cpu == "aarch64" and workers == 4:
            captures.append(record["runs"][0]["web_capacity"])
    if not captures:
        raise ValueError("표준판 · ARM64 · 채점 작업자 4개로 측정한 기록이 필요합니다.")
    return captures


def _waits(captures):
    return {wave: {stage: max(sample[f"{wave}_{stage}_seconds"]["max"] for sample in captures)
                   for stage in ("receipt", "visible")} for wave in ("first", "final")}


def class_waits(records, *, target=39):
    """Show the longest observed student wait, never the sum of two independent maxima."""
    return _waits(_standard_runs(records, target))


def _transfer_panel(page, count, comparison):
    """Adapt the shared .39 panel before hashing the inline chart and styles."""
    if type(count) is not int or count < 1:
        raise ValueError("표준판 측정 횟수를 확인하세요.")
    changes = {
        "const trials = @@runs@@;": ("if (location.hash === '#class-results') byId('step-results').click();\n"
                                  "const trials = @@runs@@;"),
        "R10.49.39 표준판": "R10.49.40 표준판",
        "실습실 운영 · 모의 학생 20명": f"모의 학생 20명 · 표준판 {count}회 측정",
        "제출 요청부터 점수 조회까지 · 목표 30초": "제출 요청부터 점수 조회까지 · 예시 목표 30초",
        "각 항목은 제출 버튼을 누른 시점부터 잰 최장 시간입니다. 점수 조회 시간에 접수 대기가 포함됩니다.":
            "각 수치는 모든 회차에서 해당 단계까지 가장 오래 걸린 시간입니다. "
            "두 시간 모두 제출 요청부터 재므로 더하지 마세요.",
        "  byId('target').textContent = row.visible <= 30 ? '이 시험에서는 모두 30초 안에 조회했습니다.'"
        " : '이 시험에서는 30초를 넘긴 학생이 있었습니다.';": """
  const first = byId('wave').value === 'first';
  const label = first ? '첫 제출' : '재제출';
  const other = first ? trials.final : trials.first;
  const message = row.visible <= 30
    ? '모든 회차에서 20명이 30초 안에 점수를 확인했습니다.'
    : '30초를 넘긴 학생이 있었습니다. 상세 결과에서 대기·채점·점수 공개 시간을 확인하세요.';
  const warning = row.visible <= 30 && other.visible > 30
    ? (first ? ' 재제출' : ' 첫 제출') + '에서는 목표를 넘겼습니다.' : '';
  byId('target').textContent = label + ' · ' + message + warning;
  byId('target').dataset.over = String(row.visible > 30 || other.visible > 30);""",
        "버전별 측정 결과 비교 ↗": "버전별 측정 결과 비교 ↗" if comparison else "측정 결과 자세히 보기 ↗",
        "이 예제에 반영되지 않습니다.</small>":
            "이 예제에 반영되지 않습니다.</small>\n"
            "    <p><small>별도 Mac 앱 1.9의 <b>분반 수업 시작</b>에서는 01분반 과제를 02분반에 "
            "비공개 초안으로 복사하고, 검증·공개한 뒤 학생의 두 제출본을 비교할 수 있습니다.</small></p>",
    }
    for before, after in changes.items():
        if page.count(before) != 1:
            raise ValueError("수업 시연 자료의 측정 안내 위치를 확인하세요.")
        page = page.replace(before, after)
    # A 30.001 s wait must not be displayed as a passing 30.00 s.
    return page.replace(".toFixed(2)", ".toFixed(3)")


def _render_panel(version, trials, *, count=None, comparison=False):
    page = Path(__file__).with_name("teaching_demo.html").read_text(encoding="utf-8")
    if version == 41:
        if type(count) is not int or count < 1:
            raise ValueError("표준판 측정 횟수를 확인하세요.")
        css = page.split("<style>")[1].split("</style>")[0]
        page = Path(__file__).with_name("teaching_demo_4941.html").read_text(encoding="utf-8")
        page = page.replace("@@base-css@@", css).replace("@@count@@", str(count)).replace(
            "@@link@@", "버전별 측정 결과 비교" if comparison else "측정 결과 자세히 보기")
    else:
        template = 39 if version == 40 else version
        room = Path(__file__).with_name(f"teaching_demo_49{template}.html").read_text(encoding="utf-8")
        markup, chart = room.rstrip().removesuffix("\n</script>").split("\n<script>\n")
        page = page.replace("@@room@@", markup).replace("@@chart@@", chart)
    if version == 40:
        page = _transfer_panel(page, count, comparison)
    if version in (39, 40):
        # Keep the measurement and unit together on small screens.
        page = page.replace("</style>", "#panel-results .bar{grid-template-columns:55px minmax(0,1fr) max-content}"
                            "#panel-results .bar b{min-width:59px;white-space:nowrap;font-variant-numeric:tabular-nums}"
                            "\n</style>")
    page = page.replace("@@runs@@", json.dumps(trials, allow_nan=False, sort_keys=True))
    for tag, key in (("script", "js"), ("style", "css")):
        if page.count(f"<{tag}>") != 1 or page.count(f"</{tag}>") != 1:
            raise ValueError("시연 화면 소스를 확인하세요.")
        code = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0].encode()
        page = page.replace(f"@@{key}@@", b64encode(sha256(code).digest()).decode())
    if "@@" in page:
        raise ValueError("시연 화면에 아직 처리하지 않은 영역이 있습니다.")
    return page.encode()


def resolve_target(target, records, baseline):
    if target is None:
        target = 39 if records else 38
    if target not in (38, 39, 40, 41):
        raise ValueError("지원하지 않는 시연 버전입니다.")
    if target == 38 and (records or baseline):
        raise ValueError("R10.49.38은 내장 측정 자료만 사용합니다.")
    if target != 38 and not records:
        raise ValueError(f"R10.49.{target}의 시험 기록을 --records로 지정하세요.")
    return target


def faculty_results(page):
    """A detached results tab needs a path back to the demo, not the technician's guide."""
    guide = '<a href="README.md">장비 준비 안내서</a>'.encode()
    anchor = b'<button id="print"'
    if page.count(guide) != 1 or page.count(anchor) != 1:
        raise ValueError("교수자용 측정 화면의 이동 경로를 확인하세요.")
    link = '<a id="back-demo" href="START.html#class-results">동시 제출 시연으로</a>'.encode()
    return page.replace(guide, b"").replace(anchor, link + anchor)


def materials(folder, *, records=(), baseline=(), target=None):
    target = resolve_target(target, records, baseline)
    files = {name: checked(folder / original, pin, 28 << 20) for name, (original, pin) in INPUTS.items()}
    if b64encode(files["score-input.xlsx"]) not in files["scores.html"]:
        raise ValueError("성적표의 예시와 엑셀이 다릅니다.")
    if target in (39, 40, 41):
        if target == 41:
            from scripts import build_draft_room as room, prepare_python_class_tour
            files["workshop.html"] = checked(folder / WORKSHOP[0], WORKSHOP[1], 20 << 20)
            files["classroom.html"] = prepare_python_class_tour.document().encode()
            if sha256(files["classroom.html"]).hexdigest() != CLASSROOM_SHA256:
                raise ValueError("검토된 수업 화면과 기록이 일치하지 않습니다.")
        elif target == 40:
            from scripts import build_transfer_room as room
        else:
            from scripts import build_performance_room as room
        files["results.html"] = room.measurement_page(records, baseline)
        if target >= 40:
            files["results.html"] = faculty_results(files["results.html"])
        selected = _standard_runs(room.load_measurements(records), target)
        files["START.html"] = _render_panel(target, _waits(selected), count=len(selected), comparison=bool(baseline))
    else:
        issued = field.load_records()
        files["results.html"] = field.measurement_page(issued)
        files["START.html"] = render(issued)
    files["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())).encode()
    return files


def _portable_zip(archive, members):
    """Compress embedded offline runtimes once. Keep the original bytes after extraction."""
    with ZipFile(archive, "x") as z:
        for name, data in members():
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            info.compress_type = ZIP_DEFLATED
            z.writestr(info, data)
    archive.chmod(0o600)
    verify_members(archive, members)
    return sha256(archive.read_bytes()).hexdigest()


def build(folder, output, *, records=(), baseline=(), target=None):
    output = output.absolute()
    media = output / NAME
    if output.parent.resolve(strict=True) != output.parent or os.path.lexists(output):
        raise ValueError("새 배포 폴더를 사용하세요.")
    files = materials(folder.resolve(strict=True), records=records, baseline=baseline, target=target)
    with TemporaryDirectory(dir=output.parent) as tmp:
        contents = Path(tmp) / "delivery"
        site = contents / media.name
        site.mkdir(parents=True)
        for name, data in files.items():
            (site / name).write_bytes(data)
        archive = contents / (NAME + ".zip")
        writer = _portable_zip if target == 41 else publish
        digest = writer(archive, lambda: ((f"{NAME}/{name}", data) for name, data in files.items()))
        (contents / (archive.name + ".sha256")).write_text(f"{digest}  {archive.name}\n", encoding="ascii")
        if os.path.lexists(output):
            raise FileExistsError("기존 배포본을 보존하고 새 경로를 지정하세요.")
        contents.rename(output)
    return digest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--inputs", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--target", type=int, choices=(38, 39, 40, 41), help="Default: 39 with --records, otherwise 38")
    parser.add_argument("--records", type=Path, action="append", default=[], help="One trial folder per run")
    parser.add_argument("--baseline", type=Path, action="append", default=[], help="Previous release trial folder")
    os.umask(0o077)
    args = parser.parse_args()
    try:
        print(build(args.inputs, args.output, records=args.records, baseline=args.baseline, target=args.target),
              NAME + ".zip")
    except (OSError, ValueError, KeyError, offline.Stop) as exc:
        parser.exit(1, f"시연 자료 생성 중단 · {exc}\n")
