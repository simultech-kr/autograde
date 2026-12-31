"""A reproducible, new-install-only handoff with a standalone faculty walkthrough."""
import argparse
import hashlib
import html
import os
from pathlib import Path
import re
import sys
import tempfile
import zipfile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from scripts import prepare_python_class_tour as tour
from scripts.python_source_4930 import PRACTICE


NAME = "Autograde-Python-Setup-" + PRACTICE.version
PINS = {
    "CHECK.json": "df07e4a2003541fc62bb48d8f8c80e6ca31aec83ffef70f3613818c5c9a5592d",
    "README.md": "f42fb7d4a600890f0cdd0df7772e55f225467fa53299480539afeacfbce98c5a",
    **{f"server/{name}.tar.gz": pin for name, (_, pin) in PRACTICE.archives.items()},
}
RECOVERY = {
    "python_source_4930.py": "63c61ee85db096759a62c494c2c20b3674bfa55eb5abe3f0b35da17d556fc538",
    PRACTICE.baseline: PRACTICE.baseline_sha256,
}
PREPARE = "bash prepare.sh standard"


def pin(path, expected):
    if (path.resolve(strict=True) != path or not path.is_file()
            or path.stat().st_size > 12 << 20 or path.stat().st_nlink != 1):
        raise ValueError("Expected one local release file: " + path.name)
    data = path.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Unreviewed release file: " + path.name)
    return data


def instructions(guide):
    """Render only the headings, numbered steps and paragraphs in the pinned guide."""
    def inline(text):
        text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", html.escape(text))
        return re.sub(r"`([^`]+)`", r"<code>\1</code>", text)

    chapters = guide.split("\n## ")[1:]
    if len(chapters) != 6:
        raise ValueError("Review the six classroom steps")
    result = []
    for i, chapter in enumerate(chapters, 1):
        title, body = chapter.split("\n", 1)
        result.append(f"<details><summary>{i}. {html.escape(title)}</summary>")
        for block in body.strip().split("\n\n"):
            if block.startswith("1. "):
                steps = re.split(r"(?m)^\d+\. ", block)[1:]
                result.append("<ol>" + "".join(f"<li>{inline(s.strip())}</li>" for s in steps) + "</ol>")
            else:
                result.append("<p>" + inline(block.strip()) + "</p>")
        result.append("</details>")
    return "\n".join(result)


def assemble(folder):
    folder = folder.absolute()
    files = {name: pin(folder / name, sha) for name, sha in PINS.items()}
    scripts = ROOT / "scripts"
    files.update({"recovery/" + name: pin(scripts / name, sha) for name, sha in RECOVERY.items()})
    guide = (ROOT / "docs/operations/python-source-1049-41.md").read_text(encoding="utf-8")
    guide = guide.replace("../../scripts/", "").replace("[R10.49.40](python-source-1049-40.md)", "R10.49.40")
    guide = guide.replace('$HOME/Downloads/Autograde-Python-Institution-R10.49.41/server', '$(cd .. && pwd -P)/server')
    if "$(cd .. && pwd -P)/server" not in guide or "](../" in guide:
        raise ValueError("Review portable recovery instructions")
    files["recovery/RECOVER.md"] = guide.encode()
    files["prepare.sh"] = (scripts / "prepare_python_classroom.sh").read_bytes()
    files["Python-Class.html"] = tour.document().encode()
    start = (scripts / "classroom_install_start.html").read_text(encoding="utf-8")
    if start.count("__PREPARE__") != 1 or start.count("__GUIDE__") != 1 or PRACTICE.version not in start:
        raise ValueError("Unexpected new-install instructions")
    # The raw distribution's first two steps are handled by the setup page.
    intro, first, rest = files["README.md"].decode().split("\n## ", 2)
    heading, _, install = first.partition("\n")
    _, anchor, remaining = install.partition("3. `Autograde-Institution-Python/START-HERE.md`")
    if not anchor:
        raise ValueError("Review the packaged installation path")
    first = (
        heading + "\n\n1. 위에서 **새 시험 장비에 설치 파일 준비**를 한 번만 진행하세요. "
        "`prepare.sh`가 파일 검증을 마쳤다면 다시 압축을 풀 필요가 없습니다.\n"
        "2. 출력된 `installation/Autograde-Institution-Python/START-HERE.md`" + remaining
    )
    start = start.replace("__GUIDE__", instructions("\n## ".join([intro, first, rest])))
    files["START.html"] = start.replace("__PREPARE__", html.escape(PREPARE, quote=False)).encode()
    files["SHA256SUMS"] = "".join(
        f"{hashlib.sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    ).encode()
    return files


def pack(folder, output):
    output = output.absolute()
    if (output.name != NAME + ".zip" or output.parent.resolve(strict=True) != output.parent
            or os.path.lexists(output)):
        raise ValueError("Use a new file named " + NAME + ".zip")
    files = assemble(folder)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        archive = Path(tmp) / output.name
        with zipfile.ZipFile(archive, "x") as z:
            for name, payload in sorted(files.items()):
                item = zipfile.ZipInfo(NAME + "/" + name)
                item.create_system = 3
                item.external_attr = 0o100600 << 16
                item.compress_type = zipfile.ZIP_STORED if name.endswith(".gz") else zipfile.ZIP_DEFLATED
                z.writestr(item, payload)
        with zipfile.ZipFile(archive) as z:
            if (z.namelist() != [NAME + "/" + name for name in sorted(files)] or
                    any(z.read(NAME + "/" + name) != data for name, data in files.items())):
                raise ValueError("The completed package differs from reviewed inputs")
        archive.chmod(0o600)
        os.link(archive, output)
    return hashlib.sha256(output.read_bytes()).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--server", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        print(pack(args.server, args.output), args.output.name, sep="  ")
    except (ValueError, OSError) as error:
        parser.error(str(error))
