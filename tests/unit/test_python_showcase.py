"""Keep the offline faculty preview restricted to the checked synthetic lesson."""
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import sys
from zipfile import ZipFile

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_python_showcase as preview
finally:
    sys.path.pop(0)

sample = runpy.run_path(str(Path(__file__).with_name("test_python_capacity_review.py")))["sample"]
image = runpy.run_path(str(Path(__file__).with_name("test_build_faculty_tour.py")))["_image"]


@pytest.fixture
def lesson(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    for i, name in enumerate(preview.tour.CLASS_SCREENS):
        (root / name).write_bytes(image(i))
    pin, _ = preview.tour._screens(root, preview.tour.CLASS_SCREENS)
    monkeypatch.setattr(preview.tour, "CLASS_REVIEWED", pin)
    (root / "trial.json").write_text(json.dumps(dict(preview.tour.CLASS_TRIAL, notes="private trial memo")))
    (root / "answer.zip").write_bytes(b"private key")
    record = sample(8, students=20)
    record["runs"][0]["checks"].update(dict.fromkeys(preview.report.REQUIRED, True))
    kit = preview.release
    pins = kit.RELEASES[preview.VERSION]
    record.update(kit_sha256=pins[kit.KIT], runner_sha256=pins[kit.RUNNER],
                  image_sha256="457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6")
    (root / "record.json").write_text(json.dumps(record))
    return root, root / "record.json", root / "presentation.zip"


def test_showcase_is_self_contained_and_leaves_answers_and_private_data_out(lesson):
    root, metrics, dest = lesson
    digest = preview.build(root, metrics, dest)
    assert digest == sha256(dest.read_bytes()).hexdigest()
    assert digest == preview.build(root, metrics, root / "copy.zip")
    with ZipFile(dest) as archive:
        urls = re.findall('href="([^"]+)"', archive.read("START.html").decode())
        assert urls == ["lesson.html", preview.CLASSROOM, "writing.html"]
        assert sorted(archive.namelist()) == sorted(["START.html", *urls])
        assert b"private trial memo" not in archive.read("lesson.html")
        assert "모의 수업 통과" in archive.read(preview.CLASSROOM).decode()
        assert "화면 시안" in archive.read("writing.html").decode()
    with pytest.raises(FileExistsError):
        preview.build(root, metrics, dest)
    assert digest == sha256(dest.read_bytes()).hexdigest()


@pytest.mark.parametrize("defect", ["identity", "screen", "kit", "students", "evidence"])
def test_rejects_inconsistent_runs_before_creating_the_zip(lesson, defect):
    root, metrics, dest = lesson
    record = json.loads(metrics.read_bytes())
    if defect == "screen":
        (root / preview.tour.CLASS_SCREENS[0]).write_bytes(image(10))
    elif defect == "identity":
        (root / "trial.json").write_text(json.dumps(dict(preview.tour.CLASS_TRIAL, synthetic=False)))
    elif defect == "kit":
        record["kit_sha256"] = "f" * 64
    elif defect == "students":
        record["runs"][0]["web_capacity"]["students"] = 19
    else:
        del record["runs"][0]["checks"]["receipt_feedback"]
    metrics.write_text(json.dumps(record))
    with pytest.raises(ValueError):
        preview.build(root, metrics, dest)
    assert not dest.exists()
