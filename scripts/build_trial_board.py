"""Build the same offline teaching board for classroom projection and stand-alone browsers."""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent / "portal_trial"


def board_bytes():
    html = (HERE / "teaching_board.html").read_text(encoding="utf-8")
    examples = (HERE / "teaching_examples.js").read_text(encoding="utf-8")
    if html.count("@@EXAMPLES@@") != 1 or re.search(r"</script", examples, re.I):
        raise ValueError("수업용 예시 파일을 확인하세요.")
    html = html.replace("@@EXAMPLES@@", examples)
    for tag in ("script", "style"):
        raw, = re.findall("<" + tag + ">(.*?)</" + tag + ">", html, re.S)
        if html.count("@@" + tag + "@@") != 1:
            raise ValueError("수업용 화면의 실행 정책을 확인하세요.")
        pin = b64encode(sha256(raw.encode()).digest()).decode()
        html = html.replace("@@" + tag + "@@", pin)
    return html.encode()


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", required=True, type=Path)
    output = parser.parse_args().output
    if output.suffix.lower() != ".html":
        parser.error("새 HTML 파일 경로를 지정하세요.")
    data = board_bytes()
    with output.open("xb") as f:
        f.write(data)
    print(sha256(data).hexdigest(), output.name)


if __name__ == "__main__":
    main()
