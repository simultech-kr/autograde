"""Build the offline operator page for the reviewed R10.49.39 maintenance package."""
import argparse
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import stat
from zipfile import ZipFile

ARCHIVE = "Autograde-Python-Update-R10.49.39.zip"
ARCHIVE_BYTES = 20_271_808
ARCHIVE_SHA256 = "02e2495b890bdf703c70992af4e50a30e56632a5b09d8fb7fbcfa53a28fb9c36"
TEMPLATE = Path(__file__).resolve().with_name("performance_start.html")


def instructions(manual: str) -> dict[str, str]:
    """Read only the initial checks and the single-edition unpack command from the approved README."""
    def first_block(heading: str, marker: str) -> str:
        sections = re.split(r"(?m)(?=^#{2,3} )", manual)
        matches = [part for part in sections if re.match(r"^#{2,3} " + re.escape(heading) + r"(?: |\n)", part)]
        block = re.search(r"^```bash\n(.*?)\n^```$", matches[0], re.S | re.M) if len(matches) == 1 else None
        if block is None or marker not in block[1]:
            raise ValueError(f"README.md에서 {heading} 명령을 확인하세요.")
        return block[1]

    unpack = first_block("A.", "kit=server/standard.tar.gz")
    if not unpack.startswith("kit=server/standard.tar.gz\n(\n"):
        raise ValueError("처음 설치 명령을 확인하세요.")
    return {
        "verify": first_block("준비", "sha256sum -c SHA256SUMS"),
        "unpack": unpack.split("\n", 1)[1],
        "plan": first_block("B1.", 'maintain.py --root "$root" upgrade-plan'),
        "proxy": first_block("B4.", 'proxy-review.py --root "$root"'),
    }


def render(manual: str) -> bytes:
    page = TEMPLATE.read_text(encoding="utf-8")
    commands = json.dumps(instructions(manual), ensure_ascii=False).replace("<", "\\u003c")

    def fill(key: str, value: str) -> None:
        nonlocal page
        token = f"%%{key}%%"
        if page.count(token) != 1:
            raise ValueError("안내서 서식이 변경되었습니다.")
        page = page.replace(token, value)

    fill("ARCHIVE", ARCHIVE)
    fill("BYTES", str(ARCHIVE_BYTES))
    fill("SHA256", ARCHIVE_SHA256)
    fill("COMMANDS", commands)
    for tag in ("script", "style"):
        matches = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
        if len(matches) != 1:
            raise ValueError("안내서의 스크립트와 스타일을 확인하세요.")
        fill(tag.upper() + "_PIN", b64encode(sha256(matches[0].encode()).digest()).decode())
    if "%%" in page:
        raise ValueError("안내서에 미완성 영역이 있습니다.")
    return page.encode("utf-8")


def build(archive: Path, output: Path) -> str:
    if output.suffix.lower() != ".html" or os.path.lexists(output):
        raise ValueError("아직 없는 .html 파일명을 지정하세요.")
    info = archive.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size != ARCHIVE_BYTES:
        raise ValueError("R10.49.39 갱신 ZIP 원본과 크기를 확인하세요.")
    with archive.open("rb") as source:
        data = source.read(ARCHIVE_BYTES + 1)
        if not os.path.samestat(info, os.fstat(source.fileno())) or sha256(data).hexdigest() != ARCHIVE_SHA256:
            raise ValueError("R10.49.39 갱신 ZIP의 SHA-256이 다릅니다.")
    with ZipFile(BytesIO(data)) as kit:
        page = render(kit.read("README.md").decode("utf-8"))
    with output.open("xb") as target:
        target.write(page)
    return sha256(page).hexdigest()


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
