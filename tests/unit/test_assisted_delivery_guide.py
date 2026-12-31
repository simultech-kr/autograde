"""Offline handout and selected-edition command contracts."""
from html import unescape
import re
import shutil
import subprocess

import pytest

from scripts.assisted_delivery.guide import render


TOOL, MANIFEST = "a" * 64, "b" * 64
PAGE = render(TOOL, MANIFEST)


def blocks(text):
    return [unescape(block) for block in re.findall(r"<pre><code>(.*?)</code></pre>", text, re.S)]


def test_offline_no_implicit_edition_or_active_external_content():
    assert PAGE == render(TOOL, MANIFEST)
    assert PAGE.count(TOOL) == PAGE.count(MANIFEST) == 1
    assert 'lang="ko"' in PAGE and "default-src 'none'" in PAGE
    assert not re.search(r"<(?:script|iframe|form|img|link|object)\b|(?:src|href)=|https?://", PAGE)
    assert PAGE.count('<input type="radio" name="edition"') == 2
    assert PAGE.count('<input type="radio" name="mode"') == 2
    assert PAGE.count('autocomplete="off"') == 4
    assert re.findall(r'<article class="([^"]+)">', PAGE) == [
        "new standard", "new google", "upgrade standard", "upgrade google"]
    assert not re.search(r"<input[^>]*\bchecked", PAGE)
    assert "교수자·전산 담당자 전용" in PAGE and "정답" in PAGE
    assert "설치나 갱신은 실행하지 않습니다" in PAGE and "운영 승인을 받지 않았습니다" in PAGE
    assert "기존 백업을 교체하거나 삭제하지 마세요" in PAGE
    assert "Mac.html" in PAGE and "START.html" in PAGE and "media" in PAGE
    assert "7b9bba1fb0d4" in PAGE and "6927bcf50145" in PAGE


@pytest.mark.parametrize("invalid", ["A" * 64, "a" * 63, "<bad>", "x" * 64, None, "b" * 64 + "\n"])
def test_reject_invalid_pins(invalid):
    with pytest.raises(ValueError):
        render(invalid, MANIFEST)
    with pytest.raises(ValueError):
        render(TOOL, invalid)


def test_bash_syntax_and_separate_validation():
    cmds = blocks(PAGE)
    assert len(cmds) == 8
    assert cmds[:4] == ["sha256sum SHA256SUMS", "sha256sum --check --strict SHA256SUMS",
                        "shasum -a 256 SHA256SUMS", "shasum -a 256 -c SHA256SUMS"]
    for cmd in cmds:
        subprocess.run([shutil.which("bash") or "bash", "--noprofile", "--norc", "-n"],
                       input=cmd, text=True, check=True, timeout=5)


@pytest.mark.parametrize("mode,action", [("new", "prepare-new"), ("upgrade", "prepare")])
@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("result", [0, 1])
def test_selected_commands_stop_on_failed_check_and_preserve_spaces(mode, action, edition, result):
    markup = PAGE.split(f'<article class="{mode} {edition}">')[1].split("</article>")[0]
    assert re.findall(r"<li><code>(.*?)</code>", markup.split("</ul>", 1)[0]) == [
        f"Autograde-Portal-{edition}.zip", "Autograde-Portal-Maintenance-6927bcf50145.zip",
        "publisher.pub", "delivery.json.sig"]
    assert f'<label for="{edition}">' in PAGE and f'<label for="{mode}">' in PAGE
    assert f"#choices:has(#{mode}:checked):has(#{edition}:checked) .{mode}.{edition}" in PAGE
    assert "아직 없는 새 폴더" in markup
    if mode == "new":
        assert "Autograde-Institution-Python/START-HERE.md" in markup and "정답" in markup
        count = 499 if edition == "standard" else 500
        assert f"파일 {count}개" in markup and "Mac.html" not in markup
    else:
        assert "진단판 파일 4개" in markup and "Mac.html" in markup
        assert "START-HERE.md" not in markup
    (command,) = blocks(markup)
    fake = """function python3.12 {
      printf '%s\\n' "$@"
      if [[ "$3" == check ]]; then return %s; fi
    }\n""" % ("%s", result)
    run = subprocess.run([shutil.which("bash") or "bash", "--noprofile", "--norc", "-c", fake + command],
                         env={"PATH": ""}, input="/order desk\nSHA256:pin\n/new folder\n",
                         text=True, capture_output=True, timeout=5)
    prefix = ["-ISB", "Update-Intake.pyz"]
    args = ["--expect", edition, "--delivery", "/order desk", "--fingerprint", "SHA256:pin"]
    expected = [*prefix, "check", *args]
    if result == 0:
        expected += [*prefix, action, *args, "--output", "/new folder"]
    assert run.stdout.splitlines() == expected and run.returncode == result
