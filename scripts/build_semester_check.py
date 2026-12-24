"""Package the portable semester checker with optional purpose-built public examples."""
import argparse
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
try:
    from autograde.semester_check import _compose
finally:
    sys.path.pop(0)

# Only the reviewed three-student class from tests/isolated/check_large_semester.py
# --size sample may appear in a portable demo. No real gradebook is accepted.
SAMPLES = {
    "latest.csv": "e6308c810919186424a87eb53980701518063faeda386dc13e306b3bc81021e5",
    "latest.zip": "cf579f0142d103287f28be735bb80caf26e7927f36c42bf00f94d6569fc27815",
    "best.csv": "20668d488dba9ee95f56c98908aeb1f61d72804969d1cdc68fb34ee830c3dd1e",
    "best.zip": "cabc4c669be808e5815f448b1318e5961a5fe9cfb0a6bf0131e8b830de3e090e"
}


def render(example_dir=None):
    if example_dir is None:
        return _compose({})
    examples = {}
    for name, digest in SAMPLES.items():
        path = (example_dir / name).absolute()
        if path.resolve(strict=True) != path or not path.is_file() or path.stat().st_nlink != 1:
            raise ValueError("모의 분반 원본 파일을 확인하세요.")
        with path.open('rb') as stream:
            raw = stream.read(16385)
        if sha256(raw).hexdigest() != digest:
            raise ValueError("검토된 모의 분반 자료만 시연에 사용할 수 있습니다.")
        examples[name] = b64encode(raw).decode("ascii")
    return _compose({"examples": examples})


def build(output, example_dir=None):
    output = output.absolute()
    if output.suffix != '.html' or output.parent.resolve(strict=True) != output.parent or os.path.lexists(output):
        raise ValueError('기존 폴더 안에 새 HTML 경로를 지정하세요.')
    data = render(example_dir)
    with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
        stream.write(data)
    return dict(bytes=len(data), sha256=sha256(data).hexdigest(), examples=example_dir is not None,
                production_approved=False)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="학기 과제 정산용 오프라인 대조 도구 만들기")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--examples", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(build(args.output, args.examples)))
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
