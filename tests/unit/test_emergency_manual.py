"""Verify the standalone operator guide with the exact Markdown inputs packaged for technicians."""
from base64 import b64encode
from hashlib import sha256
from html import unescape
import os
import re
import shutil
import subprocess
from textwrap import dedent

import pytest

if os.name != "posix":
    pytest.skip("Ubuntu recovery toolkit", allow_module_level=True)

from scripts import build_ubuntu_emergency as kit
from scripts.portal_installer.emergency_manual import render


@pytest.fixture(scope="module")
def manual():
    docs = kit.manuals()
    data = render(docs, kit.BOARD, kit.PAGE)
    assert data == render(dict(reversed(list(docs.items()))), kit.BOARD, kit.PAGE)
    return data.decode()


def test_only_local_links_and_hashed_styles(manual):
    css, = re.findall(r"<style>(.*?)</style>", manual, re.S)
    assert "style-src 'sha256-" + b64encode(sha256(css.encode()).digest()).decode() + "'" in manual
    assert "default-src 'none'" in manual and "base-uri 'none'" in manual and "form-action 'none'" in manual
    assert "@media print" in css and "prefers-color-scheme:dark" in css
    assert not re.search(r"<(?:script|iframe|img|form|base|link)\b|\b(?:src|style)=|@import|url\(", manual)
    ids = re.findall(r' id="([^"]+)"', manual)
    assert len(ids) == len(set(ids))
    targets = {unescape(value) for value in re.findall(r' href="([^"]+)"', manual)}
    assert {href for href in targets if not href.startswith("#")} == {
        kit.PAGE, "restore.html", "readiness.html", "receive.html", "handover.html",
    }
    assert all(href[1:] in ids for href in targets if href.startswith("#"))
    assert all(f"#{name}" in targets for name in ("intake", "replacement", "recovery", "home"))
    assert 'id="open-checklist" href="' + kit.PAGE + '"' in manual
    assert "autograde-new/START.html" in manual


def test_links_land_on_corresponding_steps(manual):
    articles = dict(re.findall(r'<article id="([a-z]+)"[^>]+>(.*?)</article>', manual, re.S))
    assert set(articles) == {"recovery", "replacement", "intake"}
    assert not any(token in manual for token in ("```", "**", "]("))
    assert re.search(r'<a href="#replacement-3">복원 대기 설치</a>', articles["recovery"])
    assert re.search(r'<a href="#intake-2">기관 수령 가이드</a>', articles["recovery"])
    assert re.search(r'<a href="#replacement-5">비공개 모의 수업 절차</a>', articles["recovery"])
    assert '<a href="#recovery-2">' in articles["intake"]
    assert '<a href="#recovery-2">' in articles["replacement"]
    assert '<a href="#recovery-6">' in articles["replacement"]
    for key, body in articles.items():
        headings = re.findall(r'<h3 id="([^"]+)"[^>]*>([^<]+)</h3>', body)
        for index, (anchor, title) in enumerate(headings, 1):
            assert anchor == f"{key}-{index}"
            assert f'<a href="#{anchor}">{title}</a>' in body
    assert "<ol start=\"3\">" in articles["replacement"]
    assert "<th scope=\"col\">" in manual


def test_executable_examples_unchanged(manual):
    scripts = [unescape(block) for block in re.findall(r"<pre[^>]*><code>(.*?)</code></pre>", manual, re.S)]
    source = kit.manuals()
    expected = []
    for name in ("README.md", "REPLACEMENT.md", "INTAKE.md"):
        examples = re.findall(r"^( *)```bash\n(.*?)\n\1```$", source[name].decode(), re.S | re.M)
        expected.extend(dedent(body) for _, body in examples)
    assert len(scripts) >= 31 and scripts == expected
    bash = shutil.which("bash")
    if bash:
        for command in scripts:
            subprocess.run([bash, "--noprofile", "--norc", "-n"], input=command.encode(), check=True,
                           env={"PATH": "/bin:/usr/bin"}, timeout=10)


def test_preserve_commands_and_escape_markup():
    docs = kit.manuals()
    command = '# comment\nprintf "%s" "<secret>&$value"\n    echo next'
    docs["README.md"] += ("\n```bash\n" + command + "\n```\n\n<script>alert('!')</script>\n").encode()
    html = render(docs, kit.BOARD, kit.PAGE).decode()
    assert "<secret>" not in html and "<script>" not in html
    assert command in unescape(html) and "&lt;script&gt;" in html


@pytest.mark.parametrize("damage", [
    "missing", "duplicate", "open-fence", "bad-table", "wrong-indent", "wrong-version", "external-page",
    "file:///tmp/private", "https://example.invalid", "javascript:alert(1)",
    "../readiness.html", "REPLACEMENT.md#없는-절차", "receive.html?key=value", "restore.html#wrong",
])
def test_reject_uncertain_instructions(damage):
    docs = kit.manuals()
    release, page = kit.BOARD, kit.PAGE
    if damage == "missing":
        del docs["INTAKE.md"]
    elif damage == "duplicate":
        docs["README.md"] += b"\n# Second main title\n"
    elif damage == "open-fence":
        docs["README.md"] += b"\n```bash\nexit 0"
    elif damage == "bad-table":
        docs["README.md"] += b"\n| A | B |\n| --- | --- |\n| a |\n"
    elif damage == "wrong-indent":
        docs["README.md"] += b"\n  ```bash\ncommand\n  ```\n"
    elif damage == "wrong-version":
        release = "0" * 12
    elif damage == "external-page":
        page = "https://example.invalid"
    else:
        docs["README.md"] += f"\n[링크]({damage})\n".encode()
    with pytest.raises(ValueError):
        render(docs, release, page)
