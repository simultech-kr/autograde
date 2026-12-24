"""Verify recipient boundaries and prepare an unsigned R10.29 institutional handoff."""
from __future__ import annotations

import argparse
from base64 import b64decode
from hashlib import sha256
from html import escape
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "examples/python-workshop/semester")]
from browser_notices import verify_runtime
import instructor_release_handoff as handoff

TEACHER = "Autograde-Python-Teaching.html"
STUDENT = "Autograde-Python-Lab.html"
PINS = {
    "Autograde-Python-Teaching-R10.29.zip": "0b4bbaf7c48eec27db92c98049965526bee8c7cef6b77bdb0589cf98c821b86e",
    TEACHER: "d62d5593f21c28df7444e5b3e3ebc356c6a226eaba763625ca91d47d23e61106",
    "student/Autograde-Python-Lab.zip": "b6a5767fc743a2de0afdf4012c780e472197bf9d246d57718300b5520b5c979f",
    "student/" + STUDENT: "2912379ce3bba6a04cd9d5a811639d3aea78a45630e1fc1adc80ba11c59b506f",
}


def _checked(path, digest):
    with handoff.delivery.CLI["_regular"](path) as (stream, size):
        if not 0 < size < 32 << 20:
            raise ValueError("예상한 배포 파일 크기를 벗어났습니다.")
        raw = stream.read(size + 1)
    if sha256(raw).hexdigest() != digest:
        raise ValueError("검토된 파일과 다릅니다. " + path.name)
    return raw


def _payload(body, marker):
    prefix = f'<script type="application/json" id="{marker}">'.encode()
    if body.count(prefix) != 1:
        raise ValueError("실습 데이터 위치를 확인하세요.")
    return json.loads(body.split(prefix, 1)[1].split(b"</script>", 1)[0])


def _inspect(folder):
    if folder.absolute() != folder.resolve(strict=True):
        raise ValueError("원본 폴더를 직접 지정하세요.")
    for location in (folder, folder / "student"):
        expected = {Path(p).name for p in PINS if (folder / p).parent == location}
        if location == folder:
            expected.update({"student", "SHA256SUMS"})
        if location.is_symlink() or {p.name for p in location.iterdir()} != expected:
            raise ValueError("배포 폴더에 누락되거나 추가된 파일이 있습니다.")
    rows, files = [], {}
    for relative, pin in PINS.items():
        path = folder / relative
        role = "student" if relative.startswith("student/") else "instructor"
        files[path.name] = _checked(path, pin)
        row = handoff._entry(path.name, role, path, release="R10.29")
        if row["sha256"] != pin:
            raise ValueError("검사 중 파일이 바뀌었습니다.")
        rows.append(row)
    sums = "".join(f"{PINS[p]}  {p}\n" for p in (
        TEACHER, "Autograde-Python-Teaching-R10.29.zip", "student/" + STUDENT, "student/Autograde-Python-Lab.zip"))
    _checked(folder / "SHA256SUMS", sha256(sums.encode()).hexdigest())
    for archive, page, names in (
        ("Autograde-Python-Teaching-R10.29.zip", TEACHER, ["START-HERE.txt", TEACHER]),
        ("Autograde-Python-Lab.zip", STUDENT, [STUDENT]),
    ):
        with ZipFile(BytesIO(files[archive])) as z:
            if z.namelist() != names or z.read(page) != files[page]:
                raise ValueError("ZIP의 배포 파일을 확인하세요.")
    exercise = _payload(files[TEACHER], "exercise")
    if b64decode(exercise["lab"], validate=True) != files[STUDENT]:
        raise ValueError("교수자 파일의 공개 자료가 다릅니다.")
    data = _payload(files[STUDENT], "data")
    verify_runtime(data)
    if len(data["notices"]) != 14 or len(data["lessons"]) != 1 or len(data["lessons"][0]["cases"]) != 3:
        raise ValueError("실습실 원본의 고지 또는 예제를 확인하세요.")
    return handoff._encode_manifest(rows), data


def prepare(folder, output):
    folder = folder.absolute()
    output = output.absolute()
    if (output.is_relative_to(folder) or output.parent.resolve(strict=True) != output.parent
            or output.is_symlink() or output.exists()):
        raise ValueError("배포 폴더 밖에 새 검증 폴더를 지정하세요.")
    raw, data = _inspect(folder)
    page = handoff._page(raw, release="R10.29", institution=None,
                         student="학생용 실습 ZIP 또는 HTML만 선택하세요.",
                         instructor="정답이 들어 있는 교수자 전용 ZIP 또는 HTML입니다. 학생에게 전달하지 마세요.")
    page = page.replace("Mac 교수자 앱 R10.29".encode(), "Python 수업 체험 R10.29".encode())
    files = {"delivery.json": raw, "VERIFY.html": page,
             "Autograde-Verify.pyz": handoff.delivery._terminal(raw, False)}
    # Export the exact source references and text viewed in both copies.
    catalog = dict(schema="autograde.python-browser-review.v1", release="R10.29",
                   production_approved=False, license_review_complete=False, publisher_signed=False,
                   python=data["version"], pyodide=data["pyodide"], artifacts=PINS,
                   manifest_sha256=sha256(raw).hexdigest(),
                   runtime={k: sha256(data[k].encode()).hexdigest() for k in ("bridge", "worker")},
                   assets={k: sha256(b64decode(v, validate=True)).hexdigest() for k, v in data["assets"].items()},
                   notices=data["notices"])
    files["review.json"] = json.dumps(catalog, ensure_ascii=False, indent=2, sort_keys=True).encode()
    items = "".join(f'<details><summary>{escape(n["title"])}</summary><p>{escape(n["url"])}</p>'
                    f'<pre>{escape(n["text"])}</pre></details>' for n in data["notices"])
    files["NOTICES.html"] = ("""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>Python 수업 체험 · 실행 환경 고지</title>
<style>:root{color-scheme:light dark}body{font:17px/1.6 system-ui;max-width:900px;margin:5% auto;padding:16px;overflow-wrap:anywhere}
summary{padding:12px 0;cursor:pointer;font-weight:bold}details{border-bottom:1px solid #8293a3}pre{white-space:pre-wrap;font-size:14px}</style>
<h1>Python 수업 체험 R10.29</h1><p>교수자와 학생 파일이 공유하는 실행 환경에서 추출한 고지 원문 14건입니다.
별도 Mac 채점기와 기관 설치본은 이 목록에 포함되지 않습니다. 재배포 권리와 판매 승인은 별도 검토 대상입니다.</p>
<p><a href="review.json">파일별 검증값과 원문</a></p>""" + items + "</html>").encode()
    return handoff.delivery._publish(output, files)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--folder", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(prepare(args.folder, args.output), sort_keys=True))
    except (OSError, KeyError, ValueError) as exc:
        parser.exit(1, f"배포 파일 검증 실패 · {exc}\n")
