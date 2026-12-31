"""The installation page must address only the files and tools in this specific classroom."""
from base64 import b64encode
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
from itertools import product
import os
import re
import shutil
import subprocess

import pytest

from scripts.classroom61 import start
from scripts.classroom_trial import IMAGES


PROFILES = tuple(product(("ubuntu-amd64", "ubuntu-arm64", "macos-arm64"), ("standard", "google")))
STAGES = ["prepare", "install", "launch", "classroom", "operate"]
FILES = {
    "server/START.html", "server/README.md", "server/OPERATE.html", "server/OPERATE.md",
    "seats/START.html", "seats/PAIR.html", "classroom/START.html#teacher", "classroom/START.html#student",
}


def image(cpu):
    return f"docker.io/library/autograde-kit-python-312-{IMAGES[cpu][:16]}@sha256:{IMAGES[cpu]}"


def view(target="ubuntu-amd64", edition="standard"):
    return start.render(target, edition, image(target.split("-")[1])).decode()


class Document(HTMLParser):
    def __init__(self, source):
        super().__init__()
        self.ids, self.refs, self.files, self.commands = {}, [], set(), []
        self.feed(source)
        self.close()

    def handle_starttag(self, tag, attrs):
        data = dict(attrs)
        assert tag not in {"iframe", "form", "object", "img", "link", "base", "embed"}
        assert all(key not in ("src", "srcset", "style") and not key.startswith("on") for key in data)
        if "id" in data:
            assert data["id"] not in self.ids
            self.ids[data["id"]] = data
        for attr in ("aria-labelledby", "aria-describedby", "for"):
            self.refs.extend(data.get(attr, "").split())
        if tag == "input":
            assert data["type"] == "checkbox" and "checked" not in data and data["autocomplete"] == "off"
        if tag == "button":
            assert "disabled" in data and data["type"] == "button" and data["aria-label"]
            self.commands.append(data["data-copy"])
        if tag == "a":
            path = data["href"]
            if path.startswith("#"):
                self.refs.append(path[1:])
            else:
                assert {"noopener", "noreferrer"} <= set(data["rel"].split()) and data["target"] == "_blank"
                self.files.add(path)


def commands(source):
    return {key: unescape(value) for key, value in re.findall(r'<code id="([^"]+)">(.*?)</code>', source, re.S)
            if key != "image"}


@pytest.mark.parametrize(("target", "edition"), PROFILES)
def test_handoff_scope_and_navigation(target, edition):
    page = view(target, edition)
    assert page == view(target, edition)
    assert f'data-target="{target}" data-edition="{edition}"' in page
    assert start.TARGETS[target][0] in page and start.EDITIONS[edition] in page
    assert ("Google" in page) == ("check-google" in page) == (edition == "google")
    assert ("libatomic1" in page) == (target == "ubuntu-arm64")
    assert image(target.split("-")[1]) in page
    assert all((digest in page) == target.endswith(cpu) for cpu, digest in IMAGES.items())
    assert not re.search(r"__[A-Z_]+__", page)
    for phrase in ("미서명", "내부 시험", "별도 신뢰 경로", "실행하지 마세요", "학생 안내 저장", "정답",
                   "비공개 채점 자료", "2~60석", "최신 60점", "이전 최고 100점", "수업 보관", "파기"):
        assert phrase in page
    doc = Document(page)
    assert re.findall(r'<a href="#([^"]+)"', page.split("</nav>")[0]) == STAGES
    assert doc.files == FILES and set(doc.refs) <= doc.ids.keys()
    assert all(("hidden" in doc.ids[key]) == (key != "prepare") for key in STAGES)
    assert {"missing", "fresh", "proxy-start-confirm", "confirmed", "proxy"} <= doc.ids.keys()
    for key in ("grader-step", "launch-steps", "proxy-step"):
        assert "hidden" in doc.ids[key]
    for key in ("missing", "fresh"):
        assert "disabled" in doc.ids[key]
    assert sorted(doc.commands) == sorted(commands(page))


@pytest.mark.parametrize("edition", ("standard", "google"))
def test_command_contract_and_policy(edition):
    html = view(edition=edition)
    bodies = commands(html)
    for key, mode in (("verify", "--verify-only"), ("check", "--check"), ("grader", "--install-grader")):
        assert bodies[key] == "python3.12 -ISB check.py " + mode
    for key, action in (("preflight", "check"), ("setup", "install"), ("inspect", "inspect")):
        assert bodies[key] == "python3.12 -ISB Autograde-Setup.pyz " + action
    assert bodies["directory"] == "cd server"
    assert bodies["health"] == "python3.12 -ISB Autograde-Operate.pyz status"
    for key, action in (("start", "start"), ("running", "status"), ("new-proxy", "proxy-start"), ("probe", "check")):
        assert bodies[key] == f'python3.12 -ESB "$deploy" {action} --profile "$profile"'
    if edition == "google":
        assert bodies["google"] == 'python3.12 -ESB "$deploy" check-google --profile "$profile"'
    else:
        assert "google" not in bodies
    assert "default-src 'none'" in html and "connect-src 'none'" in html and "form-action 'none'" in html
    for tag in ("script", "style"):
        content, = re.findall(f"<{tag}>(.*?)</{tag}>", html, re.S)
        assert f"{tag}-src 'sha256-{b64encode(sha256(content.encode()).digest()).decode()}'" in html
    assert not re.search(r"localStorage|sessionStorage|fetch\(|XMLHttpRequest|eval\(|innerHTML", html)


@pytest.mark.parametrize(("target", "edition", "runner"), [
    (None, "standard", image("arm64")), ("ubuntu", "standard", image("amd64")),
    ("macos-arm64", "standard", image("amd64")), ("ubuntu-amd64", "standard", image("arm64")),
    ("ubuntu-arm64", None, image("arm64")), ("macos-arm64", "basic", image("arm64")),
    ("ubuntu-arm64", "google", image("arm64") + "<x>"),
])
def test_unknown_or_mismatched_profiles_rejected(target, edition, runner):
    with pytest.raises(ValueError):
        start.render(target, edition, runner)


@pytest.mark.skipif(os.name != "posix" or not shutil.which("sh"), reason="POSIX target")
def test_admin_setup_reads_local_values_and_keeps_literal_arguments(tmp_path):
    # Exercise the actual generated command without creating a real administrator.
    for snippet in commands(view(edition="google")).values():
        subprocess.run(["sh", "-n", "-c", snippet], check=True, timeout=3)
    shim = tmp_path / "python3.12"
    shim.write_text("#!/bin/sh\nprintf '%s\\n' \"$@\"\n", encoding="utf-8")
    shim.chmod(0o700)
    admin = commands(view())["admin"]
    command = 'deploy="/test room/deploy.py"\nprofile="/test room/deployment.json"\n' + admin
    proc = subprocess.run(["sh", "-c", command], cwd=tmp_path, text=True, timeout=5, check=True,
                          env={"PATH": str(tmp_path) + os.pathsep + os.defpath},
                          input="tester\n담당자 한 명\n", capture_output=True)
    assert proc.stdout.splitlines()[1:] == ["/test room/deploy.py", "init-admin", "--profile",
                                             "/test room/deployment.json", "--username", "tester",
                                             "--name", "담당자 한 명"]
    assert "password" not in admin and "owner" not in admin
