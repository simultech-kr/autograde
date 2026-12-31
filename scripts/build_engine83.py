"""Assemble the offline Ubuntu classroom grading engine supplement, separate from .62."""
import argparse
from base64 import b64encode
from hashlib import sha256
from html import escape
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))

from scripts.build_compact_portal import archive
from scripts.institution_receiving import receive
from scripts.qa_files import _read, _cli_path, _require
from scripts import engine83

NAME = "Autograde-Engine-R10.49.62"
TOOL = NAME + ".pyz"
SOURCE = HERE / "grading/engine83"
SERVICE = "autograde-grader.service"
GUIDE = HERE.parent / "docs/operations/engine-62.md"
STEPS = ("check", "service", "prepare", "connect", "stop")


def bundle():
    files = {"scripts/__init__.py": b"", "scripts/delivery_signature/__init__.py": b"",
             "__main__.py": b"from scripts.engine83 import main\nraise SystemExit(main())\n"}
    for stem in ("delivery_signature/verify", "qa_files", "engine83_media", "engine83"):
        files[f"scripts/{stem}.py"] = _read(HERE / f"{stem}.py", 64 << 10)
    return archive(files)


def inline(text):
    # The small subset used by our operator manual. No HTML or remote embeds.
    safe = re.sub(r"\[([^]]+)\]\((https://(?:docs\.docker\.com|manpages\.ubuntu\.com)/[a-zA-Z0-9_./#-]+)\)",
                  r'<a href="\2" rel="noreferrer">\1</a>', escape(text))
    safe = re.sub(r"`([^`]+)`", r"<code>\1</code>", safe)
    return re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", safe)


def block(text):
    if text.startswith("```sh\n") and text.endswith("\n```"):
        return '<pre tabindex="0">' + escape(text[6:-4]) + '</pre>'
    if text.startswith("### "):
        return "<h3>" + inline(text[4:]) + "</h3>"
    if text.startswith("- "):
        items = "".join("<li>" + inline(item) + "</li>" for item in text[2:].split("\n- "))
        return "<ul>" + items + "</ul>"
    _require("```" not in text and "\n" not in text, "운영 안내의 문단을 확인하세요.")
    return "<p>" + inline(text) + "</p>"


def page(manual):
    heading, *parts = manual.decode("utf-8").strip().split("\n## ")
    title, intro = heading.strip().split("\n\n")
    _require(len(parts) == len(STEPS) and title == "# 임시 채점 엔진 운영", "운영 안내의 단계를 확인하세요.")
    sections = [part.strip().split("\n\n") for part in parts]

    def link(index, text, kind):
        return f'<a class="{kind}" href="#{STEPS[index]}">{text}</a>'

    nav, pages = [], []
    for i, (label, *items) in enumerate(sections):
        name = escape(label)
        nav.append(link(i, f'<b>0{i+1}</b> {name}', 'step'))
        earlier = link(i-1, "← " + escape(sections[i-1][0]), "back") if i else ""
        later = (i+1) % len(STEPS)
        following = link(later, escape(sections[later][0]) + " →" if later else "처음으로 ↑", "next")
        pages.append(f'<article id="{STEPS[i]}" aria-labelledby="step{i}">'
                     f'<div class="eyebrow">단계 {i+1} / {len(STEPS)}</div>'
                     f'<h2 tabindex="-1" id="step{i}">{name}</h2>'
                     + "\n".join(block(item) for item in items)
                     + f'<div class="pager">{earlier}{following}</div></article>')
    script = _read(SOURCE / "guide.js", 8 << 10).decode().replace("\r\n", "\n")
    pin = b64encode(sha256(script.encode()).digest()).decode()
    template = _read(SOURCE / "guide.html", 32 << 10).decode()
    for key, value in (("CSP", pin), ("SCRIPT", script), ("INTRO", inline(intro)),
                       ("NAV", "".join(nav)), ("PAGES", "\n".join(pages))):
        token = f"@@{key}@@"
        _require(template.count(token) == 1, "운영 화면의 구성을 확인하세요.")
        template = template.replace(token, value)
    return template.encode()


def package():
    config = _read(SOURCE / "daemon.json", 4096)
    service = _read(SOURCE / SERVICE, 8192)
    _require(sha256(config).hexdigest() == engine83.CONFIG_SHA
             and sha256(service).hexdigest() == "8944c7ced5db92421f1bcccb886af794fc700f1d5734a6fc2767dbc006f28f2f",
             "전용 엔진과 서비스의 검증된 설정이 아닙니다.")
    manual = _read(GUIDE, 64 << 10)
    files = {TOOL: bundle(), SERVICE: service, "daemon.json": config, "README.md": manual,
             "START.html": page(manual)}
    files["SHA256SUMS"] = "".join(f"{sha256(value).hexdigest()}  {key}\n"
                                  for key, value in sorted(files.items())).encode()
    return files


def publish(directory, *, check):
    _require(directory.is_absolute() and directory.resolve() == directory and directory.is_dir(),
             "출력 상위 폴더는 링크 없는 실제 경로로 지정하세요.")
    dest, files = directory / NAME, package()
    if not check:
        dest.mkdir(mode=0o700)
        for name, data in files.items():
            receive._write(dest / name, data)
    _require(dest.resolve(strict=True) == dest and {p.name for p in dest.iterdir()} == files.keys()
             and all(_read(dest / name, 1 << 20) == data for name, data in files.items()),
             "배포 파일의 이름·크기 또는 내용이 원본과 다릅니다.")
    return dict(package=NAME, files={k: sha256(v).hexdigest() for k, v in sorted(files.items())},
                bytes=sum(map(len, files.values())), production_approved=False)


def main():
    parser = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--output", type=_cli_path, required=True, help="Existing parent directory")
    parser.add_argument("--check", action="store_true", help="Compare only, never write")
    args = parser.parse_args()
    try:
        result = publish(args.output, check=args.check)
    except (OSError, ValueError, RuntimeError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
