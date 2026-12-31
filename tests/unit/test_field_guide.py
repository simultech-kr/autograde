"""Check the offline guide against the Ubuntu field checker command contract."""
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
import re
import shlex

import pytest

from scripts.portal_installer.field_guide import render


TOOLS = {"arm64": "c" * 64, "amd64": "1" * 64}
ARCHIVES = {"google": "a" * 64, "standard": "9" * 64}


class Guide(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.ids, self.links, self.radios, self.commands = set(), set(), set(), {}
        self.policy = self.code = None
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        item = dict(attrs)
        assert len(item) == len(attrs)
        assert tag not in {"script", "iframe", "link", "form", "img", "object", "embed", "base"}
        assert not any(k.startswith("on") or k in {"src", "srcset", "style"} for k in item)
        if "id" in item:
            assert item["id"] not in self.ids
            self.ids.add(item["id"])
        if "href" in item:
            assert tag == "a" and item["href"].startswith("#")
            self.links.add(item["href"][1:])
        if tag == "meta" and "http-equiv" in item:
            assert self.policy is None and item["http-equiv"] == "Content-Security-Policy"
            self.policy = item["content"]
        if tag == "input":
            assert item["type"] == "radio" and "checked" not in item and item["id"] == item["value"]
            self.radios.add((item["name"], item["value"]))
        if tag == "code" and "data-step" in item:
            self.code = (item["data-arch"], item["data-edition"], item["data-step"], item.get("data-image"))
            assert self.code not in self.commands
            self.commands[self.code] = ""

    def handle_endtag(self, tag):
        if tag == "code":
            self.code = None

    def handle_data(self, data):
        if self.code:
            self.commands[self.code] += data


def test_auditable_offline_guide():
    page = render(TOOLS, ARCHIVES)
    assert page == render(dict(reversed(TOOLS.items())), dict(reversed(ARCHIVES.items())))
    assert len(page) < 64 << 10
    style, = re.findall(rb"<style>(.*?)</style>", page, re.S)
    digest = b64encode(sha256(style).digest()).decode()
    body = page.decode()
    guide = Guide(body)
    assert guide.policy == (f"default-src 'none'; style-src 'sha256-{digest}'; "
                            "base-uri 'none'; form-action 'none'")
    assert b"url(" not in style and b"@import" not in style
    assert guide.links == {"main", "prepare", "select", "run", "report"} <= guide.ids
    assert not re.search(r"@[a-zA-Z]+@", body)
    assert guide.radios == {(name, key) for name, values in (
        ("arch", TOOLS), ("edition", ARCHIVES), ("image", ["reuse", "register"])) for key in values}
    for key, pin in (TOOLS | ARCHIVES).items():
        file = f"Autograde-Check-ubuntu-{key}.pyz" if key in TOOLS else f"Autograde-Portal-{key}.zip"
        assert f'<dt>{file}</dt><dd class="digest">{pin}</dd>' in body and body.count(pin) == 1
    for phrase in ("Ubuntu 24.04", "d833beb51633", "40명", "80건", "81건", "60점", "100점", "실물 장비",
                   "RESULT.html", "summary.json", "verified.json", "학생 PC", "자동으로 정리"):
        assert phrase in body


@pytest.mark.parametrize("arch", TOOLS)
@pytest.mark.parametrize("edition", ARCHIVES)
def test_commands_use_one_tool_archive_and_output(arch, edition):
    guide = Guide(render(TOOLS, ARCHIVES).decode())
    assert len(guide.commands) == 24
    name = f"Autograde-Check-ubuntu-{arch}.pyz"
    archive = f"Autograde-Portal-{edition}.zip"
    destination = f"result-{edition}-{arch}"
    invocation = ["python3.12", "-ISB", name, "--archive", archive]
    assert {(step, mode): shlex.split(command)
            for (target, kit, step, mode), command in guide.commands.items()
            if (target, kit) == (arch, edition)} == {
        ("hash", None): ["sha256sum", name, archive],
        ("verify", None): invocation + ["--verify-only"],
        ("check", None): invocation + ["--check"],
        ("run", "reuse"): invocation + ["--run", "--output", destination],
        ("run", "register"): invocation + ["--run", "--output", destination, "--install-grader"],
        ("report", None): invocation + ["--verify-report", destination],
    }


@pytest.mark.parametrize("value", [None, True, 0, b"f" * 64, "0" * 63, "a" * 65, "A" * 64,
                                   "a" * 64 + "\n", "x" * 64, "</dd><script>alert(1)</script>"])
def test_not_a_digest(value):
    with pytest.raises(ValueError):
        render({**TOOLS, "arm64": value}, ARCHIVES)
    with pytest.raises(ValueError):
        render(TOOLS, {**ARCHIVES, "google": value})


@pytest.mark.parametrize("pins,archives", [
    ({}, ARCHIVES), (TOOLS, {"standard": "e" * 64}), ({**TOOLS, "other": "a" * 64}, ARCHIVES),
    (TOOLS, TOOLS), (None, ARCHIVES), (TOOLS, []),
])
def test_only_complete_known_editions(pins, archives):
    with pytest.raises(ValueError):
        render(pins, archives)
