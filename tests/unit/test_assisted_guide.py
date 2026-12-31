"""Check the new error reference without running the installer or a server."""
from html import escape, unescape
import os
import re
import subprocess

import pytest

if os.name != "posix":
    pytest.skip("Offline operator instructions use Bash and POSIX paths", allow_module_level=True)

from scripts import build_connection_update as kit
from scripts.portal_update import assisted_guide as guide
from scripts.portal_update.assisted_diagnostics import CATALOG

PIN = "d9" * 32
OLD = "Autograde-Portal-Update-6927bcf50145"
NEW = "Autograde-Portal-Maintenance-6927bcf50145"


@pytest.mark.parametrize("platform,sibling", [("mac", "START.html"), ("ubuntu", "Mac.html")])
def test_only_tool_location_and_pin_change_in_operator_steps(platform, sibling):
    base = (kit.connection_guide.render(kit.PIN, kit.connection_release)
            if platform == "mac" else guide.ubuntu_connection_guide.render())
    page = guide.render(platform, PIN)
    assert kit.PIN not in page and OLD not in page
    assert page.count(PIN) == page.count(f"{NEW}/{kit.NAME}") == 2
    start = '<section id="prepare">'
    assert page[page.index(start):] == base[base.index(start):].replace(OLD, NEW).replace(kit.PIN, PIN)
    for edition in ("standard", "google"):
        assert page.count(kit.connection_release.INSTALLERS[edition, 2]) == 1

    links = re.findall(r'href="([^"]+)"', page)
    assert [link for link in links if not link.startswith("#")] == [sibling]
    anchors = [link for link in links if link.startswith("#")]
    assert len(anchors) == 17 and anchors == re.findall(r'href="([^"]+)"', base)
    assert all(page.count(f'id="{link[1:]}"') == 1 for link in anchors)
    assert page.index("</nav>") < page.index(f'href="{sibling}"') < page.index('<details id="support">') < page.index(start)
    blocks = re.findall(r"<pre><code>(.*?)</code></pre>", page, re.S)
    assert len(blocks) == 12
    for block in blocks:
        subprocess.run(["/bin/bash", "-n"], text=True, input=unescape(block), env={}, check=True)


@pytest.mark.parametrize("platform", ["mac", "ubuntu"])
def test_offline_reference_covers_all_failure_codes_and_states(platform):
    page = guide.render(platform, PIN)
    assert "default-src 'none'" in page
    assert not re.search(r"<(script|link|img|iframe|form|object)\b", page)
    help_text = page.split('<details id="support">')[1].split("</details>")[0]
    assert "<summary>" in help_text and "<input" not in help_text
    for state in ("previous_restored", "recovery_required", "unknown"):
        assert f"<dt><code>{state}</code></dt>" in help_text
    for phrase in ("실패 응답 JSON 한 줄만", "명령줄", "경로", "인증 정보", "학생 정보", "원본 로그",
                   "자동으로 재시도하지 않습니다", "upgrade-plan", "AMD64", "원인은 확인되지 않았습니다"):
        assert phrase in help_text
    assert CATALOG
    for code, (stage, message, action) in CATALOG.items():
        assert help_text.count(f"<dt><code>{escape(code)}</code>") == 1
        assert f"<small>{escape(stage)}</small></dt><dd><b>{escape(message)}</b>{escape(action)}</dd>" in help_text


def test_catalog_entries_are_text_only(monkeypatch):
    text = '<script src="remote">&'
    monkeypatch.setitem(CATALOG, text, (text, text, text))
    page = guide.render("ubuntu", PIN)
    assert text not in page and page.count(escape(text)) == 5


@pytest.mark.parametrize("pin", [None, kit.PIN, "f" * 63, "F" * 64, "a" * 64 + "\n", "<script>"])
def test_unusable_and_original_tool_pins_rejected(pin):
    with pytest.raises(ValueError, match="지문"):
        guide.render("mac", pin)


def test_other_platform_rejected():
    with pytest.raises(ValueError, match="Ubuntu"):
        guide.render("windows", PIN)


@pytest.mark.parametrize("platform,source", [("mac", kit.connection_guide), ("ubuntu", guide.ubuntu_connection_guide)])
def test_source_changed_even_outside_replacements_is_rejected(monkeypatch, platform, source):
    original = source.render
    monkeypatch.setattr(source, "render", lambda *args: original(*args) + " ")
    with pytest.raises(ValueError, match="지문"):
        guide.render(platform, PIN)
