"""Make a self-contained .49 UX review page from the approved synthetic captures."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import struct

DOCS = Path(__file__).resolve().parents[1] / "docs/testing"
VIEWS = ("home", "chooser", "course", "assignments", "results", "classroom",
         "student-practice", "student-materials", "student-scores", "operator")


def render():
    page = (DOCS / "portal-lab-release.html").read_text(encoding="utf-8")
    names = [(f"{name}-{width}", width) for name in VIEWS for width in (1366, 375, 320)]
    names.extend((name, 1366) for name in ("queued", "running", "published"))
    images = {}
    for name, width in names:
        key = "assets/portal49/" + name + ".png"
        source = DOCS / key
        if source.resolve(strict=True) != source or not source.is_file() or source.stat().st_size > 1 << 20:
            raise ValueError(key)
        data = source.read_bytes()
        if not data.startswith(b"\x89PNG\r\n\x1a\n") or struct.unpack(">I", data[16:20])[0] != width:
            raise ValueError(f"Unexpected capture format or width for {key}")
        images[key] = "data:image/png;base64," + b64encode(data).decode("ascii")
    edits = [
        ("img-src 'self' file:", "img-src data:"),
        ('<a href="portal-navigation.html#catalog">이전 화면 비교</a>', ""),
        ('src="assets/portal49/assignments-1366.png"', ""),
        ('target="_blank" rel="noopener" href="assets/portal49/assignments-1366.png">원본 크기로 열기 ↗',
         'download>화면 이미지 저장'),
        ("const rows = [", "const images=" + json.dumps(images, separators=(",", ":")) + ";\nconst rows = ["),
        ("el('screen').src=el('original').href=source;",
         "el('original').download=source.split('/').pop();\n"
         "  el('screen').src=el('original').href=images[source];"),
    ]
    for before, after in edits:
        if page.count(before) != 1:
            raise ValueError("Review page changed. Check the offline layout.")
        page = page.replace(before, after)
    return page.encode("utf-8")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    path = parser.parse_args().output
    content = render()
    with path.open("xb") as stream:
        stream.write(content)
    print(sha256(content).hexdigest(), path.name)
