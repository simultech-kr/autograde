"""Synthetic fixtures exercise the paired report renderer without live deployments."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess
import sys

import pytest


SCRIPT = Path(__file__).resolve().parents[2] / "scripts/render_portal_hosts.py"
view = runpy.run_path(str(SCRIPT))
rehearsal = runpy.run_path(str(Path(__file__).with_name("test_render_python_web_capacity.py")))["rehearsal"]


def encoded(obj):
    return json.dumps(obj).encode()


def digest(data):
    return sha256(data).hexdigest()


@pytest.fixture
def reports(monkeypatch):
    mac = rehearsal()
    mac.update(kit_sha256=view["KIT"], runner_sha256=view["RUNNER"], image_sha256=view["IMAGE"])
    run = mac["runs"][0]
    run["checks"]["browser_practice"] = True
    run["web_capacity"].update(students=60, submissions=120, replays=24, improved=30, regressed=30,
                               portal_results=120, previous_verified=60, verified_logouts=60,
                               practice_downloads=60, web_submissions=120)
    linux = deepcopy(mac)
    linux.update(os="Ubuntu 24.04.3 LTS", arch="aarch64", python="3.12.3",
                 started_utc="2026-12-16T18:00:00Z")
    linux["runs"][0]["web_capacity"].update(
        first_visible_seconds={"p95": 13.125, "max": 20}, final_visible_seconds={"p95": 14.001, "max": 22},
        first_result_seconds={"p95": 5, "max": 6}, retries=dict(web_429=0, web_busy=4))
    monkeypatch.setitem(view["render"].__globals__, "MAC_REPORT", digest(encoded(mac)))
    return encoded(mac), linux


def test_render_compares_observed_portal_times_and_does_not_overwrite(reports, tmp_path):
    mac, linux = reports
    ubuntu = encoded(linux)
    mac_path, linux_path = tmp_path / "one.json", tmp_path / "two.json"
    mac_path.write_bytes(mac)
    linux_path.write_bytes(ubuntu)
    output = tmp_path / "view.html"
    args = mac_path, linux_path, digest(ubuntu), output
    result = view["build"](*args)
    content = output.read_bytes()
    assert content == view["render"](mac, ubuntu, digest(ubuntu))
    assert result == dict(sha256=digest(content), release="R10.35", synthetic=True, production_approved=False)
    page = content.decode()
    for text in ("로그인 및 과제 조회", "연습 ZIP 다운로드", "7.125초", "9.875초", "13.125초", "14.001초",
                 "최대 22.000초", "최신 점수는 60점, 최고점은 100점", "57명 이상", "서버 지연 4회",
                 "Ubuntu 24.04.3 LTS", "2026. 12. 17. 03:00", "HTTPS", "실제 브라우저", "운영 승인은 별도",
                 "@media print", "max-width:760px", digest(mac), digest(ubuntu), view["KIT"], view["RUNNER"], view["IMAGE"]):
        assert text in page
    assert page.count('<th scope="row">') == 8
    assert page.index("7.125초") < page.index("9.875초") < page.index("13.125초") < page.index("14.001초")
    assert all(token not in page for token in ("<script", "://", str(tmp_path), "<img", "href="))
    css = page.split("<style>")[1].split("</style>")[0].encode()
    assert "default-src 'none'; style-src 'sha256-" + b64encode(sha256(css).digest()).decode() + "'" in page
    with pytest.raises(ValueError):
        view["build"](*args)
    assert output.read_bytes() == content


@pytest.mark.parametrize("invalid", [
    "mac", "ubuntu", "swapped", "duplicate", "failed", "checks", "other_os", "other_arch", "missing",
    "student", "synthetic", "production_approved", "kit_sha256", "runner_sha256", "image_sha256",
    "image_platform", "count", "workers", "timing", "impossible", "nonfinite", "repeat", "older",
])
def test_reject_mismatched_or_unreviewed_evidence(reports, invalid):
    mac, linux = reports
    trial = linux["runs"][0]
    m = trial["web_capacity"]
    if invalid in {"kit_sha256", "runner_sha256", "image_sha256"}:
        linux[invalid] = "0" * 64
    elif invalid == "failed":
        trial["checks"]["tls_portal"] = False
    elif invalid == "checks":
        trial["checks"].pop("browser_practice")
    elif invalid == "other_os":
        linux.update(os="Darwin", arch="arm64")
    elif invalid == "other_arch":
        linux.update(arch="x86_64", image_platform="linux/amd64")
    elif invalid == "missing":
        m.pop("practice_seconds")
    elif invalid == "student":
        m["student_name"] = "private"
    elif invalid in {"synthetic", "production_approved"}:
        linux[invalid] = not linux[invalid]
    elif invalid == "image_platform":
        linux["image_platform"] = "linux/amd64"
    elif invalid == "count":
        m["portal_results"] -= 1
    elif invalid == "workers":
        m["workers"] = 8
    elif invalid == "timing":
        m["first_visible_seconds"]["max"] = 900
    elif invalid == "impossible":
        m["final_visible_seconds"]["p95"] = 0
    elif invalid == "nonfinite":
        m["final_visible_seconds"]["max"] = float("nan")
    elif invalid == "repeat":
        linux["runs"].append(trial)
    elif invalid == "older":
        linux["os"] = "Ubuntu 22.04 LTS"
    data = encoded(linux)
    if invalid == "duplicate":
        data = b'{"passed":true,' + data[1:]
    if invalid == "mac":
        mac += b"\n"
    if invalid == "swapped":
        mac, data = data, mac
    pin = digest(data + b"\n") if invalid == "ubuntu" else digest(data)
    with pytest.raises(ValueError):
        view["render"](mac, data, pin)


def test_cli_requires_independent_ubuntu_pin(tmp_path):
    target = tmp_path / "report.html"
    result = subprocess.run([sys.executable, SCRIPT, "--mac", "one.json", "--ubuntu", "two.json",
                             "--output", target], capture_output=True, check=False)
    assert result.returncode == 2 and b"Traceback" not in result.stderr and not target.exists()
