"""Produce a self-contained, read-only instructor walkthrough from approved test captures."""
import argparse
from base64 import b64encode
from hashlib import sha256
from pathlib import Path

# These four image fingerprints identify only the reviewed synthetic standard
# classroom. Never automatically include images or student data from a server.
CAPTURES = {
    "review": "55350117b8bec20ca1f40ed749f1fb2373b6697b4c0bf07939b8226856e0c18f",
    "feedback": "5946ed6e3800795bc5ed3cecd24b272d6630965d255214a8895cf5eec4446fb7",
    "result-2": "0ce10d42bc9513396e72971d740b12c57f51158ad9f76f54d7f7a70f857b43b5",
    "teacher": "f21064ae324fcfe09b0ad133482e8c5aec0955db75aca33dec252394393d38a6",
}
TEMPLATE = Path(__file__).with_name("python_feedback_walkthrough.html")


def render(folder):
    folder = Path(folder).absolute()
    if folder.resolve(strict=True) != folder:
        raise ValueError("원본 캡처 폴더를 선택하세요.")
    html = TEMPLATE.read_text(encoding="utf-8")
    for name, expected in CAPTURES.items():
        path = folder / (name + ".png")
        marker = "{{" + name + "}}"
        if (not path.is_file() or path.is_symlink() or path.stat().st_nlink != 1
                or path.stat().st_size > 200_000 or html.count(marker) != 1):
            raise ValueError(f"검토한 화면이 필요합니다. {name}")
        raw = path.read_bytes()
        if sha256(raw).hexdigest() != expected:
            raise ValueError(f"합성 수업의 검토한 캡처와 다릅니다. {name}")
        html = html.replace(marker, "data:image/png;base64," + b64encode(raw).decode("ascii"))
    return html.encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("panels", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    data = render(args.panels)
    if args.check:
        if args.output.is_symlink() or not args.output.is_file() or args.output.read_bytes() != data:
            parser.error("시연 자료와 원본 캡처가 일치하지 않습니다.")
    else:
        with args.output.open("xb") as out:
            out.write(data)
    print(sha256(data).hexdigest())


if __name__ == "__main__":
    main()
