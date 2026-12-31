"""Produce one self-contained, instructor-only lesson from the reviewed synthetic test records."""
import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
import os
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/operations/evidence/python-coaching"
SHOTS = "7ff026d4894dab88e52b1772910e04c6930ade1b85c26fc2e62f2df9c4211e46"
REFERENCE = "e535bba9015f24849c9fa98b565a36a09a1e6051309063579c874abed01ade89"


def _checked(path, digest):
    if not path.is_file() or path.resolve() != path or path.stat().st_size > 512 * 1024:
        raise ValueError("검토한 예시 파일을 사용하세요.")
    raw = path.read_bytes()
    if sha256(raw).hexdigest() != digest:
        raise ValueError("시험 기록과 일치하지 않습니다. " + path.name)
    return raw


def render():
    page = (ROOT / "scripts/python_coaching.html").read_text(encoding="utf-8")
    answer = _checked(ROOT / "src/autograde/workshops/python_bicycle/instructor/solution.py", REFERENCE)
    page = page.replace("@@solution@@", escape(answer.decode().rstrip()))
    for line in _checked(EVIDENCE / "SHA256SUMS", SHOTS).decode().splitlines():
        digest, name = line.split("  ")
        if not re.fullmatch(r"[a-z-]+\.png", name):
            raise ValueError("화면 이름을 확인하세요.")
        raw = _checked(EVIDENCE / name, digest)
        key = "@@" + Path(name).stem + "@@"
        if not raw.startswith(b"\x89PNG\r\n\x1a\n") or page.count(key) != 1:
            raise ValueError("화면과 시연 자료를 함께 확인하세요.")
        page = page.replace(key, "data:image/png;base64," + b64encode(raw).decode())
    rules = ["default-src 'none'", "img-src data:", "form-action 'none'", "base-uri 'none'"]
    for tag in ("style", "script"):
        block, = re.findall(fr"<{tag}>(.*?)</{tag}>", page, re.S)
        digest = b64encode(sha256(block.encode()).digest()).decode()
        rules.append(f"{tag}-src 'sha256-{digest}'")
    policy = '<meta http-equiv="Content-Security-Policy" content="' + "; ".join(rules) + '">'
    page = page.replace("@@policy@@", policy)
    if "@@" in page or page.count(policy) != 1:
        raise ValueError("시연 자료가 완성되지 않았습니다.")
    return page.encode()


def build(path, *, check=False):
    data = render()
    if path.suffix != ".html" or path.is_symlink():
        raise ValueError("일반 HTML 파일 경로를 선택하세요.")
    if check:
        if not path.is_file() or path.stat().st_size != len(data) or path.read_bytes() != data:
            raise ValueError("시연 파일을 다시 확인하세요.")
    else:
        with path.open("xb") as f:
            f.write(data)
    return sha256(data).hexdigest()


if __name__ == "__main__":
    os.umask(0o077)
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("path", type=Path)
    cli.add_argument("--check", action="store_true")
    try:
        print(build(**vars(cli.parse_args())))
    except (ValueError, OSError) as error:
        cli.exit(1, f"{error}\n")
