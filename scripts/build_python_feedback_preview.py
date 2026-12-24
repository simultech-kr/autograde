"""Render the offline Python feedback lesson with reviewed synthetic screens."""
from __future__ import annotations

import argparse
import base64
import hashlib
from pathlib import Path


# Only the reviewed synthetic classroom screens may be embedded. Never include
# instructor captures, temporary credentials or arbitrary local browser history.
SCREENS = {
    "FIRST": ("first-public-feedback.png", "77764f491665dec0542fcb393950c9cc871b459c68f847842b7156213b76a22f"),
    "SECOND": ("second-public-feedback.png", "962bb12eae01de358dfeaa5b753eb3b6042ccbf63a7f162509fd6f246b656bfd"),
    "SCORES": ("score-comparison.png", "f9b0f48a399eb1105fd6123c9a185a727f064400234f1df71c60b883e193ccd2"),
}


def render(screens: Path) -> str:
    page = Path(__file__).with_name("python_feedback_preview.html").read_text(encoding="utf-8")
    for key, (filename, expected) in SCREENS.items():
        path = screens / filename
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 1_000_000:
            raise ValueError(f"Expected synthetic screenshot {filename}")
        data = path.read_bytes()
        marker = f"@{key}@"
        if hashlib.sha256(data).hexdigest() != expected or page.count(marker) != 1:
            raise ValueError(f"Review synthetic screenshot and template for {filename}")
        page = page.replace(marker, "data:image/png;base64," + base64.b64encode(data).decode("ascii"))
    return page


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--screens", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    html = render(args.screens)
    with args.output.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(html)
