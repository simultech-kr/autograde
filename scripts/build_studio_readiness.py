"""Reproduce the detached R10.49.25 pre-class kit from the exact reviewed .24 kit."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts.build_python_acceptance import _archive
from scripts.build_studio_restore import REPLACEMENTS


NAME = "Autograde-Classroom-Readiness-R10.49.25.zip"
PROBE = "check_classroom_readiness.py"
ENGINE = "Autograde-Rehearse.pyz"
SCHEMA = b"autograde.classroom-readiness.r10.49.25.v1"
BASE_PIN = "07102b0d53af9225a30327efcb8df9210a8b9b2e40df552dcec8521dbc9085ce"
PROBE_PIN = "515b047d7cf326ba539d0bbd60122d73eef83078016b61031f38659c2270fc8a"
ENGINE_PIN = "8affbbc45f1f348c95f82459ff4b503490f5dde5ae683b52049f8fce17cebb63"
KIT_PIN = "ef657c88f0bc9f0a684ac27b49c656376d62f0157547fbd036ce70832e6e7b96"


def _read(path: Path) -> bytes:
    path = Path(os.path.abspath(path))
    if (path.resolve() != path or not path.is_file() or path.stat().st_nlink != 1
            or not 0 < path.stat().st_size < 1 << 20):
        raise ValueError("실제 경로의 검토한 일반 파일을 확인하세요.")
    with path.open("rb") as stream:
        return stream.read(1 << 20)


def _templates(base):
    if base is None:
        if sha256(_read(Path(__file__).resolve().with_name(PROBE))).hexdigest() != PROBE_PIN:
            raise ValueError("점검 명령의 원본을 확인하세요.")
        from scripts import build_classroom_readiness as prior
        raw = _archive(prior.files())
    else:
        raw = _read(base)
    if sha256(raw).hexdigest() != BASE_PIN:
        raise ValueError("승인된 R10.49.24 수업 준비 점검 ZIP을 확인하세요.")
    # Never import or execute a supplied archive, even after matching the pin.
    with ZipFile(BytesIO(raw)) as archive:
        return {name: archive.read(name) for name in (PROBE, ENGINE, "START.html", "README.md")}


def _replace(data, before, after, count=1):
    if data.count(before) != count:
        raise ValueError("검토한 점검 도구의 문구와 버전을 확인하세요.")
    return data.replace(before, after)


def _script_hash(page):
    script, = re.findall(rb"<script>(.*?)</script>", page, re.S)
    return b"script-src 'sha256-" + b64encode(sha256(script).digest()) + b"'"


def files(base=None):
    entries = _templates(base)
    if sha256(entries[ENGINE]).hexdigest() != ENGINE_PIN:
        raise ValueError("승인된 Autograde-Rehearse.pyz를 사용하세요.")
    previous = _script_hash(entries["START.html"])
    for name, labels, schemas in ((PROBE, 5, 1), ("START.html", 3, 2), ("README.md", 3, 0)):
        data = _replace(entries[name], b"R10.49.24", b"R10.49.25", labels)
        if schemas:
            # A stale successful .24 JSON report must not turn the new reader green.
            data = _replace(data, b"autograde.classroom-readiness.v1", SCHEMA, schemas)
        if name == PROBE:
            for old, new, count in REPLACEMENTS[1:]:
                data = _replace(data, old, new, count)
        elif name == "START.html":
            data = _replace(data, previous, _script_hash(data))
        else:
            data = _replace(data, "## 1. 수업 전에".encode(), (
                "이 판의 점검 JSON은 같은 판의 START.html에서 여세요. 예전 결과는 다시 점검한 뒤 교체하세요. "
                "실채점 점검은 100점 기준 합성 예제를 사용합니다. 120점 자전거 완성본의 공개 여부와 "
                "학생별 제출 상태는 해당 과제에서 확인하세요.\n\n## 1. 수업 전에").encode())
        entries[name] = data
    entries["SHA256SUMS"] = "".join(f"{sha256(data).hexdigest()}  {name}\n"
                                    for name, data in sorted(entries.items())).encode()
    return entries


def build(output: Path, *, base=None, check=False):
    folder = Path(os.path.abspath(output))
    if folder.resolve() != folder:
        raise ValueError("실제 출력 폴더 경로를 사용하세요.")
    items = files(base)
    items[NAME] = _archive(items)
    if sha256(items[NAME]).hexdigest() != KIT_PIN:
        raise ValueError("검토한 R10.49.25 점검 ZIP과 다릅니다.")
    if check:
        if not folder.is_dir() or {item.name for item in folder.iterdir()} != set(items):
            raise ValueError("점검 폴더의 파일 구성이 다릅니다.")
    else:
        folder.mkdir(mode=0o700)
        for name, data in items.items():
            with os.fdopen(os.open(folder / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb") as stream:
                stream.write(data)
    for name, data in items.items():
        if _read(folder / name) != data:
            raise ValueError(f"저장한 점검 파일이 다릅니다. {name}")
    return KIT_PIN


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--base", type=Path, help="Reviewed R10.49.24 readiness ZIP instead of rebuilding it")
    parser.add_argument("--output", type=Path, required=True, help="New folder for the ZIP and five files")
    parser.add_argument("--check", action="store_true", help="Compare existing results without changing them")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(build(args.output, base=args.base, check=args.check))
    except FileExistsError:
        parser.error("기존 폴더는 변경하지 않습니다. --check로 확인하세요.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
