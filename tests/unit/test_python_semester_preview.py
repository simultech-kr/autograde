"""The instructor-only preview must never pass as a public, student-facing template."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
from zipfile import ZipFile

import pytest

from autograde import python_lab_browser as public, python_semester

SOURCE = Path(__file__).resolve().parents[2] / "examples/python-workshop/semester/build_preview.py"


def test_faculty_preview_is_private_and_bound_to_runtime_and_rubrics(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(str(SOURCE.parent))
    build = runpy.run_path(str(SOURCE))
    test = dict(lessons=[], worker="private worker", bridge="<script>reviewed bridge</script>",
                version="3.12.7", pyodide="test", assets={}, notices=[{"text": "test </script>"}])
    page = (b'<script type="application/json" id="data">' +
            json.dumps(test, separators=(",", ":")).replace("<", r"\u003c").encode() + b"</script>")
    path = tmp_path / public.PACKAGE
    with ZipFile(path, "x") as z:
        z.writestr(public.PAGE, page)
    monkeypatch.setattr(public, "PAGE_SHA256", sha256(page).hexdigest())
    monkeypatch.setattr(public, "PACKAGE_SHA256", sha256(path.read_bytes()).hexdigest())
    rendered = build["render"](path)
    assert rendered == build["render"](path)
    with pytest.raises(public.LabUnavailable):
        public.validate_template(rendered)
    text = rendered.decode()
    assert "교수자 전용" in text and "정답 포함" in text and "모의 채점" in text
    assert "connect-src 'none'" in text and "unsafe-inline" not in text and "allow-same-origin" not in text
    assert "localStorage" not in text and "sessionStorage" not in text
    for content in (re.search(r"<style>(.*?)</style>",text,re.S)[1],
                    re.search(r"<script>(.*?)</script>",text,re.S)[1],"reviewed bridge"):
        assert "'sha256-" + b64encode(sha256(content.encode()).digest()).decode() + "'" in text
    data = json.loads(text.split('id="data">',1)[1].split("</script>",1)[0])
    assert data["notices"] == test["notices"] and data["worker"] == test["worker"]
    assert [row["key"] for row in data["lessons"]] == list(python_semester.STEPS)
    for row in data["lessons"]:
        fixture = python_semester.lesson(row["key"])
        assert row["tests"] == fixture["tests.json"]["tests"]
        assert row["solution"] == fixture["solution.py"]
        assert row["negative"] == fixture["negative.py"]
        assert row["starter"] == fixture["starter.py"]
    path.write_bytes(b"changed")
    with pytest.raises(public.LabUnavailable):
        build["render"](path)
