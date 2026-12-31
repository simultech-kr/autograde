"""Build or verify the offline handover from the two verified Ubuntu relocation receipts."""
from argparse import ArgumentParser
from hashlib import sha256
from html import escape
import json
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests/isolated/classroom_vm"))
import check_relocation as trial
from scripts.institution_receiving.receive import _write
from scripts.portal_update.progress_release import COMMITS, INSTALLERS
from scripts.qa_files import _cli_path, _read, _require

# Keep the issued offline guide independent of later online upgrade advice.
DOC = ROOT / "scripts/portal_installer/relocation-98d4db2c0858.ko.md"
WEB = ROOT / "scripts/portal_installer/relocation.html"
RESULTS = ROOT / "docs/testing/assets/seat112"
STEPS = ("전환 조건", "원본 백업", "최신 사본", "교체 장비", "복원 직전", "수업 재개", "오류 대응")


def inline(text):
    parts = re.split(r"(`[^`]+`|\*\*[^*]+\*\*)", text)
    return "".join("<code>" + escape(s[1:-1]) + "</code>" if s.startswith("`")
                   else "<strong>" + escape(s[2:-2]) + "</strong>" if s.startswith("**")
                   else escape(s) for s in parts)


def render(body, template):
    """Only headings, paragraphs and shell examples. Treat all source as plain text."""
    parts = body.strip().split("\n\n")
    _require(len(parts) >= 4 and parts[3].startswith("## "), "Expected step 1 after the guide overview")
    title, label, overview, *blocks = parts
    _require(title.startswith("# ") and len(title.splitlines()) == 1, "Check guide title")
    sections, commands = [], []
    for part in blocks:
        if part.startswith("## "):
            i = len(sections) + 1
            _require(part.startswith(f"## {i}. "), "Check guide sequence")
            sections.append([f'<section id="step{i}" tabindex="-1"><h2>{escape(part[3:])}</h2>'])
        elif part.startswith("```bash\n") and part.endswith("\n```"):
            commands.append(part[8:-4])
            sections[-1].append('<pre tabindex="0"><code>' + escape(commands[-1]) + "</code></pre>")
        else:
            _require("```" not in part, "Unsupported Markdown")
            sections[-1].append("<p>" + inline(part) + "</p>")
    _require(len(sections) == len(STEPS) and len(commands) == 12, "Review steps and command blocks")
    links = "".join(f'<a href="#step{i}"><b>{i}</b>{text}</a>' for i, text in enumerate(STEPS, 1))
    article = "\n".join("\n".join(section) + "</section>" for section in sections)
    for slot, value in {"TITLE": escape(title[2:]), "LABEL": inline(label), "INTRO": inline(overview),
                        "NAV": links, "STEPS": article}.items():
        tag = "@" + slot + "@"
        _require(tag in template, "Missing template slot")
        template = template.replace(tag, value)
    return template.encode()


def files(media, kit):
    docs = _read(DOC, 64 << 10)
    code = _read(trial.vm.CODES[-1], 64 << 10)
    _require(COMMITS[2][:12].encode() in docs, "Check release")
    for edition in trial.RELEASE:
        result = trial.verify(media, kit, edition, RESULTS / (edition + ".json"))
        _require(sha256(code).hexdigest() == result["operator_sha256"]
                 and INSTALLERS[edition, 2].encode() in docs, "Check inspector and server digest")
    content = {"README.ko.md": docs, "relocation.py": code,
               "START.html": render(docs.decode(), _read(WEB, 64 << 10).decode())}
    content["SHA256SUMS"] = "".join(sha256(raw).hexdigest() + "  " + name + "\n"
                                    for name, raw in sorted(content.items())).encode()
    issued = json.loads(_read(RESULTS / "delivery.json", 4096))
    _require({name: sha256(raw).hexdigest() for name, raw in content.items()} == issued["files"],
             "Check handover files against the issued 98d4db2c0858 release")
    return content


def deliver(path, content, verify_only):
    _require(path.parent.resolve(strict=True) == path.parent and path.name not in ("", ".", ".."),
             "Select an ordinary directory")
    if not verify_only:
        path.mkdir(mode=0o700)
        for name, raw in content.items():
            _write(path / name, raw)
    _require(path.resolve(strict=True) == path and {p.name for p in path.iterdir()} == set(content)
             and all(_read(path / name, 128 << 10) == data for name, data in content.items()),
             "Check the four handover files")


def main():
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("media", "kit"):
        parser.add_argument("--" + name, type=_cli_path, required=True)
    dest = parser.add_mutually_exclusive_group(required=True)
    for flag in ("output", "verify"):
        dest.add_argument("--" + flag, type=_cli_path)
    args = parser.parse_args()
    if not __debug__ or not sys.flags.isolated or not sys.flags.no_site:
        parser.error("Use python3.12 -ISB")
    content = files(args.media, args.kit)
    deliver(args.verify or args.output, content, bool(args.verify))
    print("SHA256SUMS", sha256(content["SHA256SUMS"]).hexdigest())


if __name__ == "__main__":
    main()
