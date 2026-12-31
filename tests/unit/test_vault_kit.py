"""Match issued archive dependencies, shell documentation, unit layout and guard against silent omissions."""
from hashlib import sha256
from html import unescape
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import ZipFile

import pytest

pytest.importorskip("fcntl")
from scripts import build_ubuntu_vault as kit
from scripts.portal_installer import vault_units as units


@pytest.fixture(scope="module")
def package():
    folder = os.getenv("AUTOGRADE_SOURCE_TEST_KITS")
    if not folder:
        pytest.skip("Need the issued Ubuntu media")
    raw = kit.package(Path(folder).resolve(strict=True))
    assert raw == kit.package(Path(folder).resolve(strict=True))
    with ZipFile(BytesIO(raw)) as z:
        assert len(set(z.namelist())) == len(z.namelist()) == 17
        assert all(p == kit.BUNDLE + "/" + Path(p).name for p in z.namelist())
        return {Path(n).name:z.read(n) for n in z.namelist()}


def test_listing(package):
    lines = "".join(f"{sha256(raw).hexdigest()}  {name}\n" for name, raw in sorted(package.items()) if name!="SHA256SUMS")
    assert lines.encode() == package["SHA256SUMS"]
    assert package[kit.NAME] == kit.build()
    assert package["START.html"] == kit.render()
    assert sha256(package[kit.kit.NAME]).hexdigest() == kit.BASE


@pytest.mark.parametrize("name",["RECOVERY.html","START.html","GUIDE.html", "SCHEDULE.md", "README.md"])
def test_offline_routes(package, name):
    text = package[name].decode()
    hrefs = re.findall('href="([^"]+)"', text) if name.endswith(".html") else re.findall(r"\]\(([^)]+)\)", text)
    assert hrefs and all(dst.startswith("#") or dst.split("#")[0] in package for dst in hrefs)
    assert all(flag not in text for flag in ("@@STYLE@@","@@SCRIPT@@","../testing/","../output/"))
    if name in ("START.html", "GUIDE.html"):
        assert "RECOVERY.html" in hrefs and "default-src 'none'" in text
    if name=="GUIDE.html":
        blocks = re.findall(r"<pre[^>]*><code>(.*?)</code></pre>", text, re.S)
        assert len(blocks)==10
        assert all(unescape(b) in package["SCHEDULE.md"].decode() for b in blocks)


@pytest.mark.parametrize("kind,at", [("service",None),("timer","18:00"),("timer","00:00"),("timer","23:59")])
def test_actual_tool_creates_the_approved_service_and_schedule(package, kind, at, tmp_path):
    tool = tmp_path / kit.NAME
    tool.write_bytes(package[kit.NAME])
    cmd = [sys.executable,"-ISB",tool,"unit","--kind",kind]
    if at:
        cmd += ["--at",at]
    assert subprocess.check_output(cmd,timeout=10).decode() == units.render(kind,at)
    assert units.TOOL.name == kit.NAME


@pytest.mark.parametrize("command",["suspend","resume","save","preflight","restore","backup"])
def test_no_direct_maintenance_or_restore_from_a_shell(package,command,tmp_path):
    tool = tmp_path / kit.NAME
    tool.write_bytes(package[kit.NAME])
    args = ["ubuntu"] if command in ("suspend","resume") else []
    proc = subprocess.run([sys.executable,"-ISB",tool,command,*args],capture_output=True,timeout=15,
                          cwd=tmp_path, env={"PATH":"/usr/bin:/bin","HOME":str(tmp_path)})
    assert proc.returncode != 0 and not proc.stderr
    result = json.loads(proc.stdout)
    assert result["ok"] is False and result["restore_authorized"] is False and result["production_approved"] is False
    assert str(tmp_path) not in proc.stdout.decode()
    assert list(tmp_path.iterdir()) == [tool]
