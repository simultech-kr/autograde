"""Build the standalone offline operator page for the reviewed R10.49.38 ZIP."""
import argparse
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import stat
from zipfile import ZipFile

ARCHIVE = "Autograde-Python-Update-R10.49.38.zip"
ARCHIVE_BYTES = 20_267_390
ARCHIVE_SHA256 = "85edacc1b717345a8c3714cf3be082cf6b1c81b4429f7add2a729f35c66a854c"
TEMPLATE = Path(__file__).resolve().with_name("publication_start.html")


def _replace(page: str, token: str, value: str) -> str:
    if page.count(token) != 1:
        raise ValueError("안내서 서식이 변경되었습니다.")
    return page.replace(token, value)


def build(archive: Path, output: Path) -> str:
    """Verify the exact reviewed bytes before producing any HTML or opening output."""
    if output.suffix.lower() != ".html" or os.path.lexists(output):
        raise ValueError("아직 없는 .html 파일명을 지정하세요.")
    info = archive.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size != ARCHIVE_BYTES:
        raise ValueError("R10.49.38 갱신 ZIP 원본과 크기를 확인하세요.")
    with archive.open("rb") as source:
        data = source.read(ARCHIVE_BYTES + 1)
        if not os.path.samestat(info, os.fstat(source.fileno())) or sha256(data).hexdigest() != ARCHIVE_SHA256:
            raise ValueError("R10.49.38 갱신 ZIP의 SHA-256이 다릅니다.")
    page = TEMPLATE.read_text(encoding="utf-8")
    page = _replace(page, "%%ARCHIVE%%", ARCHIVE)
    page = _replace(page, "%%BYTES%%", str(ARCHIVE_BYTES))
    page = _replace(page, "%%SHA256%%", ARCHIVE_SHA256)
    # Show exactly the published instructions with the selected edition already set.
    with ZipFile(BytesIO(data)) as kit:
        manual = kit.read("README.md").decode("utf-8")
    block = manual.split("## A. 처음 설치\n", 1)[1].split("```bash\n", 1)[1].split("\n```", 1)[0]
    first, unpack = block.split("\n", 1)
    if first != "kit=server/standard.tar.gz" or not unpack.startswith("(\n"):
        raise ValueError("처음 설치 명령을 확인하세요.")
    page = _replace(page, "%%UNPACK%%", json.dumps(unpack))
    for tag in ("script", "style"):
        if page.count(f"<{tag}>") != 1 or page.count(f"</{tag}>") != 1:
            raise ValueError("안내서의 스크립트와 스타일을 확인하세요.")
        code = page.split(f"<{tag}>")[1].split(f"</{tag}>")[0].encode()
        pin = b64encode(sha256(code).digest()).decode("ascii")
        page = _replace(page, "%%" + tag.upper() + "_PIN%%", pin)
    if "%%" in page:
        raise ValueError("안내서에 미완성 영역이 있습니다.")
    data = page.encode("utf-8")
    with output.open("xb") as target:
        target.write(data)
    return sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--archive", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        digest = build(args.archive, args.output)
    except (ValueError, OSError) as error:
        parser.error(str(error))
    print(digest, args.output.name)


if __name__ == "__main__":
    os.umask(0o077)
    main()
