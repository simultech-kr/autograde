"""Offline handout checks. No display, files, server or Docker required."""
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
import re
import shlex

import pytest

from scripts.portal_installer import field_guide, ubuntu_handout


ARCHIVE = "a" * 64
CHECKER = "b" * 64


class _Document(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        assert len(dict(attrs)) == len(attrs)
        self.tags.append((tag, dict(attrs)))

    def find(self, name):
        return [attributes for tag, attributes in self.tags if tag == name]


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("arch", ["amd64", "arm64"])
def test_exact_one_paired_profile_and_offline_rehearsal(edition, arch):
    html = ubuntu_handout.render(edition, arch, ARCHIVE, CHECKER)
    assert html == ubuntu_handout.render(edition, arch, ARCHIVE, CHECKER)
    assert len(html.encode()) < 32 << 10
    tool = f"Autograde-Check-ubuntu-{arch}.pyz"
    archive = f"Autograde-Portal-{edition}.zip"
    expected_files = [tool, archive]
    assert re.findall("<dt>(.*?)</dt>", html) == expected_files
    assert re.findall('<dd class="digest">(.*?)</dd>', html) == [CHECKER, ARCHIVE]
    assert set(re.findall(r"Autograde-[a-zA-Z0-9-]+\.(?:pyz|zip)", html)) == set(expected_files)
    assert ("Classroom" in html) == ("Google 로그인" in html) == (edition == "google")
    assert ("amd64" in html) == (arch == "amd64")
    assert ("arm64" in html) == (arch == "arm64")
    assert "별도 경로" in html and "비공개" in html and "운영 서버" in html
    blocks = re.findall(r"<code [^>]*>([^<]+)</code>", html)
    # Keep real classroom commands aligned with the multi-platform guide.
    expected = [cmd for step, cmd, _ in field_guide._commands(arch, edition) if step != "hash"]
    assert blocks == ["dpkg --print-architecture", "sha256sum -c SHA256SUMS", *expected,
                      f"python3.12 -ISB {archive} --prepare portal-{edition}"]
    assert sum("--install-grader" in shlex.split(cmd) for cmd in blocks) == 1
    assert f"portal-{edition}/Autograde-Institution-Python/START-HERE.md" in html
    assert f"result-{edition}-{arch}/RESULT.html" in html
    for term in ("08ca712571a0", "Ubuntu 24.04", "40명", "80건", "81건", "60점", "100점",
                 "수업 개요", "중단된 채점 확인", "최근 채점 복구 내역", "선택한 접수로 채점 복구",
                 "검사기", "summary.json", "verified.json", "자동 정리"):
        assert term in html


def test_self_contained_document_with_controlled_navigation_and_no_preselected_action():
    html = ubuntu_handout.render("standard", "arm64", ARCHIVE, CHECKER)
    doc = _Document(html)
    assert doc.find("html") == [{"lang": "ko"}] and len(doc.find("h1")) == 1
    assert not any(doc.find(name) for name in ("script", "form", "link", "object", "base", "iframe", "img", "embed"))
    assert not any(key.startswith("on") or key in ("style", "src") for _, attrs in doc.tags for key in attrs)
    ids = [attrs["id"] for _, attrs in doc.tags if "id" in attrs]
    assert len(ids) == len(set(ids))
    assert all(a["href"] in {"#" + key for key in ids} for a in doc.find("a"))
    assert [a["href"] for a in doc.find("a")] == [
        "#prepare", "#verify", "#run", "#report", "#install", "#grading", "#main"]
    assert [(tag["name"], tag["type"], tag["id"]) for tag in doc.find("input")] == [
        ("image", "radio", "reuse"), ("image", "radio", "register")]
    assert [label["for"] for label in doc.find("label")] == ["reuse", "register"]
    assert not any("checked" in tag for tag in doc.find("input"))
    assert [attrs["data-image"] for attrs in doc.find("code") if attrs["data-step"] == "run"] == [
        "reuse", "register"]
    styles = re.findall(r"<style>(.+?)</style>", html, re.S)
    assert len(styles) == 1
    css = styles[0]
    assert "@import" not in css and "url(" not in css and ":focus-visible" in css
    assert "prefers-color-scheme:dark" in css and "@media print" in css
    digest = b64encode(sha256(css.encode()).digest()).decode()
    assert [tag["content"] for tag in doc.find("meta") if "http-equiv" in tag] == [
        f"default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{digest}'"]


@pytest.mark.parametrize("field,invalid", [
    (0, "standard;echo"), (0, []), (0, "GOOGLE"), (1, "x86_64"), (1, "arm64\n"),
    (1, "aarch64"), (2, ARCHIVE + "\n"), (2, CHECKER.upper()), (2, None),
    (3, "b" * 63), (3, True), (3, "<script>"), (3, "a" * 65),
])
def test_reject_unbound_handout_values(field, invalid):
    args = ["standard", "arm64", ARCHIVE, CHECKER]
    args[field] = invalid
    with pytest.raises(ValueError):
        ubuntu_handout.render(*args)
