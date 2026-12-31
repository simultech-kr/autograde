"""The signed classroom handoff keeps one offline workflow for all four variants."""
from base64 import b64encode
from hashlib import sha256
from html import unescape
from html.parser import HTMLParser
import re
import shlex

import pytest

from scripts.portal_installer import guided_handout as guide
from scripts.ubuntu_release import COURSE, resolve


TOOLS = ("Autograde-Install-Assist.pyz", "ubuntu_course_preflight.py", "Autograde-Installation-Info.py")


def pins(edition="standard", arch="amd64"):
    names = (f"Autograde-Portal-{edition}.zip", f"Autograde-Runtime-{arch}.zip", "Autograde-Install.pyz",
             f"Autograde-Ubuntu-Operations-{COURSE}.zip", *TOOLS)
    return {name: sha256(name.encode()).hexdigest() for name in names}


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("arch", ["amd64", "arm64"])
def test_selected_inputs_and_commands_follow_the_actual_installer(edition, arch):
    files = pins(edition, arch)
    raw = guide.render(edition, arch, files)
    assert raw == guide.render(edition, arch, dict(reversed(files.items())))
    page = raw.decode("utf-8")
    assert "파일 8개가 모두 일치" in page and "구성 파일 7개" in page
    assert "수령 도구" in page and "공급자 공개키" in page and "서명" in page
    assert "바깥 ZIP만" not in page and "압축을 풀기 전에" not in page
    entries = re.findall(r'<dt>([^<]+)</dt><dd>([a-f0-9]{64})</dd>', page)
    assert len(entries) == 7 and dict(entries) == files
    assert f"<dt>서버 버전</dt><dd>{COURSE}</dd>" in page
    assert resolve(COURSE).manifests[edition][:16] in page
    assert ("Google" in page) == (edition == "google")
    assert "43753621c90a" not in page and "sudo " not in page
    original = guide.original.render(edition, arch, {k: v for k, v in files.items() if k not in TOOLS},
                                     release=COURSE).decode()
    assert page.split('<section id="lesson"')[1] == original.split('<section id="lesson"')[1]
    steps = re.findall(r'<pre tabindex="0"><code data-step="([^"]+)">([^<]+)</code></pre>', page)
    assert [name for name, _ in steps] == [
        "hash", "arch", "host", "build-check", "prepare", "register-grader", "preflight", "inspect", "install",
        "retry", "handover", "identity", "source", "init-admin", *(["check-google"] if edition == "google" else []),
        "start", "status", "check"]
    lines = {step: unescape(body) for step, body in steps}
    args = {step: shlex.split(body) for step, body in lines.items()}
    assert lines["hash"] == "umask 077\nsha256sum -c SHA256SUMS"
    assert lines["arch"] == "dpkg --print-architecture"
    python = ["python3.12", "-ISB"]
    setup = ["--directory", "classroom-setup"]
    assert args["host"] == python + [TOOLS[1]]
    for action in ("prepare", "register-grader", "preflight"):
        assert args[action] == (python + ["Autograde-Install.pyz", action, "--archive",
                                        f"Autograde-Portal-{edition}.zip", "--runtime",
                                        f"Autograde-Runtime-{arch}.zip"]
                                + ([] if action == "register-grader" else setup))
    for action in ("build-check", "inspect", "install", "retry"):
        assert args[action] == python + [TOOLS[0], action, "--kit", "."] + ([] if action == "build-check" else setup)
    assert "Autograde-Install.pyz install" not in page and "Autograde-Install.pyz build-check" not in page
    assert "profile=$PWD/classroom-setup/classroom.local" in args["handover"]
    assert "root=$(python3.12 -ISB" in lines["handover"] and '["install_dir"]' in lines["handover"]
    assert args["identity"] == python + [TOOLS[2], "--directory", "$root"]
    record = page.split('data-step="identity"', 1)[1].split('data-step="source"', 1)[0]
    assert all(term in record for term in ("새 터미널", "RECEIVE.html", "03 설치 대조", "Receive.pyz installed"))
    assert args["source"] == ["cd", "classroom-setup/Autograde-Institution-Python/source"]
    for action, _ in steps[13:]:
        assert args[action][:6] == ["python3.12", "-ESB", "scripts/deploy/deploy.py", action, "--profile", "$profile"]


def test_operator_has_a_conditional_retry_and_no_automatic_repeat():
    page = guide.render("standard", "amd64", pins()).decode()
    assert page.index("<code>new</code>") < page.index('data-step="install"')
    assert "already_installed" in page and "설치와 첫 관리자 등록을 반복하지" in page
    retry = page.split('<summary id="resume">', 1)[1].split('</details>', 1)[0]
    assert all(label in retry for label in ("busy", "web_signal", "no_space", "보존", 'href="#inspect"'))
    assert retry.index("<code>retry_available</code>일 때만") < retry.index('data-step="retry"')
    assert 'href="#record"' in retry
    assert "원본 로그는 보내지 마세요" in retry
    assert "운영 배포를 승인하지 않습니다" in page


def test_guide_keeps_responsive_four_tab_layout_and_offline_boundary():
    ids, targets, nav, headings = [], [], [], []

    class Page(HTMLParser):
        inside = False

        def handle_starttag(self, tag, attrs):
            assert tag not in ("script", "form", "iframe", "link", "object", "embed", "base")
            assert not any(key.startswith("on") or key in ("src", "srcset", "style") for key, _ in attrs)
            self.inside = self.inside or tag == "nav"
            item = dict(attrs)
            if "id" in item:
                ids.append(item["id"])
            if "href" in item:
                targets.append(item["href"])
                if self.inside:
                    nav.append(item["href"])
            if tag == "section":
                assert item["tabindex"] == "-1"
                headings.append("#" + item["id"])

        def handle_endtag(self, tag):
            if tag == "nav":
                self.inside = False

    page = guide.render("google", "arm64", pins("google", "arm64")).decode()
    parser = Page()
    parser.feed(page)
    parser.close()
    assert len(ids) == len(set(ids))
    assert set(targets) == {"#" + key for key in ids}
    assert nav == headings == ["#verify", "#install", "#lesson", "#backup"]
    css, = re.findall(r"<style>(.+?)</style>", page, re.S)
    assert "url(" not in css and "@import" not in css
    assert all(item in css for item in ("position:sticky", ":focus-visible", "prefers-color-scheme:dark",
                                         "@media(max-width:560px)", "@media print", "overflow-wrap:anywhere"))
    pin = b64encode(sha256(css.encode()).digest()).decode()
    for rule in ("default-src 'none'", "script-src 'none'", "connect-src 'none'", f"style-src 'sha256-{pin}'"):
        assert rule in page


@pytest.mark.parametrize("filename", list(pins()))
def test_missing_or_untrusted_files_stop_generation(filename):
    files = pins()
    del files[filename]
    with pytest.raises(ValueError):
        guide.render("standard", "amd64", files)
    for bad in ("Z" * 64, None, "<script>", "a" * 65):
        with pytest.raises(ValueError):
            guide.render("standard", "amd64", files | {filename: bad})


@pytest.mark.parametrize("files", [None, pins("google"), pins(arch="arm64"), pins() | {"START.html": "a" * 64}])
def test_wrong_bundle_is_not_presented_as_valid(files):
    with pytest.raises(ValueError):
        guide.render("standard", "amd64", files)


@pytest.mark.parametrize("before,after", [
    ("바깥 ZIP만", "changed"), ("파일 5개", "파일 6개"), ("</body>", "Autograde-Install.pyz install</body>"),
    ("<p>비밀번호는 터미널에서", "<p>비밀번호는 터미널에서<p>비밀번호는 터미널에서"),
    ("</body>", '<i data-step="build-check"></i></body>'),
])
def test_conflicting_original_instructions_fail_closed(monkeypatch, before, after):
    original = guide.original.render

    def drift(*args, **kwargs):
        text = original(*args, **kwargs).decode()
        return text.replace(before, after).encode()

    monkeypatch.setattr(guide.original, "render", drift)
    with pytest.raises(ValueError, match="원래 설치 안내"):
        guide.render("standard", "amd64", pins())
