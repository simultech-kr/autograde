"""One self-contained professor walkthrough using only the issued student app and synthetic captures."""
from argparse import ArgumentParser
from base64 import b64encode
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import zlib

HERE = Path(__file__).resolve().parent
EVIDENCE = HERE.parents[1] / "docs/operations/evidence/python-fast-class/portal"
STUDENT = "cd65dd721b422df8d01ba26d7867876a28983cd620bd304327e3be18e2a6418d"
RECORD = "4548130d424379e3995ba64332fed6b89092b55564d88354ed4c64b12097836e"
SCREENS = {"FIRST": "score-60.png", "SECOND": "score-100.png", "FACULTY": "semester.png"}


def encode(data):
    return b64encode(data).decode("ascii")


def pinned(path, digest):
    if not path.is_file() or path.is_symlink() or path.stat().st_size > 20 << 20:
        raise ValueError("학생용 파일과 캡처 경로를 확인하세요.")
    data = path.read_bytes()
    if sha256(data).hexdigest() != digest:
        raise ValueError("검증된 학생용 원본과 시험 분반의 캡처만 사용할 수 있습니다.")
    return data


def build(student, out):
    if out.suffix != ".html" or out.parent.resolve(strict=True) != out.absolute().parent:
        raise ValueError("새 HTML 파일 경로를 사용하세요.")
    raw = pinned(student, STUDENT)
    record = json.loads(pinned(EVIDENCE / "standard.json", RECORD))
    if not (record["synthetic"] is True and record["private_io_visible"] is False
            and record["version"] == "R10.49.46" and record["submissions"] == [60, 100]
            and record["previous_best"] == 60 and record["csv_non_submitters_blank"] == 2):
        raise ValueError("모의 분반의 시험 기록을 확인하세요.")
    script = (HERE / "showcase.js").read_text(encoding="utf8").replace("@@SHA@@", STUDENT)
    style = (HERE / "showcase.css").read_text(encoding="utf8")
    csp = re.search(r'Content-Security-Policy" content="([^"]+)"', raw[:1024].decode("utf8", errors="ignore"))[1]
    for kind, resource in (("style", style), ("script", script)):
        csp = csp.replace(kind+"-src ",kind+"-src 'sha256-"+encode(sha256(resource.encode()).digest())+"' ")
    csp = csp.rstrip(";") + "; img-src data:"
    # The student document retains its own stricter CSP and origin isolation.
    payload = zlib.compress(raw, level=6, wbits=31)
    if gzip.decompress(payload) != raw:
        raise ValueError("실습 원본과 압축 내용이 다릅니다.")
    html = (HERE / "index.html").read_text(encoding="utf8")
    values = dict(POLICY=csp, HTML=encode(payload), JS=script, STYLE=style)
    for tag, filename in SCREENS.items():
        values[tag] = "data:image/png;base64," + encode(pinned(EVIDENCE / filename, record["screenshots"][filename]))
    for tag, value in values.items():
        key = f"@@{tag}@@"
        if html.count(key) != 1:
            raise ValueError(key)
        html = html.replace(key, value)
    encoded = html.encode("utf-8")
    with out.open("xb") as stream:
        stream.write(encoded)
    return sha256(encoded).hexdigest()


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--student", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    print(build(args.student, args.output), args.output.name, sep="  ")
