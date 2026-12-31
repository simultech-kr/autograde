"""No accounts, browser sessions or released ZIPs required."""
from base64 import b64decode, b64encode
from hashlib import sha256
from pathlib import Path
import re
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_faculty_validation as bundle
finally:
    sys.path.pop(0)


@pytest.fixture
def inputs(tmp_path, monkeypatch):
    prior = tmp_path / "prior.zip"
    with ZipFile(prior, "w") as z:
        z.writestr("START.html", bundle.travel.launch.render(portable=True))
        z.writestr(bundle.travel.WORKSHOP, b"old workshop")
        z.writestr(bundle.travel.GALLERY, b"old gallery")
        z.writestr(bundle.travel.STUDENT, b"same student")
        z.writestr("operations/instructor-only.zip", b"do not share")
    monkeypatch.setattr(bundle, "ORIGINAL", sha256(prior.read_bytes()).hexdigest())
    monkeypatch.setattr(bundle, "STUDENT_SHA", sha256(b"same student").hexdigest())
    screens = tmp_path / "수업 폴더"
    screens.mkdir()
    for name in bundle.SCREENS:
        (screens / name).write_bytes(name.encode())
        monkeypatch.setitem(bundle.SCREENS, name, sha256(name.encode()).hexdigest())
    (screens / "unknown.png").write_bytes(b"unreviewed image")
    return prior, screens


def test_replay_confinement_csp_and_role_separation(inputs, tmp_path):
    output = tmp_path / "teacher.zip"
    first = bundle.build(*inputs, output=output)
    assert first["release"] == "R10.49.18" and first["workshop_release"] == "R10.49.17"
    assert first["audience"] == "instructor" and first["production_approved"] is first["signed"] is False
    assert bundle.build(*inputs, check=output) == first
    assert first == bundle.build(*inputs, output=tmp_path / "another.zip")
    with ZipFile(output) as z:
        expected = {"START.html", "README.md", "SHA256SUMS", bundle.travel.WORKSHOP,
                    bundle.travel.GALLERY, bundle.travel.STUDENT}
        assert set(z.namelist()) == expected
        assert z.read(bundle.travel.STUDENT) == b"same student"
        assert z.read(bundle.travel.WORKSHOP) == b"old workshop"
        assert z.read(bundle.travel.GALLERY) == b"old gallery"
        assert z.read("SHA256SUMS") == bundle.checksums({k: z.read(k) for k in expected - {"SHA256SUMS"}})
        page = z.read("START.html").decode()
        assert "R10.49.17" in page and "R10.49.18" in page
        assert "connect-src 'none'" in page and "img-src data:" in page
        for tag in ["style", "script"]:
            body, = re.findall(f"<{tag}>(.*?)</{tag}>", page, re.S)
            assert "'sha256-" + b64encode(sha256(body.encode()).digest()).decode() + "'" in page
        names = [b64decode(data).decode() for data in re.findall(r'data:image/png;base64,([^"]+)', page)]
        assert sorted(names) == sorted(bundle.SCREENS)
    with pytest.raises(ValueError):
        bundle.build(*inputs, output=output)
    output.write_bytes(b"modified")
    with pytest.raises(ValueError):
        bundle.build(*inputs, check=output)


@pytest.mark.parametrize("name", list(bundle.SCREENS))
def test_modified_capture_rejected(inputs, name, tmp_path):
    output = tmp_path / "blocked.zip"
    (inputs[1] / name).write_bytes(b"different picture")
    with pytest.raises(ValueError, match="원본"):
        bundle.build(*inputs, output=output)
    assert not output.exists()


def test_original_and_output_paths_guarded(inputs, tmp_path):
    prior, screens = inputs
    with pytest.raises(ValueError):
        bundle.build(prior, screens, output=screens / "new.zip")
    with pytest.raises(ValueError):
        bundle.build(prior, screens)
    with pytest.raises(ValueError):
        bundle.build(prior, screens, output=tmp_path / "teacher.zip", check=prior)
    prior.write_bytes(b"non-zip")
    with pytest.raises(ValueError, match="R10.49.17"):
        bundle.build(prior, screens, output=tmp_path / "blocked.zip")
    assert not (tmp_path / "blocked.zip").exists()
