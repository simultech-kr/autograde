"""The offline station guide must never take commands from the release metadata."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
import json
import re

import pytest

from scripts.station61_start import render


def records():
    reports, servers = {}, {}
    for cpu in ("amd64", "arm64"):
        file = f"Autograde-Station-R10.49.61-ubuntu-{cpu}.pyz"
        reports[cpu] = dict(file=file, cpu=cpu, release="R10.49.61", checked=True, trial=True,
                            production_approved=False, signed=False, size=57_000_000,
                            sha256=sha256(file.encode()).hexdigest())
        for edition in ("standard", "google"):
            name = f"Autograde-Server-R10.49.61-{edition}-ubuntu-{cpu}.zip"
            servers[name] = sha256(name.encode()).hexdigest()
    return reports, servers


def test_deterministic_catalog_is_limited_to_matching_ubuntu_files():
    reports, servers = records()
    original = deepcopy((reports, servers))
    raw = render(reports, servers)
    assert (reports, servers) == original
    assert len(raw) < 32 * 1024
    data = json.loads(re.search(rb"const catalog = (.*?);", raw)[1])
    assert set(data) == set(reports)
    for cpu, row in data.items():
        report = reports[cpu]
        assert row["tool"] == [report["file"], report["sha256"]]
        for edition in ("standard", "google"):
            name = f"Autograde-Server-R10.49.61-{edition}-ubuntu-{cpu}.zip"
            assert row[edition] == [name, servers[name]]
    reports["amd64"]["user_message"] = "</script><script>unexpected()</script>"
    servers["Autograde-Server-R10.49.61-google-macos-arm64.zip"] = "not-an-ubuntu-file"
    assert render(reports, servers) == raw


def test_no_external_resources_and_exact_csp():
    page = render(*records()).decode()
    assert "default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'" in page
    for tag in ("script", "style"):
        block, = re.findall(fr"<{tag}>(.*?)</{tag}>", page, re.S)
        digest = b64encode(sha256(block.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{digest}'" in page
    assert not re.search(
        r"unsafe-|https?:|url\(|<link\b|\s(?:src|style|on\w+)=|innerHTML|eval\(|fetch\(|XMLHttpRequest|"
        r"WebSocket|localStorage|sessionStorage|document\.cookie|indexedDB|sendBeacon|clipboard\.read", page, re.I)
    assert set(re.findall(r'href="(.*?)"', page)) == {"amd64/README.md", "arm64/README.md"}
    assert "prefers-color-scheme:dark" in page and ":focus-visible" in page


def test_offline_steps_and_explicit_image_opt_in():
    page = render(*records()).decode()
    assert "미서명" in page and "신뢰하는 별도 경로" in page
    assert "실제 Google 로그인은 현장에서 별도로 확인" in page
    ids = re.findall(r'\bid="([^"]+)"', page)
    assert len(ids) == len(set(ids))
    controls = re.findall(r'role="tab" id="tab-([^"]+)" aria-controls="([^"]+)"', page)
    assert controls == [(k, k) for k in ("files", "check", "restore", "load", "result")]
    for key, name in controls:
        assert f'id="{name}" role="tabpanel" aria-labelledby="tab-{key}"' in page
    copies = re.findall(r'data-copy="(.*?)" aria-label="[^"]+"', page)
    assert copies == ["arch", "sum", "verify", "preflight", "rehearse", "capacity", "recheck"]
    assert set(copies) <= set(ids)
    assert "navigator.clipboard.writeText" in page and "range.selectNodeContents" in page
    checkboxes = re.findall(r'<input type="checkbox"[^>]+>', page)
    assert len(checkboxes) == 2 and all("checked" not in control for control in checkboxes)
    assert page.count("--install-grader") == 1
    assert "byId(permission).checked ? ' --install-grader' : ''" in page
    assert "window.addEventListener('pageshow', init)" in page
    assert "dpkg --print-architecture" in page and "sha256sum" in page
    assert "sudo" not in page
    for flag in ("--verify-only", "--preflight", "--rehearse", "--capacity", "--students", "--verify-result"):
        assert flag in page


@pytest.mark.parametrize("key,value", [
    ("cpu", "amd64"), ("trial", False), ("checked", 1), ("signed", True), ("production_approved", True),
    ("release", "R10.49.62"), ("file", 'x"; touch unexpected'), ("size", True), ("size", 0),
    ("sha256", "a" * 64 + "\n"), ("sha256", "</script>unexpected"), ("sha256", None),
])
def test_wrong_station_or_untrusted_value_stops_generation(key, value):
    reports, servers = records()
    reports["arm64"][key] = value
    with pytest.raises(ValueError) as exc:
        render(reports, servers)
    assert "unexpected" not in str(exc.value)


def test_all_six_pins_are_required_and_distinct():
    reports, servers = records()
    for key in servers:
        others = servers.copy()
        del others[key]
        for bad in (others, {**others, key: "bad"}, {**others, key: reports["amd64"]["sha256"]}):
            with pytest.raises(ValueError):
                render(reports, bad)
    with pytest.raises(ValueError):
        render({"arm64": reports["arm64"]}, servers)
