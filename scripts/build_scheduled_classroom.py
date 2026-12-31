"""Assemble the reviewed R10.49.5 teaching, public practice and server handoffs."""
import argparse
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
DOCS = HERE.parent / "docs" / "operations"
sys.path.insert(0, str(HERE.parent))
try:
    from scripts import prepare_offline_classroom as offline, python_web_rehearsal as web
finally:
    sys.path.pop(0)

TEACHING = "Autograde-Python-Teaching-R10.49.5-Instructor-Only.zip"
SERVER = "Autograde-Python-Institution-R10.49.5.zip"
PRACTICE = "Autograde-Python-Practice-Addition.zip"
LAB = "Autograde-Python-Lab.html"
# Only these synthetic inputs have been cleared for the evaluation kit.
AUTHORING = "5d917d5a818e5ef63d214fb6fed3c6d2259f08fb651ad1e414f5f79996166411"
LESSON = "d07f1bfa90492357783ff694c84ecd39c29408cbea0003c2b47985f2be457b6a"
PUBLIC = "4d8affec780216eb7593bf3cbe742079114695c66287f924dc4f6ec4d0c2a49b"
PREVIOUS = "f32f3669a6cbc6046dc24213e2dbc6e39441c24f69018c4fa8dbe91350f048c8"
RECORDS = {
    "standard": "16fe75981ab9010746fbe3f0a0c9bc490a2ae884e98e90298c5820b3c1f38f30",
    "google": "3d91c12f69ff8983126638f175687451ac58c2d5417d00564ab5f1fa3dc80b38",
}


def read(path, pin, limit_mb=1):
    raw = offline.local(path, limit_mb << 20)
    if sha256(raw).hexdigest() != pin:
        raise ValueError(f"검토한 시험 원본과 다릅니다. {path.name}")
    return raw


def guide():
    text = (DOCS / "python-r1049-5.md").read_text(encoding="utf-8")
    text = text.replace("[출제 키트 안내](python-authoring-kit.md)", "출제 키트의 첫 화면")
    return text.replace("[Mac 10.49.4](python-mac-1049-4.md)", "Mac 10.49.4")


def teaching(args, public):
    evidence = read(args.screens / "lesson.json", LESSON)
    data = json.loads(evidence)
    files = {"START.html": (HERE / "faculty_tryout/python-reservation.html").read_bytes(),
             "README.md": guide().split("## 전산 담당자용 신규 설치 점검")[0].rstrip().encode() + b"\n",
             "screens/lesson.json": evidence,
             "instructor-only/Autograde-Instructor-Python.zip": read(args.lesson, data["author_zip_sha256"])}
    for name, digest in data["screens"].items():
        files["screens/" + name] = read(args.screens / name, digest)
    with ZipFile(BytesIO(read(args.authoring, AUTHORING, 16))) as kit:
        for name in kit.namelist():
            files["authoring/" + name] = kit.read(name)
    with ZipFile(BytesIO(public)) as student:
        if student.namelist() != [LAB]:
            raise ValueError("학생용 묶음의 구성 오류")
        files["practice/" + LAB] = student.read(LAB)
    return files


def reviewed_class(folder, edition, *, release="R10.49.5", records=RECORDS):
    label = release + "-" + edition
    if offline.reviewed_release(folder)[0] != label:
        raise ValueError("설치판과 시험 결과의 조합을 확인하세요.")
    pins = offline.WEB_RELEASES[label]
    kit = read(folder / offline.KIT, pins.kit, 16)
    wrapper = read(folder / offline.WEB, pins.wrapper)
    with ZipFile(BytesIO(wrapper)) as archive:
        template = archive.read("ubuntu_rehearsal_report.html").decode()
    record, = folder.glob("Autograde-Web-*/classroom-20.json")
    raw = read(record, records[edition])
    profile = dict(release=web.EDITIONS[pins.kit], arch="arm64", image_platform="linux/arm64",
                   workers=8, kit_sha256=pins.kit, runner_sha256=pins.checker,
                   image_sha256=web.host.IMAGES["arm64"], require_stages=True,
                   require_restore=pins.restore, require_guidance=pins.guidance, guidance={})
    passed, page = web.report.render(record, profile, template, 0)
    if not passed or page.encode() != record.with_suffix(".html").read_bytes():
        raise ValueError("모의 수업 기록과 결과 화면이 일치하지 않습니다.")
    return {f"{edition}/{name}": data for name, data in (
        (offline.KIT, kit), (offline.WEB, wrapper),
        ("classroom-20.json", raw), ("classroom-20.html", page.encode()))}


def server(args):
    steps = (DOCS / "python-offline-classroom.md").read_text(encoding="utf-8")
    steps = steps.split("## 이전 R10.47")[0].strip() + "\n"
    steps = steps.split("## ", 1)[0] + steps[steps.index("## R10.49.5 신규 설치"):]
    steps = steps.replace("[설치 및 시연 안내](python-r1049-5.md)", "[설치 및 시연 안내](README.md)")
    start, end = steps.index("1. R10.49.5"), steps.index(" 설치 서버의 운영체제")
    steps = steps[:start] + "1. R10.49.5 ZIP을 새 폴더에 풉니다." + steps[end:]
    files = {"README.md": guide().encode(), "OFFLINE.md": steps.encode(),
             "prepare_offline_classroom.py": (HERE / "prepare_offline_classroom.py").read_bytes()}
    for edition in RECORDS:
        files.update(reviewed_class(args.candidate / edition, edition))
    return {**files, **graders(args.previous, PREVIOUS)}


def graders(path, pin):
    files = {}
    with ZipFile(BytesIO(read(path, pin, 128))) as previous:
        for arch, expected in web.host.GRADERS.items():
            path = f"{arch}/Autograde-Python-Grader-linux-{arch}.pyz"
            files[path] = previous.read(path)
            if sha256(files[path]).hexdigest() != expected:
                raise ValueError(f"{arch} 채점기 불일치")
            files[f"{arch}/GRADER.md"] = previous.read(f"{arch}/GRADER.md")
    return files


def checksums(files):
    return "".join(f"{sha256(files[name]).hexdigest()}  {name}\n" for name in sorted(files)).encode()


def pack(path, files):
    with ZipFile(path, "x") as archive:
        for name, data in sorted({**files, "SHA256SUMS": checksums(files)}.items()):
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            compressed = name.endswith((".gz", ".zip", ".pyz", ".png"))
            archive.writestr(info, data, compress_type=ZIP_STORED if compressed else ZIP_DEFLATED)


def build(args):
    target = offline._new(args.output)
    public = read(args.practice, PUBLIC, 8)
    lessons = teaching(args, public)
    installation = server(args)
    with TemporaryDirectory(dir=target.parent) as tmp:
        stage = Path(tmp) / "handoff"
        stage.mkdir(mode=0o700)
        pack(stage / TEACHING, lessons)
        pack(stage / SERVER, installation)
        handoff = {PRACTICE: public, "README.md": installation["README.md"]}
        handoff.update({"teaching/" + k: v for k, v in lessons.items()})
        handoff.update({"evidence/" + k: v for k, v in installation.items() if "/classroom-20." in k})
        for name, data in handoff.items():
            path = stage / name
            path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            path.write_bytes(data)
        (stage / "SHA256SUMS").write_bytes(checksums({
            **handoff, SERVER: (stage / SERVER).read_bytes(), TEACHING: (stage / TEACHING).read_bytes()}))
        stage.rename(offline._new(target))


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ("candidate", "screens", "lesson", "practice", "authoring", "previous", "output"):
        parser.add_argument("--" + option, required=True, type=Path)
    return parser.parse_args()


if __name__ == "__main__":
    build(parse_args())
