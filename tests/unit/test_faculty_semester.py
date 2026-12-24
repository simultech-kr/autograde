"""Small, synthetic faculty archives. The full release rehearsal runs in isolated Chrome."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_faculty_semester as demo
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Local packaging host")
delivery = demo.delivery


def pin(name, raw):
    return name, len(raw), sha256(raw).hexdigest()


def fixture_page():
    css, js = "main{}", 'location.hash="export";document.querySelector("#export a");'
    return (f"""<meta content="style-src '{demo._hash(css)}'; script-src '{demo._hash(js)}'">"""
            f"""<style>{css}</style><header>Previous</header><main><section class="hero">"""
            '<h1>Activity</h1><div class="flex start-actions"></div><aside class="example"></aside>'
            '</section><section class="demo" id="flow"></section><section id="export"></section>'
            f'</main><script>{js}</script>').encode()


@pytest.fixture
def resources(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    teacher = root / "previous.zip"
    checker = root / demo.CHECKER
    files = {name: name.encode() for name in delivery.PREVIEWS[demo.PREVIOUS]}
    files["START-HERE.html"] = fixture_page()
    teacher.write_bytes(delivery._pack_preview(files))
    monkeypatch.setitem(delivery.RELEASES[demo.PREVIOUS], "instructor", pin(teacher.name, teacher.read_bytes()))
    options = {"examples": {n: b64encode(n.encode()).decode() for n in demo.PAIRS}}
    content = ("\nconst settings=" + json.dumps(options) + ";").encode()
    checker.write_bytes(content)
    monkeypatch.setattr(demo, "CHECKER_SIZE", len(content))
    monkeypatch.setattr(demo, "CHECKER_SHA256", sha256(content).hexdigest())
    return teacher, checker, root / demo.OUTPUT


def test_keeps_reviewed_lesson_files_and_pins_every_new_public_download(resources, monkeypatch):
    old, page, result = resources
    data = demo.bundle(old, page)
    monkeypatch.setitem(delivery.RELEASES[demo.RELEASE], "instructor", pin(demo.OUTPUT, data))
    assert demo.build(old, page, result)["sha256"] == sha256(data).hexdigest()
    assert result.read_bytes() == data
    with ZipFile(BytesIO(data)) as package, ZipFile(old) as original:
        assert sorted(package.namelist()) == sorted(delivery.PREVIEWS[demo.RELEASE])
        for key in delivery.PREVIEWS[demo.PREVIOUS] - {"START-HERE.html"}:
            assert package.read(key) == original.read(key)
        assert package.read(demo.CHECKER) == page.read_bytes()
        for name in demo.PAIRS:
            assert package.read("samples/semester-" + name) == name.encode()
        html = package.read("START-HERE.html").decode()
        for tag in ("style", "script"):
            inline = html.split(f"<{tag}>")[1].split(f"</{tag}>")[0]
            assert html.count(demo._hash(inline)) == 1
        for path in delivery.CHECK_FILES:
            assert f'href="{path}"' in html
        assert 'location.hash="legacy"' in html
    with pytest.raises(FileExistsError):
        demo.build(old, page, result)
    assert result.read_bytes() == data


@pytest.mark.parametrize("index", [0, 1])
def test_rejects_changed_input_before_parsing_it(resources, index):
    path = resources[index]
    raw = bytearray(path.read_bytes())
    raw[0] ^= 1
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        demo.build(*resources)
    assert not resources[-1].exists()


@pytest.mark.parametrize("index", [0, 1])
@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_rejects_linked_inputs(resources, index, kind):
    path = resources[index]
    other = path.rename(path.with_suffix(".real"))
    if kind == "symlink":
        path.symlink_to(other)
    else:
        path.hardlink_to(other)
    with pytest.raises(ValueError):
        demo.build(*resources)
    assert not resources[-1].exists()


def test_rejects_unpinned_result_before_creating_archive(resources):
    with pytest.raises(ValueError):
        demo.build(*resources)
    assert not resources[-1].exists()


@pytest.mark.parametrize("name", ("other.zip", "student.zip"))
def test_only_instructor_output_name_is_accepted(resources, name):
    teacher, checker, result = resources
    wrong_name = result.with_name(name)
    with pytest.raises(ValueError):
        demo.build(teacher, checker, wrong_name)
    assert not wrong_name.exists()


def test_samples_reject_unexpected_names_even_if_fixture_pin_changes(resources, monkeypatch):
    content = resources[1].read_bytes().replace(b"best.zip", b"../x.zip")
    monkeypatch.setattr(demo, "CHECKER_SHA256", sha256(content).hexdigest())
    with pytest.raises(ValueError):
        demo.samples(content)
