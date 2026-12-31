"""Produce one offline faculty HTML using only reviewed mock-class screenshots and Python answers."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import stat


HERE = Path(__file__).resolve().parent
EXAMPLES = HERE.parent / "src/autograde/workshops/python_bicycle/instructor"
ANSWERS = {
    "partial.py": "b33e4bdeed80d7cfc354081c41e2c64fd617cee7dd6e380f356edc7c35e3755d",
    "solution.py": "e535bba9015f24849c9fa98b565a36a09a1e6051309063579c874abed01ade89",
}
# Capture provenance is per rehearsal. Review the image content and update
# this allowlist intentionally, so arbitrary screenshots cannot enter a handout.
CAPTURES = {
    "desk": ("desk-1366", "1445bac7fad5e7bdb2a750d80074c60924fe6fe3a050a6ff220c0a340894d333"),
    "compose": ("compose", "ac9b282b3c320f2e58be96939f12a25d67cbf99297341cb1bc084a46c00aa50f"),
    "confirm": ("confirm", "66a06bf91a04bda9a623e534dac49abdb02d991a824bc0ed4e6806ab5ce7be8f"),
    "student": ("student", "500da50b210f1ecaa22b9cb781b284892f17048a6229f155a51be4debdb0a64e"),
    "editor": ("guided-correction", "69085c85241107f1fc645949110854229c3a8a94079d897c62c24c3154ca117d"),
    "followup": ("followup-1366", "220b6a2e1b4a904652dfd9b5d630345080f3bbe7d38da834d21e32a50a457bce"),
    "diff": ("followup-comparison", "53754e5878eca60f5920d3886e035c4edb504b60b09f8569f341cc9607b25c48"),
}


def checked(path, expected):
    info = path.lstat()
    if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or info.st_size > 3 << 20
            or path.resolve(strict=True) != path.absolute()):
        raise ValueError(f"원본 파일 경로를 확인하세요. {path.name}")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"승인된 모의 수업 자료와 다릅니다. {path.name}")
    return raw


def render(screens):
    images = {}
    for key, (name, pin) in CAPTURES.items():
        png = checked(screens / (name + ".png"), pin)
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError(name)
        images[key] = "data:image/png;base64," + b64encode(png).decode("ascii")
    answers = [escape(checked(EXAMPLES / n, pin).decode().split("\n\n")[0]) for n, pin in ANSWERS.items()]
    extra = "    if extra_minutes % 10 != 0:\n        blocks += 1"
    if answers[1].count(extra) != 1 or answers[1].replace(extra + "\n", "") != answers[0]:
        raise ValueError("시연할 두 줄을 확인하세요.")
    page = (HERE / "faculty_tryout/python-feedback-demo.html").read_text(encoding="utf-8")
    page = page.replace("@@FIRST@@", answers[0]).replace("@@FIXED@@", answers[1].replace(extra, f"<mark>{extra}</mark>"))
    page = page.replace("@@SHOTS@@", json.dumps(images, separators=(",", ":")))
    script = page.split("<script>")[1].split("</script>")[0]
    page = page.replace("@@SCRIPT@@", b64encode(sha256(script.encode()).digest()).decode("ascii"))
    if "@@" in page or page.count("<script>") != 1 or page.count("</script>") != 1:
        raise ValueError("체험 화면 템플릿을 확인하세요.")
    return page.encode()


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--screens", type=Path, required=True)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--output", type=Path)
    modes.add_argument("--check", type=Path)
    args = parser.parse_args()
    data = render(args.screens)
    digest = sha256(data).hexdigest()
    if args.check:
        checked(args.check, digest)
    else:
        if args.output.parent.resolve(strict=True) != args.output.parent.absolute() or args.output.suffix != ".html":
            raise ValueError("새 HTML 파일을 저장할 위치를 확인하세요.")
        with args.output.open("xb") as output:
            output.write(data)
    print(digest, (args.check or args.output).name)


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
