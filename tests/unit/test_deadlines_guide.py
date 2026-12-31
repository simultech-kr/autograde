"""Keep operator commands aligned with the one-way migration without touching an installation."""
from html import unescape
import os
import re
import subprocess
from types import SimpleNamespace

import pytest

from scripts import build_deadlines_update as kit
from scripts.portal_update.deadlines_guide import page


@pytest.fixture(params=[True, False], ids=["mac", "ubuntu"])
def guide(request):
    mac = request.param
    raw = page(mac=mac, pin=kit.PIN, release=kit.release)
    assert raw == page(mac=mac, pin=kit.PIN, release=kit.release)
    text = raw.decode()
    commands = [unescape(s) for s in re.findall(r"<pre><code>(.*?)</code></pre>", text, re.S)]
    return mac, text, commands


def test_static_page_uses_only_local_anchors_and_sibling_guide(guide):
    mac, text, _ = guide
    assert 'lang="ko"' in text and "default-src 'none'" in text
    assert not re.search(r"<(script|iframe|img|form|object|embed|link)\b|\b(?:src|on\w+)=", text, re.I)
    anchors = re.findall('id="([^"]+)"', text)
    assert len(anchors) == len(set(anchors))
    links = re.findall('href="([^"]+)"', text)
    assert links.pop(0) == ("START.html" if mac else "Mac.html")
    assert links and all(link.startswith('#') and link[1:] in anchors for link in links)
    assert "prefers-color-scheme:dark" in text and "@media print" in text
    assert 'aria-controls="upgrade-command"' in text and "운영 출하 보류" in text
    assert ("launchd" if mac else "systemd") in text


def test_edition_selection_matches_exact_installer_and_fingerprint(guide):
    mac, text, commands = guide
    assert len(commands) == 10
    assert text.count(kit.PIN) == 2
    for index, edition in enumerate(("standard", "google")):
        start = text.index(f'data-edition="{edition}"')
        panel = text[start:text.index("</div>", start)]
        setup = commands[index]
        assert f'tool="$media/{kit.FOLDER}/{kit.NAME}"' in setup
        assert f'zip="$media/Autograde-Portal-Review-{kit.LABEL}/candidate/portal/Autograde-Portal-{edition}.zip"' in setup
        checksum = "shasum -a 256" if mac else "sha256sum"
        assert f'{checksum} "$tool" "$zip"' in setup
        assert 'test -s "$root/installation.json"' in setup and 'test -d "$cache/wheels"' in setup
        assert re.findall(r'<code class="pin">([^<]+)</code>', panel) == [kit.PIN, kit.release.INSTALLERS[edition, 2]]
        assert kit.release.INSTALLERS[edition, 1] not in text


def test_no_reverse_action_and_no_migration_before_first_start(guide):
    _, text, commands = guide
    assert "rollback" not in text and "sudo" not in text
    assert 'PIP_NO_INDEX=1' in commands[2] and 'npm_config_offline=true' in commands[2]
    assert 'python3.12 -ISB "$tool" --root "$root" --installer "$zip" "$@"' in commands[2]
    assert '--profile "$root/deployment.json"' in commands[2]
    assert commands[3:5] == ['classroom_update upgrade-plan', 'classroom_server stop && classroom_server status']
    assert 'classroom_server backup --destination "$vault"' in commands[5]
    assert 'rehearse-restore' in commands[6] and '--compare-data-root "$root/data"' in commands[6]
    assert commands[7:] == [
        'classroom_update upgrade --backup "$archive" --backup-sha256 "$digest"',
        'classroom_server start && classroom_server status && classroom_server check',
        'classroom_update recover-upgrade && classroom_update upgrade-plan',
    ]
    for marker in ("offline_checks_passed=true", "원본 DB는 28", "원본 DB가 29로 이전", "학생별 마감 연장·이력",
                   "갱신 후 29 백업", "previous-restored", "switch-completed", "no-pending-upgrade"):
        assert marker in text
    assert "DB가 아직 28일 수 있습니다" in text.split("up-to-date")[1].split("</dd>")[0]


@pytest.mark.skipif(os.name != "posix", reason="The packaged server instructions use Bash")
def test_each_copied_block_is_independently_valid_bash(guide):
    for command in guide[2]:
        subprocess.run(["/bin/bash", "-n"], input=command, check=True, text=True)


@pytest.mark.parametrize("change", ["tool", "installer", "direction"])
def test_reject_unreviewed_versions_or_malformed_hash(change):
    release = SimpleNamespace(COMMITS=kit.release.COMMITS.copy(), INSTALLERS=kit.release.INSTALLERS.copy())
    pin = kit.PIN
    if change == "direction":
        release.COMMITS = {1: release.COMMITS[2], 2: release.COMMITS[1]}
    elif change == "installer":
        release.INSTALLERS["google", 2] = '<a href="/">'
    else:
        pin = ""
    with pytest.raises(ValueError):
        page(mac=False, pin=pin, release=release)
