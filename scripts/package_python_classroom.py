"""Freeze a verified portable teaching trial by recipient. No signing keys or school data."""
import argparse
from base64 import b64decode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import build_python_term_delivery as kit
import semester_notice_followup as mac

RELEASE = "R10.26"
ARCHIVE = "Autograde-Python-Classroom-R10.26.zip"
ZIP_PIN = "a722e384b35ab11a3c6a84b5c123565a214c77a5d9b7a9c2fd48551d88147d0e"
START = "Autograde-Python-Classroom-R10.26.html"
PAGE_PIN = "96d822aa79350b87478372ddbcd021fd63ae203679d2798a161c4c3307f9542b"
REPORT = mac.NAME + ".zip"
STUDENTS = kit.semester.STUDENTS


def _trusted(path, pin, maximum):
    with kit.semester.regular(path) as (stream, size):
        if not 0 < size <= maximum:
            raise ValueError("예상한 파일 크기를 벗어났습니다.")
        raw = stream.read(size + 1)
    if len(raw) != size or sha256(raw).hexdigest() != pin:
        raise ValueError("검토한 원본과 다릅니다. " + path.name)
    return raw


def _open_classroom(path):
    # Authenticate the whole ZIP before touching ZIP metadata, JSON or base64.
    source = _trusted(path, ZIP_PIN, 16 << 20)
    with ZipFile(BytesIO(source)) as archive:
        html = kit._read_member(archive, "교수자용-수업시작.html", PAGE_PIN)
    return source, html


def _students(html):
    data = json.loads(html.split(b'<script type="application/json" id="data">')[1].split(b"</script>")[0])
    body = b64decode(data["publicBody"], validate=True)
    for name, entry in zip(STUDENTS, data["lessons"], strict=True):
        row = entry["handout"]
        content = b64decode(row["start"], validate=True) + body + b64decode(row["end"], validate=True)
        if name != row["name"] or name != f'Autograde-Python-{entry["key"]}.zip' or sha256(content).hexdigest() != row["digest"]:
            raise ValueError("실습 회차와 배포 파일을 확인하세요.")
        yield name, content


def _verification(root, html):
    roles = {"instructor": {ARCHIVE: ZIP_PIN, START: PAGE_PIN},
             "student": {name: sha256(contents).hexdigest() for name,contents in _students(html)},
             "institution": {REPORT: mac.DELIVERY_PIN}}
    rows = []
    for role, entries in roles.items():
        kit._exact(root / role, entries)
        for name, pin in entries.items():
            item = kit.handoff._entry(name, role, root / role / name, release="R10.23" if name == REPORT else RELEASE)
            if item["sha256"] != pin:
                raise ValueError("수령 대상과 파일을 확인하세요. " + name)
            rows.append(item)
    raw = kit.handoff._encode_manifest(rows)
    page = kit.handoff._page(raw, release=RELEASE,
                            student="받은 회차의 학생용 ZIP을 선택하세요.",
                            instructor="교수자용 수업 ZIP 또는 원본 HTML을 선택하세요. 학생에게 전달하지 마세요.",
                            institution="Mac IDE 구성요소 검토 기록 ZIP을 선택하세요.")
    page = page.replace(f"Mac 교수자 앱 {RELEASE}".encode(), f"Python 강의실 {RELEASE}".encode())
    return {"delivery.json": raw, "VERIFY.html": page, "Autograde-Verify.pyz": kit.handoff.delivery._terminal(raw,False)}


def check(folder):
    root = folder.absolute()
    kit._exact(root, ("student","instructor","institution","verification"))
    html = _trusted(root / "instructor" / START, PAGE_PIN, 32 << 20)
    tools = _verification(root, html)
    kit._exact(root / "verification", tools)
    for name, raw in tools.items():
        kit._compare(root / "verification" / name, raw)
    return dict(release=RELEASE, artifacts=len(json.loads(tools["delivery.json"])["artifacts"]),
                manifest_sha256=sha256(tools["delivery.json"]).hexdigest(), production_approved=False)


def build(output, classroom, evidence):
    output = output.absolute()
    if output.parent.resolve(strict=True) != output.parent or os.path.lexists(output):
        raise ValueError("링크를 거치지 않는 새 폴더를 지정하세요.")
    zip_bytes, html = _open_classroom(classroom.absolute())
    report = _trusted(evidence.absolute(),mac.DELIVERY_PIN,1 << 20)
    with TemporaryDirectory(dir=output.parent, prefix=".classroom-") as tmp:
        stage = Path(tmp) / "delivery"
        stage.mkdir(mode=0o700)
        for role in ("instructor","student","institution","verification"):
            (stage/role).mkdir(mode=0o700)
        kit._write(stage / "instructor" / ARCHIVE,zip_bytes)
        kit._write(stage / "instructor" / START,html)
        kit._write(stage / "institution" / REPORT,report)
        for name, body in _students(html):
            kit._write(stage / "student" / name,body)
        for name, raw in _verification(stage,html).items():
            kit._write(stage / "verification" / name,raw)
        result = check(stage)
        if os.path.lexists(output):
            raise ValueError("같은 위치에 기존 폴더가 있습니다.")
        stage.rename(output)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("output", "classroom", "evidence", "check"):
        parser.add_argument("--" + flag,type=Path)
    args = parser.parse_args()
    inputs = args.output,args.classroom,args.evidence
    if (args.check and any(inputs)) or (not args.check and not all(inputs)):
        parser.error("Use --output, --classroom and --evidence together or --check on its own")
    os.umask(0o077)
    try:
        print(json.dumps(check(args.check) if args.check else build(*inputs)))
    except (ValueError, OSError, BadZipFile, KeyError) as err:
        parser.exit(1, f"자료 묶음 확인 실패 · {err}\n")
