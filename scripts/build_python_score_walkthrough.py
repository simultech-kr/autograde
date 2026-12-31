"""Bundle only the five reviewed, synthetic panels of test_institution_bulk_class."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re
import struct

PANELS = ("review", "result-1", "result-2", "result-3", "teacher")
TEMPLATE = Path(__file__).with_name("python_score_walkthrough.html")


def render(folder, *, trial=False):
    folder = Path(folder).absolute()
    if folder.resolve(strict=True) != folder or {p.name for p in folder.iterdir()} != {f"{key}.png" for key in PANELS}:
        raise ValueError("합성 분반 시험에서 생성한 화면 5개만 사용하세요.")
    template = TEMPLATE.read_text(encoding="utf-8")
    if trial:
        # Keep already issued handouts reproducible. A rehearsal must never
        # label fresh score captures as evidence for the historical release.
        footer = "<footer>Autograde R10.49.25"
        if template.count(footer) != 1:
            raise ValueError("시연 화면의 버전 표기를 확인하세요.")
        template = template.replace(footer, "<footer>Autograde Python 수업 시험판")
    for key in PANELS:
        path = folder / f"{key}.png"
        if path.is_symlink() or not path.is_file() or path.stat().st_nlink != 1 or path.stat().st_size > 2 << 20:
            raise ValueError(f"원본 PNG 파일을 확인하세요. {path.name}")
        png = path.read_bytes()
        if not (png.startswith(b"\x89PNG\r\n\x1a\n\0\0\0\rIHDR") and png.endswith(b"\0\0\0\0IEND\xaeB\x60\x82")
                and len(png) >= 67 and all(0 < n <= 4096 for n in struct.unpack_from(">II", png, 16))):
            raise ValueError(f"화면 크기와 형식을 확인하세요. {path.name}")
        marker = f"@@{key}@@"
        if template.count(marker) != 1:
            raise ValueError(f"시연 이미지 위치를 확인하세요. {key}")
        template = template.replace(marker, b64encode(png).decode("ascii"))
    style, = re.findall(r"<style>(.*?)</style>", template, re.S)
    template = template.replace("@@style@@", b64encode(sha256(style.encode()).digest()).decode("ascii"))
    if "@@" in template or "<script" in template:
        raise ValueError("시연 화면의 구성과 외부 의존성을 확인하세요.")
    return template.encode("utf-8")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--panels", required=True, type=Path, help="Reviewed, synthetic panels directory")
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--trial", action="store_true", help="새 시험 설치본에서 캡처한 화면으로 표시")
    args = parser.parse_args()
    try:
        result = render(args.panels, trial=args.trial)
        if args.output.suffix != ".html" or args.output.parent.resolve(strict=True) != args.output.absolute().parent:
            raise ValueError("실제 폴더의 새 HTML 파일을 지정하세요.")
        with args.output.open("xb") as stream:
            stream.write(result)
        print(sha256(result).hexdigest())
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
