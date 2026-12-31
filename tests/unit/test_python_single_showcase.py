"""Content boundaries of the one-file, no-account professor demo."""
from base64 import b64decode, b64encode
import gzip
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import shutil

import pytest

from scripts.python_showcase import build as demo


class Parts(HTMLParser):
    def __init__(self):
        super().__init__()
        self.tags = []
        self.scripts = []
        self.css = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        self.current = tag

    def handle_data(self, text):
        if self.current == "script":
            self.scripts.append(text)
        if self.current == "style":
            self.css.append(text)

    def handle_endtag(self, tag):
        self.current = None


def original():
    packages = Path(os.getenv("AUTOGRADE_SOURCE_TEST_KITS", demo.HERE.parents[2] / "output"))
    path = packages / "Autograde-Python-Streak-R10.49.46/student/Autograde-Python-Streak.html"
    if not path.is_file():
        pytest.skip("Requires the issued .46 student practice file")
    return path


def test_standalone_has_only_the_original_public_app_and_three_captures(tmp_path):
    source = original()
    dest = tmp_path / "professor.html"
    digest = demo.build(source, dest)
    assert demo.build(source, tmp_path / "repeat.html") == digest
    with pytest.raises(FileExistsError):
        demo.build(source, dest)
    assert sha256(dest.read_bytes()).hexdigest() == digest
    html = dest.read_text()
    assert "@@" not in html and "faculty/instructor.zip" not in html and "file://" not in html
    p = Parts()
    p.feed(html)
    assert len(p.scripts) == 2 and len(p.css) == 1
    assert gzip.decompress(b64decode(p.scripts[0], validate=True)) == source.read_bytes()
    csp, = [a["content"] for tag, a in p.tags if tag == "meta" and a.get("http-equiv") == "Content-Security-Policy"]
    for block in (p.scripts[1], p.css[0]):
        assert "'sha256-" + b64encode(sha256(block.encode()).digest()).decode() + "'" in csp
    assert {"default-src 'none'", "connect-src 'none'", "base-uri 'none'", "form-action 'none'"} <= set(csp.split("; "))
    frame, = [a for name, a in p.tags if name == "iframe"]
    assert frame["sandbox"].split() == ["allow-scripts", "allow-downloads"] and "src" not in frame
    media = [a["src"] for _, a in p.tags if "src" in a]
    assert len(media) == 3 and not any("href" in a for _, a in p.tags)
    for data, filename in zip(media, demo.SCREENS.values()):
        assert data.startswith("data:image/png;base64,")
        assert b64decode(data.split(",")[1], validate=True) == (demo.EVIDENCE / filename).read_bytes()
    assert "innerHTML" not in p.scripts[1] and not re.search(r"localStorage|sessionStorage|fetch\(", p.scripts[1])


@pytest.mark.parametrize("source", ("unverified", "linked", "capture", "record"))
def test_cannot_add_an_unverified_document_or_student_record(tmp_path, monkeypatch, source):
    dest = tmp_path / "demo.html"
    path = tmp_path / "practice.html"
    if source == "unverified":
        path.write_bytes(b"private answers")
    elif source == "linked":
        path.symlink_to(original())
    else:
        path = original()
        shutil.copytree(demo.EVIDENCE, tmp_path / "portal")
        monkeypatch.setattr(demo, "EVIDENCE", tmp_path / "portal")
        fake = demo.EVIDENCE / "semester.png"
        fake.write_bytes(b"private student data")
        if source == "record":
            index = demo.EVIDENCE / "standard.json"
            data = json.loads(index.read_bytes())
            data["screenshots"]["semester.png"] = sha256(fake.read_bytes()).hexdigest()
            index.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        demo.build(path, dest)
    assert not dest.exists()
