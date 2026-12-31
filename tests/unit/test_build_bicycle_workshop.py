"""Test the offline envelope independently of the instructor and student ZIPs."""

from base64 import b64decode, b64encode
from hashlib import sha256
import json
import os
import re
import shutil

import pytest

from scripts import build_bicycle_workshop as workshop


@pytest.fixture
def assets(tmp_path, monkeypatch):
    for name in ("bicycle_workshop.html", "bicycle_workshop.css", "bicycle_workshop_runtime.js"):
        shutil.copyfile(workshop.HERE / name, tmp_path / name)
    # The builder wraps the application after the Python runtime. Include
    # literal slots and CRLF to catch accidental multi-pass replacements.
    (tmp_path / "bicycle_workshop.js").write_bytes(b'const example = "@@DATA@@";\r\n')
    monkeypatch.setattr(workshop, "HERE", tmp_path)
    monkeypatch.setattr(workshop, "EVIDENCE", tmp_path)
    for key in workshop.PHOTOS:
        raw = b"\x89PNG\r\n\x1a\n" + key.encode()
        (tmp_path / f"{key}-1366.png").write_bytes(raw)
        monkeypatch.setitem(workshop.PHOTOS, key, sha256(raw).hexdigest())
    payload = dict(runtimeData={"bridge": "<script>\nrun();\n</script>"},
                   lesson={"task": "자전거 </script><script>alert(1)</script> @@SCRIPT@@ <!--"},
                   exports={"student": "student-zip", "instructor": "teacher-zip"})
    monkeypatch.setattr(workshop.inputs, "collect", lambda folder, instructor: payload)
    return tmp_path


def _policy(text):
    return "'sha256-" + b64encode(sha256(text.encode("utf-8")).digest()).decode("ascii") + "'"


def test_reproducible_html_escaping_and_csp(assets, capsys):
    page = assets / "first.html"
    args = ["--folder", str(assets), "--instructor", str(assets / "teacher.zip")]
    workshop.main([*args, "--output", str(page)])
    raw = page.read_bytes()
    assert capsys.readouterr().out == f"{sha256(raw).hexdigest()}  first.html\n"
    other = assets / "second.html"
    workshop.main([*args, "--output", str(other)])
    assert other.read_bytes() == raw
    if os.name != "nt":
        assert not (page.stat().st_mode & 0o077)
    html = raw.decode("utf-8")
    assert html.count("</script>") == 2 and "\r" not in html
    data, = re.findall(r'<script id="workshopData" type="application/json">(.*?)</script>', html, re.S)
    assert "<" not in data and "자전거" in data and r"\u003c/script>" in data
    payload = json.loads(data)
    assert payload == workshop.collect(assets, assets / "teacher.zip")
    assert set(payload["photos"]) == {"teacher", "improvement", "queue"}
    for key, uri in payload["photos"].items():
        kind, value = uri.split(",")
        assert kind == "data:image/png;base64"
        assert b64decode(value, validate=True) == (assets / f"{key}-1366.png").read_bytes()
    code, = re.findall("<script>(.*?)</script>", html, re.S)
    style, = re.findall("<style>(.*?)</style>", html, re.S)
    assert code.startswith("(()=>{") and code.endswith("})();")
    assert code.index("'workshopData').remove()") < code.index("runWorkshopPython") < code.index("@@DATA@@")
    policy, = re.findall(r'http-equiv="Content-Security-Policy" content="([^"]+)"', html)
    assert f"style-src {_policy(style)}" in policy
    assert f"script-src {_policy(code)} " + _policy("\nrun();\n") in policy
    assert "connect-src 'none'" in policy and "'unsafe-inline'" not in policy


@pytest.mark.parametrize("key", ["queue", "improvement", "teacher"])
def test_pinned_screen_evidence(assets, key):
    (assets / f"{key}-1366.png").write_bytes(b"\x89PNG\r\n\x1a\nsubstitute")
    page = assets / "workshop.html"
    with pytest.raises(ValueError, match="SHA256"):
        workshop.build(assets, assets / "teacher.zip", page)
    assert not page.exists()


@pytest.mark.parametrize("bridge", ["callback()", "<script></script>", "<script>a</script><script>b</script>"])
def test_rejects_ambiguous_bridge(assets, bridge):
    with pytest.raises(ValueError, match="bridge"):
        workshop.render({"runtimeData": {"bridge": bridge}})


@pytest.mark.parametrize("source,fragment", [
    ("bicycle_workshop.css", "</STYLE>"),
    ("bicycle_workshop.js", "</ScRiPt>"),
    ("bicycle_workshop.html", "@@DATA@@"),
])
def test_rejects_broken_inline_sources(assets, source, fragment):
    with (assets / source).open("a", encoding="utf-8") as stream:
        stream.write(fragment)
    with pytest.raises(ValueError):
        workshop.build(assets, assets / "teacher.zip", assets / "result.html")


def test_exclusive_creation_even_if_destination_appears_late(assets, monkeypatch):
    output = assets / "result.html"

    def publish_before_write(payload):
        output.write_bytes(b"keep me")
        return "<html></html>"

    monkeypatch.setattr(workshop, "render", publish_before_write)
    for _ in range(2):
        with pytest.raises(FileExistsError):
            workshop.build(assets, assets / "teacher.zip", output)
        assert output.read_bytes() == b"keep me"
    with pytest.raises(ValueError, match="html"):
        workshop.build(assets, assets / "teacher.zip", assets / "teacher.zip")
