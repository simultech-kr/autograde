"""Exercise the offline room and its compressed seat template without a release ZIP."""
from base64 import b64decode, b64encode
import gzip
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
import re
import runpy
from zipfile import ZipFile

import pytest


field = runpy.run_path(str(Path(__file__).resolve().parents[2] / "scripts/build_portal_field.py"))
build = field["build"]
PUBLIC = {
    "worker": "public worker", "bridge": "<script>function bridge(){}</script>",
    "assets": {"example": "ZGF0YQ=="}, "notices": [{"text": "고지 </script><script>breakout()</script>"}],
    "version": "probe", "pyodide": "public runtime",
}


@pytest.fixture
def lab(tmp_path, monkeypatch):
    # Substitute only the test archive's identity. The normal size, digest,
    # ZIP parsing, selection of fields and pinned runner checks still run.
    payload = dict(PUBLIC, lessons=["PRIVATE_LESSON"], answers=["PRIVATE_ANSWER"], student_key="PRIVATE_STUDENT")
    data = json.dumps(payload).replace("<", r"\u003c")
    buffer = BytesIO()
    with ZipFile(buffer, "w") as archive:
        archive.writestr("Autograde-Python-Lab.html",
                         'PRIVATE_PREFIX<script type="application/json" id="data">' + data + '</script>PRIVATE_SUFFIX')
    raw = buffer.getvalue()
    path = tmp_path / field["LAB"][0]
    path.write_bytes(raw)
    pin = path.name, len(raw), sha256(raw).hexdigest()
    monkeypatch.setitem(field["delivery"].RELEASES["R10.39"], "student", pin)
    monkeypatch.setitem(build.__globals__, "LAB", pin)
    return path


def test_public_zip_pin_checked_before_opening_archive(tmp_path, monkeypatch):
    name, size, digest = field["LAB"]
    assert (name, size, digest) == (
        "Autograde-Python-Lab.zip", 6854339, "87acc332015485c058c44e7fa26310ff2551fcace6f25d2947973454598f6f6c")
    assert field["delivery"].RELEASES["R10.38"]["student"] == field["LAB"]
    assert field["delivery"].RELEASES["R10.39"]["student"] == field["LAB"]
    source = tmp_path / name
    target = tmp_path / "room.html"
    monkeypatch.setitem(build.__globals__, "ZipFile", lambda *_: pytest.fail("unreviewed archive was opened"))
    for data in (b"", b"wrong archive", b"x" * size):
        source.write_bytes(data)
        with pytest.raises(ValueError, match="검토한 파일"):
            build(source, target)
    with source.open("wb") as file:
        file.truncate(size + 1)
    with pytest.raises(ValueError, match="invalid file"):
        build(source, target)
    assert not target.exists()


def test_builder_does_not_follow_aliases_or_replace_files(lab, tmp_path):
    new = tmp_path / "fresh.html"
    keep = tmp_path / "keep.html"
    keep.write_bytes(b"keep")
    link = tmp_path / "alias.html"
    link.symlink_to(keep)
    dangling = tmp_path / "absent.html"
    dangling.symlink_to(new)
    folder = tmp_path / "alias"
    folder.symlink_to(tmp_path, target_is_directory=True)
    for output in (keep, link, dangling, folder / new.name, tmp_path / "wrong.zip"):
        with pytest.raises(ValueError):
            build(lab, output)
    assert keep.read_bytes() == b"keep"
    assert link.is_symlink() and dangling.is_symlink()
    src = tmp_path / "linked.zip"
    src.symlink_to(lab)
    for source in (src, folder / lab.name):
        with pytest.raises(ValueError, match="linked"):
            build(source, new)
    src.unlink()
    src.hardlink_to(lab)
    with pytest.raises(ValueError, match="invalid file"):
        build(src, new)
    assert not new.exists()


def test_creation_still_exclusive_if_another_job_finishes_during_render(lab, tmp_path, monkeypatch):
    output = tmp_path / "race.html"

    def race(_):
        output.write_bytes(b"other")
        return b"overwrite"

    monkeypatch.setitem(build.__globals__, "render", race)
    with pytest.raises(FileExistsError):
        build(lab, output)
    assert output.read_bytes() == b"other"


def _pin(text):
    return "'sha256-" + b64encode(sha256(text.encode()).digest()).decode() + "'"


def _data(page, name):
    return page.split('id="' + name + '">', 1)[1].split('</script>', 1)[0]


def _check_policy(page):
    # Compute the pins from the actual emitted text, independent of the generator.
    policy, = re.findall(r'http-equiv="Content-Security-Policy" content="([^"]+)"', page)
    css, = re.findall(r"<style>(.*?)</style>", page, re.S)
    code, = re.findall(r"<script>(.*?)</script>", page, re.S)
    assert page.count("</script>") == 3
    scripts = "script-src " + _pin(code)
    expected = {"default-src 'none'", "form-action 'none'", "base-uri 'none'", "connect-src 'none'",
                "style-src " + _pin(css)}
    expected.update({"frame-src 'self'", "worker-src blob:"})
    scripts += " " + _pin("function bridge(){}") + " 'wasm-unsafe-eval'"
    assert set(policy.split("; ")) == expected | {scripts}
    return code


def test_deterministic_room_embeds_only_the_public_runtime_and_pins_gzip(lab, tmp_path):
    output = tmp_path / "field.html"
    record = build(lab, output)
    data = output.read_bytes()
    assert data == field["render"](lab.read_bytes())
    assert output.stat().st_mode & 0o077 == 0
    assert record == dict(release="R10.39", bytes=len(data), sha256=sha256(data).hexdigest(),
                          public_lab_sha256=sha256(lab.read_bytes()).hexdigest(), production_approved=False)
    room = data.decode()
    controller = _check_policy(room)
    assert field["_text"](field["STATIC"] / "model.js") in controller
    assert field["_text"](field["STATIC"] / "network.js") in controller
    assert field["_text"](field["STATIC"] / "readiness.js") in controller
    assert field["_station_copy"]() in controller
    assert field["_text"](field["STATIC"] / "room.js") in controller
    assert json.loads(_data(room, "licenses")) == PUBLIC["notices"]
    bundle = b64decode(_data(room, "bundle"), validate=True)
    assert f'const TEMPLATE_HASH="{sha256(bundle).hexdigest()}";' in controller
    assert int.from_bytes(bundle[4:8], "little") == 0
    seat = gzip.decompress(bundle).decode()
    program = _check_policy(seat)
    for script in (program, controller):
        assert field["_text"](field["RUNNER"]) in script
        assert field["_text"](field["STATIC"] / "probes.js") in script
    assert field["_text"](field["STATIC"] / "seat.js") in program
    assert "FieldModel" not in program
    assert "FieldNetwork" not in program and "stationText" not in program
    assert _data(seat, "room") == "@@ROOM@@" and seat.count("@@ROOM@@") == 1
    assert json.loads(_data(seat, "runtime")) == PUBLIC
    for page in (room, seat):
        assert "PRIVATE_" not in page
        assert "<script>breakout()" not in page


def test_runner_drift_and_broken_template_fail_before_publication(lab, tmp_path, monkeypatch):
    output = tmp_path / "room.html"
    changed = tmp_path / "runner.js"
    changed.write_bytes(field["RUNNER"].read_bytes() + b"// drift")
    with monkeypatch.context() as patch:
        patch.setitem(build.__globals__, "RUNNER", changed)
        with pytest.raises(ValueError, match="실행기"):
            build(lab, output)

    original = field["_text"]
    for marker, replacement in (("@@ROOM@@", ""), ("@@ROOM@@", "@@ROOM@@@@ROOM@@"),
                                ("@@CSP@@", ""), ("@@CODE@@", "<script>extra</script>@@CODE@@")):
        def changed_text(path):
            content = original(path)
            return content.replace(marker, replacement) if path.name == "seat.html" else content

        monkeypatch.setitem(build.__globals__, "_text", changed_text)
        with pytest.raises(ValueError):
            build(lab, output)
    assert not output.exists()


def test_no_policy_is_issued_for_a_malformed_frame_or_oversized_script(lab, tmp_path, monkeypatch):
    with pytest.raises(ValueError, match="실행 프레임"):
        field["_page"]("seat", "run()", bridge="<script>run()", RUNTIME="{}")
    oversized = tmp_path / "large.js"
    with oversized.open("wb") as file:
        file.truncate(256 * 1024 + 1)
    monkeypatch.setitem(build.__globals__, "RUNNER", oversized)
    output = tmp_path / "room.html"
    with pytest.raises(ValueError, match="invalid file"):
        build(lab, output)
    assert not output.exists()
