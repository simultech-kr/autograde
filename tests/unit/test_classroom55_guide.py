"""Contract checks for the six offline classroom guides. No installation or Docker invocation."""

import re
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
from itertools import product

import pytest

from scripts.check_portal_classroom import image_for
from scripts.classroom55 import guide

TARGETS = ("macos-arm64", "ubuntu-amd64", "ubuntu-arm64")
EDITIONS = ("standard", "google")
PROFILES = tuple(product(TARGETS, EDITIONS))
MANUALS = (
    "server/START.html",
    "server/README.md",
    "classroom/START.html#teacher",
    "classroom/START.html#student",
    "seats/START.html",
    "server/OPERATE.html",
    "server/OPERATE.md",
)
STEPS = ("#prepare", "#install", "#classroom", "#operate")
COMMANDS = {
    "verify": "python3.12 -ISB check.py --verify-only",
    "check": "python3.12 -ISB check.py --check",
    "grader": "python3.12 -ISB check.py --install-grader",
    "directory": "cd server",
    "preflight": "python3.12 -ISB Autograde-Setup.pyz check",
    "setup": "python3.12 -ISB Autograde-Setup.pyz install",
    "inspect": "python3.12 -ISB Autograde-Setup.pyz inspect",
}


class Document(HTMLParser):
    def __init__(self, page):
        super().__init__()
        self.ids, self.refs = {}, []
        self.buttons, self.routes, self.manuals = [], [], []
        self.feed(page)
        self.close()

    def handle_starttag(self, tag, attrs):
        el = dict(attrs)
        assert tag not in {"iframe", "img", "object", "embed", "form", "link", "base"}
        assert all(
            not key.startswith("on") and key not in {"style", "src", "srcset"}
            for key in el
        )
        if "id" in el:
            key = el["id"]
            assert key not in self.ids
            self.ids[key] = el
        for key in ("aria-labelledby", "aria-describedby", "for"):
            self.refs.extend(el.get(key, "").split())
        if tag == "a":
            path = el["href"]
            if path.startswith("#"):
                self.routes.append(path)
                self.refs.append(path[1:])
            else:
                assert el["target"] == "_blank" and "noopener" in el["rel"].split()
                self.manuals.append(path)
        if tag == "button":
            assert el["type"] == "button" and "disabled" in el and el["aria-label"]
            self.buttons.append(el["data-copy"])
        if tag == "input":
            assert (
                el["type"] == "checkbox"
                and "checked" not in el
                and el["autocomplete"] == "off"
            )


def page_for(target, edition):
    return guide.render(target, edition, image_for(target.split("-")[1])).decode()


@pytest.mark.parametrize(("target", "edition"), PROFILES)
def test_pinned_target_and_login_guidance(target, edition):
    page = page_for(target, edition)
    assert page == page_for(target, edition)
    assert f'data-target="{target}" data-edition="{edition}"' in page
    assert guide.TARGETS[target][0] in page and guide.EDITIONS[edition] in page
    assert image_for(target.split("-")[1]) in page
    assert image_for("amd64" if target.endswith("arm64") else "arm64") not in page
    assert ("Google Classroom" in page) == (edition == "google")
    assert ("check-google" in page) == (edition == "google")
    assert ("libatomic1" in page) == (target == "ubuntu-arm64")
    assert not re.search("__[A-Z_]+__", page)
    for phrase in (
        "미서명",
        "내부 시험",
        "별도 신뢰 경로",
        "실행하지 마세요",
        "SHA-256",
        "R10.49.54",
        "갱신 ZIP",
        "단독 파일",
        "정답",
        "비공개 채점 자료",
        "최신 60점",
        "이전 최고 100점",
        "복원",
        "파기",
    ):
        assert phrase in page


@pytest.mark.parametrize(("target", "edition"), PROFILES)
def test_fixed_navigation_and_scoped_copy_commands(target, edition):
    page = page_for(target, edition)
    doc = Document(page)
    assert doc.routes == [*STEPS, *STEPS[1:], STEPS[0]]
    assert doc.manuals == list(MANUALS)
    assert set(doc.refs) <= doc.ids.keys()
    assert doc.buttons == list(COMMANDS)
    assert "disabled" in doc.ids["missing"] and "hidden" in doc.ids["grader-step"]
    assert all(
        ("hidden" in doc.ids[link[1:]]) == (link != "#prepare") for link in STEPS
    )
    assert (
        dict(re.findall(r'<pre [^>]+><code id="([a-z]+)">([^<]+)</code></pre>', page))
        == COMMANDS
    )
    assert page.count("--install-grader") == 1
    assert 'id="confirmed"' in page and 'id="proxy"' in page
    assert "--existing-proxy" in page
    assert "Ctrl+C" in page and "⌘C" in page


@pytest.mark.parametrize(("target", "edition"), PROFILES)
def test_policy_protects_exact_inline_content(target, edition):
    page = page_for(target, edition)
    assert (
        "default-src 'none'" in page
        and "connect-src 'none'" in page
        and "form-action 'none'" in page
    )
    for tag in ("style", "script"):
        (body,) = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.DOTALL)
        digest = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in page
    for forbidden in (
        "unsafe-inline",
        "https:",
        "http:",
        "document.cookie",
        "localStorage",
        "sessionStorage",
        "fetch(",
        "innerHTML",
        "eval(",
        "sudo ",
        "curl ",
        "docker pull",
    ):
        assert forbidden not in page


@pytest.mark.parametrize(
    ("target", "edition", "image"),
    [
        ("macos-amd64", "standard", image_for("amd64")),
        ("windows", "standard", image_for("arm64")),
        ("ubuntu-arm64", "google", image_for("amd64")),
        ("ubuntu-amd64", "standard", image_for("arm64")),
        ("macos-arm64", "other", image_for("arm64")),
        ("macos-arm64", "standard", image_for("arm64") + "\n"),
        (
            "macos-arm64",
            "standard",
            image_for("arm64").replace("docker.io", "example.edu"),
        ),
        ("ubuntu-amd64", "standard", "</code><script></script>"),
        ("ubuntu-amd64", "standard", None),
        ([], "standard", image_for("amd64")),
        ("ubuntu-amd64", [], image_for("amd64")),
    ],
)
def test_mixed_or_untrusted_profiles_are_rejected(target, edition, image):
    with pytest.raises(ValueError):
        guide.render(target, edition, image)


def test_missing_or_duplicated_template_slot_fails_closed(monkeypatch):
    original = guide._asset
    monkeypatch.setattr(
        guide,
        "_asset",
        lambda name: original(name) + ("__IMAGE__" if name.endswith(".html") else ""),
    )
    with pytest.raises(ValueError):
        page_for("macos-arm64", "standard")
