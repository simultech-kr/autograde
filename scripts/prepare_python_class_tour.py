"""Bundle the six recorded classroom scenes for one offline presentation."""
from argparse import ArgumentParser
from base64 import b64encode
from pathlib import Path
import re

FOLDER = Path(__file__).resolve().parents[1] / "docs/operations/evidence/python-first-class-drafts"
SCREENS = (
    "activation-needed-1366.png", "autosave-saved.png", "student-feedback.png",
    "student-score-100.png", "../python-sections-live/teacher-comparison.png",
)


def document():
    content = (FOLDER / "index.html").read_text(encoding="utf-8")
    images = re.findall(r'<img src="([^"]+)"', content)
    if tuple(images) != SCREENS:
        raise ValueError("Review the five classroom screenshots before sharing.")
    for name in SCREENS:
        file = FOLDER / name
        if file.is_symlink() or not file.resolve().is_relative_to(FOLDER.parent) or file.stat().st_size > 500_000:
            raise ValueError("Unexpected classroom screenshot")
        data = file.read_bytes()
        if not data.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Expected PNG")
        content = content.replace(f'src="{name}"', 'src="data:image/png;base64,' + b64encode(data).decode("ascii") + '"')
    return content.replace("img-src file: data:", "img-src data:")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    target = parser.parse_args().destination
    if target.suffix != ".html":
        parser.error("Use a new .html file.")
    result = document()
    with target.open("x", encoding="utf-8") as stream:
        stream.write(result)
