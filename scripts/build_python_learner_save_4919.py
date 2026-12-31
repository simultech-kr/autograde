"""Prepare a separate, single-file offline practice ZIP with code-loss protection.

Keep the institution server, its pinned runtime and the original release intact.
Input is the reviewed public R10.49.19 bicycle student ZIP only.
"""
import argparse
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]
try:
    from autograde.python_lab_browser import _DRAFT_SAFEGUARDS, _INDEPENDENT_EXAMPLES, _LEARNER_SAVE, _save_changes
    from installation_review.kit import _read
    from portal_labs import PAGE, _amend
finally:
    del sys.path[:2]

SOURCE_PIN = "4614e32c2702bf38966547076e7cb3868ea5f72842f974c4762d1bbfbb2a8693"
LIMIT = 8 << 20


def revised_page(page: bytes) -> bytes:
    """Reuse the course guards and repin only the outer application script."""
    return _amend(page, (_INDEPENDENT_EXAMPLES, *_DRAFT_SAFEGUARDS, *_save_changes(_LEARNER_SAVE)))


def build(source: Path) -> bytes:
    raw = _read(source.absolute(), LIMIT)
    if sha256(raw).hexdigest() != SOURCE_PIN:
        raise ValueError("R10.49.19의 학생용 자전거 ZIP 원본을 확인하세요.")
    with ZipFile(BytesIO(raw)) as original:
        if original.namelist() != [PAGE] or original.getinfo(PAGE).file_size > 24 << 20:
            raise ValueError("학생용 HTML 한 개가 필요합니다.")
        page = revised_page(original.read(PAGE))
    out = BytesIO()
    with ZipFile(out, "x") as bundle:
        entry = ZipInfo(PAGE)
        entry.create_system = 3
        entry.external_attr = 0o100644 << 16
        bundle.writestr(entry, page, compress_type=ZIP_DEFLATED, compresslevel=6)
    return out.getvalue()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--source", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--output", type=Path)
    modes.add_argument("--check", type=Path)
    args = parser.parse_args()
    target = (args.output or args.check).absolute()
    if target.suffix != ".zip" or target.parent.resolve(strict=True) != target.parent:
        parser.error("실제 폴더 아래 .zip 경로를 선택하세요.")
    try:
        payload = build(args.source)
        if args.check:
            if _read(target, LIMIT) != payload:
                parser.error("학생 연습용 ZIP의 내용이 다릅니다.")
        else:
            with target.open("xb") as out:
                out.write(payload)
    except (ValueError, OSError) as err:
        parser.error(str(err))
    print(sha256(payload).hexdigest(), target.name)


if __name__ == "__main__":
    os.umask(0o077)
    main()
