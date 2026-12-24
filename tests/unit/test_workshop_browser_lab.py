"""Checks on the self-contained student artifact that don't need a browser or network."""
import base64
import hashlib
import json
from pathlib import Path
import re
import runpy
import shutil
import zipfile

import pytest


HERE = Path(__file__).resolve().parents[2] / "examples/python-workshop/browser"
BUILD = runpy.run_path(str(HERE / "build_lab.py"))
EXERCISES = runpy.run_path(str(HERE / "exercises.py"))["exercises"]


@pytest.mark.parametrize("name", ["starter.py", "README.md"])
def test_changed_public_lesson_requires_review(name, tmp_path, monkeypatch):
    key = "02-signal"
    lesson = tmp_path / key
    shutil.copytree(HERE.parent / "lessons" / key, lesson)
    (lesson / name).write_text("NOT REVIEWED", encoding="utf-8")
    monkeypatch.setitem(EXERCISES.__globals__, "LESSONS", tmp_path)
    with pytest.raises(ValueError, match="제목과 시작 코드"):
        EXERCISES()


def test_lesson_data_cannot_add_executable_tags_or_change_browser_policy():
    marker = "</script><script>THIS_IS_DATA()</script>"
    runtime = dict(scripts=marker, assets={}, pyodide="stub", version="3.12.7",
                   notices=[{"text": marker}], unrelated="PRIVATE")
    page = BUILD["render"](runtime, EXERCISES()).decode()
    assert marker not in page and "PRIVATE" not in page and "@@" not in page
    scripts = re.findall(r"<script(?: [^>]*)?>(.*?)</script>", page, re.S)
    assert len(scripts) == 2
    data = json.loads(scripts[0])
    assert data["worker"].startswith(marker)
    assert data["notices"][0]["text"] == marker
    assert data["lessons"] == EXERCISES()
    policy = re.search(r'Content-Security-Policy" content="([^"]+)"', page).group(1)
    for key in ["default-src 'none'", "worker-src blob:", "connect-src 'none'", "base-uri 'none'",
                "form-action 'none'", "frame-src 'self'"]:
        assert key in policy
    for broad in ["'unsafe-eval'", "'unsafe-inline'", "https:", "http:"]:
        assert broad not in policy
    for content in (scripts[1], data["bridge"][8:-9], re.search(r"<style>(.*?)</style>", page, re.S)[1]):
        digest = base64.b64encode(hashlib.sha256(content.encode()).digest()).decode()
        assert f"'sha256-{digest}'" in policy


def test_archive_contains_exactly_practice_page_and_no_adjacent_files(tmp_path):
    lab = tmp_path / "Autograde-Python-Lab.html"
    lab.write_bytes(b"PUBLIC")
    (tmp_path / "teacher.zip").write_bytes(b"PRIVATE")
    pack = BUILD["pack"]
    path = pack(lab)
    first = path.read_bytes()
    assert pack(lab).read_bytes() == first
    with zipfile.ZipFile(path) as archive:
        assert archive.namelist() == [lab.name]
        assert archive.read(lab.name) == b"PUBLIC"
