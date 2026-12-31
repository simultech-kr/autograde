"""Render the three reviewed Korean runbooks without remote fonts or a JS library."""
from html import escape
import json
from pathlib import Path
import re

from scripts.qa_files import _read, _require


def inline(text):
    text = escape(text)
    return re.sub(r"`([^`]+)`|\*\*([^*]+)\*\*",
                  lambda match: f"<code>{match[1]}</code>" if match[1] else f"<strong>{match[2]}</strong>", text)


def article(section, doc):
    parts, links = [], []
    blocks = doc.strip().split("\n\n")
    while blocks:
        block = blocks.pop(0).strip()
        if block.startswith("```bash\n"):
            while blocks and not block.endswith("\n```"):
                block += "\n\n" + blocks.pop(0)
            _require(block.endswith("\n```"), "Shell example is incomplete")
            body = escape(block.split("\n", 1)[1].removesuffix("\n```"))
            parts.append('<div class="command"><div><span>Bash</span><button class="copy" type="button">'
                         '명령 복사</button></div><pre tabindex="0"><code>' + body + '</code></pre></div>')
        elif block.startswith("# "):
            parts.append('<h1 tabindex="-1">' + inline(block[2:]) + '</h1>')
        elif block.startswith(("## ", "### ")):
            title = inline(block.split(" ", 1)[1])
            key = f"{section}-{len(links) + 1}"
            links.append(f'<a href="#{key}">{title}</a>')
            parts.append(f'<h2 id="{key}" tabindex="-1">{title}</h2>')
        elif block.startswith("| "):
            table = []
            for i, line in enumerate(block.splitlines()):
                if i == 1:
                    _require(line.startswith("| ---"), "Table header is missing")
                    continue
                tag = "th" if not i else "td"
                cells = "".join(f"<{tag}>{inline(cell.strip())}</{tag}>" for cell in line[1:-1].split("|"))
                table.append("<tr>" + cells + "</tr>")
            parts.append('<div class="table"><table>' + "".join(table) + '</table></div>')
        elif block.startswith(("- ", "1. ")):
            tag = "ul" if block.startswith("- ") else "ol"
            items = "".join("<li>" + inline(re.sub(r"^(?:-|\d+\.) ", "", line)) + "</li>" for line in block.splitlines())
            parts.append(f"<{tag}>{items}</{tag}>")
        elif block:
            parts.append("<p>" + inline(block) + "</p>")
    _require(len(links) > 0 and all("```" not in part for part in parts), "Missing runbook sections")
    return (f'<article id="{section}" class="guide">' + parts[0] +
            '<nav class="steps" aria-label="이 절차의 순서">' + "".join(links) + "</nav>" +
            "".join(parts[1:]) + '<a class="back" href="#' + section + '">절차 처음으로 ↑</a></article>')


def render(sections, release, archives):
    source = _read(Path(__file__).with_name("operations_start.html"), 65536).decode()
    for pattern, value in (("@RELEASE@", escape(release)), ("@PINS@", json.dumps(archives, sort_keys=True)),
                           ("@GUIDES@", "".join(article(k, v) for k, v in sections.items()))):
        _require(source.count(pattern) == 1, "Review the runbook template")
        source = source.replace(pattern, value)
    return source.encode()
