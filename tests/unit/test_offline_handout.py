"""Offline installation links, commands and authority are scoped to the selected ZIP."""
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
import re
import shlex

import pytest

from scripts.portal_installer import offline_handout as guide
from scripts.portal_installer import ubuntu_handout


PINS = ("a" * 64, "b" * 64, "c" * 64)


class _Guide(HTMLParser):
    def __init__(self, document):
        super().__init__()
        self.tags = []
        self.feed(document)
        self.close()

    def handle_starttag(self, tag, attrs):
        assert len(dict(attrs)) == len(attrs)
        self.tags.append((tag, dict(attrs)))

    def find(self, tag):
        return [attributes for name, attributes in self.tags if name == tag]


@pytest.mark.parametrize("arch", ("amd64", "arm64"))
@pytest.mark.parametrize("edition", ("standard", "google"))
def test_steps_use_only_selected_inputs_and_never_install_twice(edition, arch):
    page = guide.render(edition, arch, *PINS)
    assert page == guide.render(edition, arch, *PINS)
    previous = ubuntu_handout.render(edition, arch, *PINS[:2])
    checker = f"Autograde-Check-ubuntu-{arch}.pyz"
    archive = f"Autograde-Portal-{edition}.zip"
    installer = "Autograde-Install.pyz"
    assert re.findall(r"<dt>(.*?)</dt>", page) == [checker, archive, installer]
    assert re.findall(r'<dd class="digest">(.*?)</dd>', page) == [PINS[1], PINS[0], PINS[2]]
    assert set(re.findall(r"Autograde-[a-zA-Z0-9-]+\.(?:zip|pyz)", page)) == {archive, checker, installer}
    assert ("Google 로그인" in page) == ("Classroom" in page) == (edition == "google")
    assert ("amd64" in page) == (arch == "amd64")
    assert ("arm64" in page) == (arch == "arm64")
    commands = re.findall(r"<code [^>]*>([^<]+)</code>", page)
    assert commands[:-4] == re.findall(r"<code [^>]*>([^<]+)</code>", previous)[:-1]
    assert shlex.split(commands[-1]) == ["python3.12", "-ESB", "scripts/deploy/deploy.py",
                                         "init-admin", "--profile", "$profile", "--username", "owner",
                                         "--name", "기관 관리자"]
    assert sum("--install-grader" in shlex.split(cmd) for cmd in commands) == 1
    for step, command in zip(("prepare", "preflight", "install"), commands[-4:-1], strict=True):
        assert shlex.split(command) == [
            "python3.12", "-ISB", installer, step, "--archive", archive, "--checker", checker,
            "--directory", "classroom-setup"]
    assert "--prepare" not in page and "ubuntu.sh install" not in page
    assert page.index(" prepare ") < page.index("설치 전에 반드시 수정할 파일") < page.index(" preflight ") < page.index(" install ")
    assert page.index(" install ") < page.index("START-HERE.md") < page.index("init-admin")
    assert 'profile="$PWD/classroom-setup/classroom.local"' in page
    assert 'cd classroom-setup/Autograde-Institution-Python/source' in page
    assert 'root=$(python3.12 -ISB' in page and '["install_dir"]' in page
    for term in ("08ca712571a0", "40명", "80건", "81건", "60점", "100점", "설치 도구는 서비스를 시작",
                 "별도 경로", "비공개", "배포자", "중단된 채점", "모의 수업", "runner_image", "자동 정리",
                 "web_url", "api_url", "allowed_cidrs", "tls_certificate", "tls_key", "init-admin"):
        assert term in page


def test_only_local_navigation_matching_csp_and_keyboard_choices():
    html = guide.render("standard", "amd64", *PINS)
    doc = _Guide(html)
    assert doc.find("html") == [{"lang": "ko"}] and len(doc.find("h1")) == 1
    assert not any(doc.find(tag) for tag in ("script", "form", "base", "iframe", "link", "embed", "img", "object"))
    assert not any(key.startswith("on") or key in ("style", "src") for _, attrs in doc.tags for key in attrs)
    ids = [attrs["id"] for _, attrs in doc.tags if "id" in attrs]
    assert len(ids) == len(set(ids))
    assert [a["href"] for a in doc.find("a")] == ["#" + s["id"] for s in doc.find("section")] + ["#main"]
    assert [item["data-step"] for item in doc.find("code")] == [
        "arch", "hash", "verify", "check", "run", "run", "report", "prepare", "preflight", "install", "admin"]
    assert [tag["id"] for tag in doc.find("input")] == [tag["for"] for tag in doc.find("label")] == ["reuse", "register"]
    assert all(tag["type"] == "radio" and tag["name"] == "image" and "checked" not in tag for tag in doc.find("input"))
    css, = re.findall(r"<style>(.+?)</style>", html, re.S)
    assert "@import" not in css and "url(" not in css and ":focus-visible" in css
    assert "prefers-color-scheme:dark" in css and "@media print" in css
    digest = b64encode(sha256(css.encode()).digest()).decode()
    assert [tag["content"] for tag in doc.find("meta") if "http-equiv" in tag] == [
        f"default-src 'none'; base-uri 'none'; form-action 'none'; style-src 'sha256-{digest}'"]


@pytest.mark.parametrize("index,value", [
    (0, "bad"), (0, "standard;echo"), (1, "arm64\n"), (1, ["amd64"]), (2, "a" * 63),
    (3, "B" * 64), (4, "c" * 63), (4, PINS[2] + "\n"), (4, None), (4, False), (4, "<script>"),
])
def test_invalid_inputs_do_not_enter_the_guide(index, value):
    args = ["standard", "amd64", *PINS]
    args[index] = value
    with pytest.raises(ValueError):
        guide.render(*args)


def test_missing_or_ambiguous_rehearsal_sections_stop_the_build(monkeypatch):
    old = ubuntu_handout.render("standard", "amd64", *PINS[:2])
    for page in (old.replace('id="run"', 'id="unexpected"'), old + old):
        monkeypatch.setattr(ubuntu_handout, "render", lambda *_: page)
        with pytest.raises(ValueError):
            guide.render("standard", "amd64", *PINS)
