"""Verify the exact installer arguments and offline boundary in the operator handoff."""
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
import re
import shlex

import pytest

from scripts.portal_installer.publication_handout import render


ORIGINAL = "43753621c90a"
COURSE = "ac34029ae9c2"
# Fingerprints of the original START.html files rendered with the synthetic pins below.
LEGACY_GUIDES = {
    ("standard", "amd64"): "4de31b161e50bbe752615f92c1338ad132eafd647bc30b3dced6d53ec6d48974",
    ("standard", "arm64"): "df72d4346271e4a1224f870429a4e3d14b0217f55b3b7fd0b8fb6953c17ee512",
    ("google", "amd64"): "8a466f21197a3a160a5f7facb7fb74d7049ddac2e5e6aeca21788ed466085db0",
    ("google", "arm64"): "ac4aed87c9aeb03458a171b3e40069c2d87885d499c3a67f9005cf3ce300c85b",
}


def pins(edition="standard", arch="amd64", release=ORIGINAL):
    names = (f"Autograde-Portal-{edition}.zip", "Autograde-Install.pyz",
             f"Autograde-Runtime-{arch}.zip", f"Autograde-Ubuntu-Operations-{release}.zip")
    return {name: sha256(name.encode()).hexdigest() for name in names}


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("arch", ["amd64", "arm64"])
@pytest.mark.parametrize("release", [ORIGINAL, COURSE])
def test_four_payloads_and_all_install_commands_match_the_selected_hardware(edition, arch, release):
    files = pins(edition, arch, release)
    raw = render(edition, arch, files, release=release)
    assert raw == render(edition, arch, dict(reversed(files.items())), release=release)
    page = raw.decode("utf-8")
    assert f"<dt>서버 버전</dt><dd>{release}</dd>" in page
    if release == ORIGINAL:
        assert raw == render(edition, arch, files)
        assert sha256(raw).hexdigest() == LEGACY_GUIDES[edition, arch]
    else:
        assert ORIGINAL not in page
        lesson = page.split('<section id="lesson"', 1)[1].split('</section>', 1)[0]
        assert "수업 개요 → 진행 중인 과제" in lesson
        assert "IDE 수락 1명, 전체 제출 0명, 미제출 2명" in lesson
        assert "전체 제출 1명, 미제출 1명" in lesson
        assert "제출 횟수가 늘어도 전체 제출은 1명" in lesson
        assert "최신 점수와 이전 최고점" in lesson
    assert {k: v for k, v in re.findall(r"<dt>([^<]+)</dt><dd>([0-9a-f]{64})</dd>", page)} == files
    assert all(old not in page for old in ("08ca712571a0", "Autograde-Check", "--checker", "sudo "))
    assert ("Google" in page) == (edition == "google")
    commands = re.findall(r'<code data-step="([^"]+)">([^<]+)</code>', page)
    assert [step for step, _ in commands] == [
        "hash", "arch", "build-check", "prepare", "register-grader", "preflight", "install",
        "handover", "init-admin", *(["check-google"] if edition == "google" else []), "start", "status", "check"]
    assert "sha256sum -c SHA256SUMS" in dict(commands)["hash"]
    for step, command in commands[2:7]:
        expected = ["python3.12", "-ISB", "Autograde-Install.pyz", step, "--archive",
                    f"Autograde-Portal-{edition}.zip", "--runtime", f"Autograde-Runtime-{arch}.zip"]
        if step in ("prepare", "preflight", "install"):
            expected += ["--directory", "classroom-setup"]
        assert shlex.split(command) == expected
    assert 'profile="$PWD/classroom-setup/classroom.local"' in dict(commands)["handover"]
    for step, command in commands[8:]:
        assert shlex.split(command)[:6] == ["python3.12", "-ESB", "scripts/deploy/deploy.py", step, "--profile", "$profile"]
    for required in ("공급자 공개키", "새 시험 서버", "가상 학생 2명", "미제출", "MFA", "BOOT.md",
                     "BACKUP.md", "TRANSFER.md", "--for-restore", "운영 배포를 승인하지 않습니다"):
        assert required in page


@pytest.mark.parametrize("release", [ORIGINAL, COURSE])
def test_all_paths_stay_in_the_document_without_scripts_or_remote_resources(release):
    class Document(HTMLParser):
        def handle_starttag(self, tag, attrs):
            assert tag not in ("script", "form", "iframe", "link", "object", "embed", "base")
            assert not any(k in ("src", "srcset", "style") or k.startswith("on") for k, _ in attrs)
            if "id" in dict(attrs):
                ids.append(dict(attrs)["id"])
            if "href" in dict(attrs):
                links.append(dict(attrs)["href"])

    ids, links = [], []
    page = render("standard", "amd64", pins(release=release), release=release).decode()
    document = Document()
    document.feed(page)
    document.close()
    assert len(ids) == len(set(ids))
    assert set(links) == {"#" + key for key in ids} == {"#home", "#verify", "#install", "#lesson", "#backup"}
    css, = re.findall(r"<style>(.+?)</style>", page, re.S)
    assert "url(" not in css and "@import" not in css
    assert "prefers-color-scheme:dark" in css and "position:sticky" in css and ":focus-visible" in css
    digest = b64encode(sha256(css.encode()).digest()).decode()
    for directive in ("default-src 'none'", "script-src 'none'", "connect-src 'none'", f"style-src 'sha256-{digest}'"):
        assert directive in page


@pytest.mark.parametrize("wrong", [
    pins("google"), pins(arch="arm64"), {}, pins() | {"misc": "a" * 64},
    pins() | {"Autograde-Install.pyz": "a" * 63}, pins() | {"Autograde-Install.pyz": "<script>"},
    pins() | {"Autograde-Install.pyz": None}, pins() | {"Autograde-Install.pyz": "A" * 64},
])
def test_inconsistent_inputs_do_not_reach_the_handoff(wrong):
    with pytest.raises(ValueError):
        render("standard", "amd64", wrong)


@pytest.mark.parametrize(("edition", "arch"), [("../standard", "amd64"), ("standard", "arm64;ls"), ([], "arm64")])
def test_invalid_edition_or_cpu_is_rejected_before_generating_commands(edition, arch):
    with pytest.raises(ValueError):
        render(edition, arch, pins())


@pytest.mark.parametrize("release", ["", None, [], "ac34029ae9c2/", "<script>", "0123456789ab"])
def test_unsupported_release_cannot_generate_a_matching_guide(release):
    with pytest.raises(ValueError):
        render("standard", "amd64", pins(release=release), release=release)


@pytest.mark.parametrize(("guide", "ops"), [(ORIGINAL, COURSE), (COURSE, ORIGINAL)])
def test_operations_kit_cannot_cross_release_boundaries(guide, ops):
    with pytest.raises(ValueError):
        render("standard", "amd64", pins(release=ops), release=guide)
