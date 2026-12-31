"""Build the private meeting folder and a separate public-only practice ZIP."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from html import escape
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root / "src")]

from scripts.streak_class import build

EVIDENCE = build.ROOT / "docs/operations/evidence/streak-class-45"
CLASS = "d4722e3617fb099cceb7eb911d865d6cbf618da80999ab005bcdb0a811697956"
CLASS46 = "4548130d424379e3995ba64332fed6b89092b55564d88354ed4c64b12097836e"
HANDOUT46 = "3cecd1d3aaa6205a8505282f9d306dc0e922cb1108db197d49d8cf4d68a2effc"
TRACE = "aac3d88aab6e72b2b662fa20ee3feac170f7c34c3936fed1ba4c70325267294c"
NAME = "Autograde-Python-Streak-R10.49.45"
PUBLIC = "Student-Python-Streak-R10.49.45"
PRIVATE = "Faculty-Only-Python-Streak-R10.49.45"
CAPTIONS = {
    "import-summary": "저장 전 확인 · 기본 설정",
    "validated": "서버 검증 · 기대 점수와 실제 점수",
    "break": "학생 실습 · 세 번째 점수 확인",
    "score-60": "첫 제출 · 테스트 3의 수정 힌트",
    "score-100": "재제출 · 최신 점수와 이전 최고점",
    "comparison": "교수자 조회 · 두 제출의 차이",
    "case-changes": "테스트별 변화",
    "semester": "모의 학생 3명의 학기 정산",
}


def read(filename):
    return (build.HERE / filename).read_text(encoding="utf-8")


def names(target):
    build.server_pin(target)
    return tuple(stem.replace("R10.49.45", f"R10.49.{target}") for stem in (NAME, PUBLIC, PRIVATE))


def capacity(target=45):
    from scripts import field_briefing
    if target == 46:
        from scripts.build_fast_classroom_room import load_measurements
    elif target == 45:
        from scripts.build_recovery_room import load_measurements
    else:
        raise ValueError("지원하지 않는 시연 판입니다.")
    root = build.ROOT / f"scripts/distribution_inputs/classroom-49{target}"
    runs = load_measurements([root / "workers4", root / "workers8"])
    records = {}
    for report in runs:
        edition, arch, workers = field_briefing.identity(report, target=target)
        run = report["runs"][0]["web_capacity"]
        if not (report["synthetic"] and report["passed"] and arch == "aarch64"
                and run["students"] == 20 and run["portal_results"] == run["web_submissions"] == 40):
            raise ValueError("20명 모의 수업의 첫 제출과 재제출 기록을 확인하세요.")
        records[edition, workers] = [run[phase + "_visible_seconds"]["max"] for phase in ("first", "final")]
    if len(records) != 4 or (target == 45 and max(map(max, records.values())) <= 30):
        raise ValueError("제출 회차와 대기 시간 안내를 다시 검토하세요.")
    rows = []
    for edition, label in [("standard","표준"),("google","Google")]:
        for workers in (4,8):
            cells = "".join('<td class="{}">{:.3f}초</td>'.format("slow" if n > 30 else "", n)
                            for n in records[edition, workers])
            rows.append(f'<tr><th scope="row">{label}</th><td>{workers}</td>{cells}</tr>')
    return "".join(rows)


def faculty(target=45):
    portal, filename, pin = EVIDENCE / "portal", "check.json", CLASS
    if target == 46:
        portal, filename, pin = EVIDENCE.parent / "python-fast-class/portal", "standard.json", CLASS46
    record = json.loads(build.verified((portal / filename).read_bytes(), pin))
    if (record["standard_sha256"] != build.server_pin(target) or record["version"] != f"R10.49.{target}"
            or not record["synthetic"] or not record["single_draft"]
            or record["instructor_sha256"] != build.INSTRUCTOR or record["starter_sha256"] != build.STARTER
            or record["browser_practice"] != [2, 3] or record["submissions"] != [60, 100]
            or record["previous_best"] != 60 or record["csv_non_submitters_blank"] != 2):
        raise ValueError("시연 과제와 수업 기록이 다릅니다.")
    rows = capacity(target)
    result = build.once(read("faculty.html"), "@@MEASURE@@", rows)
    if target == 46:
        if record["downloaded_main_py_submitted"] != 2 or not record["temporary_class_removed"]:
            raise ValueError("배포한 파일로 제출과 재제출을 확인하세요.")
        _, public, _ = names(target)
        first, tail = result.split("<aside>")
        _, end = tail.split("</aside>")
        handoff = build.once(read("share.html"), "@@PUBLIC@@", public + ".zip")
        result = first + handoff + end
        result = build.once(result, "R10.49.45 평가판", "R10.49.46 평가판")
        over = rows.count('class="slow"')
        summary = (f"8회 중 {over}회에서 30초를 넘겼습니다." if over else
                   "이번 8회는 모두 30초 이내였습니다. 실제 수업의 대기 시간은 달라질 수 있습니다.")
        result = build.once(result, "30초를 넘긴 회차가 있습니다.", summary)
    for key, caption in CAPTIONS.items():
        if key == "break":
            raw = build.verified((EVIDENCE / "break-1366.png").read_bytes(), TRACE)
        else:
            filename = f"{key}.png"
            raw = build.verified((portal / filename).read_bytes(), record["screenshots"][filename])
        image = ('<figure><img alt="' + escape(caption, quote=True) + '" src="data:image/png;base64,' +
                 b64encode(raw).decode() + '"><figcaption>' + escape(caption) + '</figcaption></figure>')
        result = build.once(result, "@@" + key + "@@", image)

    quiz = build._row("streak", 70)
    samples = json.dumps(dict(attempt=quiz["negative"], revision=quiz["solution"]), ensure_ascii=False)
    result = build.once(result, "@@SAMPLES@@", samples.replace("<", r"\u003c"))
    for suffix, tag in [("css", "style"), ("js", "script")]:
        source = read("faculty." + suffix)
        if target == 46:
            source += "\n" + read("share." + suffix)
            if suffix == "js":
                for name, digest in (("STUDENT", HANDOUT46), ("INSTRUCTOR", build.INSTRUCTOR),
                                     ("STARTER", build.STARTER)):
                    source = build.once(source, "@@" + name + "@@", digest)
        if "</" + tag in source.lower():
            raise ValueError("인라인 코드 태그를 확인하세요.")
        token = suffix.upper()
        result = build.once(result, "@@" + token + "@@", source)
        result = build.once(result, "@@" + token + "HASH@@", build.integrity(source)[7:])
    if re.search(r"@@[\w-]+@@", result):
        raise ValueError("교수자 화면에 채워지지 않은 부분이 있습니다.")
    return result.encode()


def archive(files, folder):
    raw = BytesIO()
    with ZipFile(raw,"w") as z:
        for name, data in sorted(files.items()):
            item = ZipInfo(folder + "/" + name)
            item.create_system = 3
            item.external_attr = 0o100600 << 16
            item.compress_type = ZIP_DEFLATED
            z.writestr(item, data)
    raw.seek(0)
    with ZipFile(raw) as z:
        if z.namelist() != [folder + "/" + n for n in sorted(files)] or any(
                z.read(folder + "/" + n) != data for n, data in files.items()):
            raise ValueError("압축 파일 검증에 실패했습니다.")
    return raw.getvalue()


def pack(server, output, *, version=45):
    folder, public_name, private_name = names(version)
    target = output.absolute()
    if (target.name != folder or os.path.lexists(target)
            or target.parent.resolve(strict=True) != target.parent):
        raise ValueError("새 출력 폴더를 지정하세요. " + folder)
    contents = build.resources(server, version)
    # Explicit allowlist. Never copy a directory containing instructor files.
    public = {key: contents["student/"+key] for key in (build.STUDENT,"starter.zip")}
    handout = archive(public, public_name)
    if version == 46:
        build.verified(handout, HANDOUT46)
    contents["START.html"] = faculty(version)
    if version == 46:
        # A single instructor handoff contains the exact public-only archive
        # to copy. Never ask a lecturer to recompress or select individual files.
        contents[public_name + ".zip"] = handout
    contents["SHA256SUMS"] = "".join(f"{sha256(raw).hexdigest()}  {key}\n"
                                     for key,raw in sorted(contents.items())).encode()
    files = {**contents, public_name+".zip": handout, private_name+".zip": archive(contents,private_name)}
    for stem in (public_name, private_name):
        filename = stem+".zip"
        files[filename+".sha256"] = f"{sha256(files[filename]).hexdigest()}  {filename}\n".encode()
    with TemporaryDirectory(dir=target.parent) as temp:
        stage = Path(temp) / folder
        stage.mkdir(mode=0o700)
        for key, data in sorted(files.items()):
            file = stage / key
            file.parent.mkdir(mode=0o700, exist_ok=True)
            with open(file, "xb", opener=lambda path, mode: os.open(path, mode, 0o600)) as stream:
                stream.write(data)
            build.verified(file.read_bytes(),sha256(data).hexdigest())
        target.mkdir(mode=0o700)
        for item in stage.iterdir():
            item.rename(target/item.name)
    return {key:sha256(data).hexdigest() for key,data in files.items()}


if __name__=="__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--target",choices=(45,46),type=int,default=45)
    parser.add_argument("--server",required=True,type=Path,help="standard.tar.gz from selected release")
    parser.add_argument("--output",required=True,type=Path,help="New versioned Autograde-Python-Streak folder")
    args = parser.parse_args()
    print(json.dumps(pack(args.server,args.output,version=args.target),indent=2))
