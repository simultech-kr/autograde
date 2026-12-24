"""Build a standalone, offline Python lesson editor for instructors, using only the release tree."""
from __future__ import annotations

import argparse
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "src"))
try:
    from autograde.python_faculty import render
finally:
    sys.path.pop(0)


def build(output: Path):
    data = render()
    output = output.absolute()
    if output.suffix.lower() != ".html" or output.parent.resolve(strict=True) != output.parent:
        raise ValueError("실제 폴더에 저장할 HTML 파일 이름을 지정하세요.")
    with os.fdopen(os.open(output, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as out:
        out.write(data)
    return dict(sha256=sha256(data).hexdigest(), bytes=len(data), instructor_only=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="교수자용 Python 수업 준비 페이지를 만듭니다.", allow_abbrev=False)
    parser.add_argument("--output", type=Path, required=True)
    try:
        print(json.dumps(build(parser.parse_args().output)))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
