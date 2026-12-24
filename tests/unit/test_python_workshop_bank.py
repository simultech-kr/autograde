"""The packaged exercise bank must match the reviewed offline teacher sources."""
from __future__ import annotations

import io
import json
from pathlib import Path
import runpy
import zipfile

import pytest

from autograde import assignment_admin, python_workshop
from autograde.platform_state import PlatformConflict, PlatformStateStore
from autograde.settings import AppPaths


ROOT = Path(__file__).resolve().parents[2]
LESSONS = ROOT / "examples/python-workshop/lessons"
COURSE = "come2201"
BANK = ROOT / "src/autograde/workshops/python_lessons.json"
OFFLINE = runpy.run_path(str(LESSONS / "build.py"))


def test_reviewed_package_data_reproduces_the_named_sources():
    bank = {}
    for name in OFFLINE["LESSONS"]:
        folder = LESSONS / name
        sources = {f: (folder / f).read_text(encoding="utf-8")
                   for f in ("README.md", "starter.py", "negative.py", "solution.py")}
        sources["tests.json"] = json.loads((folder / "tests.json").read_bytes())
        bank["python-" + name] = sources
    assert python_workshop.PRESETS == ("python-bicycle", *bank.keys())
    assert BANK.read_text(encoding="utf-8") == json.dumps(bank, sort_keys=True, ensure_ascii=False, indent=2) + "\n"
    assert python_workshop.build_workshop() == python_workshop.build_workshop("python-bicycle")


@pytest.mark.parametrize("name", OFFLINE["LESSONS"])
def test_packaged_originals_match_each_offline_import(name, tmp_path, monkeypatch):
    with zipfile.ZipFile(io.BytesIO(OFFLINE["lesson_zip"](name))) as original:
        monkeypatch.chdir(tmp_path)
        exercise = python_workshop.build_workshop("python-" + name)
        assert exercise["document"] == json.loads(original.read("document.json"))
        assert exercise["starter"] == original.read("starter.zip")
        assert exercise["grading"] == original.read("grading.zip")
    public = assignment_admin._zip_files(exercise["starter"], "python")
    private, configuration = assignment_admin._grading_bundle(exercise["grading"], "python")
    assert set(public) == {"README.md", "main.py"}
    assert set(private) == {"solution/main.py", "negative/main.py", "tests.json"}
    assert public["main.py"] not in private.values()
    assert configuration == {k: exercise["document"][k] for k in ("negative_score", "tests")}


def test_catalog_only_exposes_explicit_practice_fields(monkeypatch):
    # Keep catalog rendering independent of answer archives.
    monkeypatch.setattr(python_workshop, "_archive_files", lambda _: pytest.fail("unexpected ZIP build"))
    rows = python_workshop.workshop_catalog()
    assert tuple(row["preset"] for row in rows) == python_workshop.PRESETS
    assert [row["practice_count"] for row in rows] == [3, 2, 2, 2, 2]
    assert [(row["example_input"], row["example_output"]) for row in rows] == [
        ("30", "0"), ("8 4 45", "OK"), ("5\n75 70 99 62 35", "3"),
        ("6\n12 12 4 7 7 7", "12 4 7"), ("3\nB 4\nM 9\nD 2", "M 9"),
    ]
    for row in rows:
        assert set(row) == {"preset", "title", "topic", "introduction", "example_input", "example_output",
                            "test_count", "practice_count", "max_score"}
        assert row["title"] and row["topic"] and row["test_count"] == 5 and row["max_score"] == 100
        assert row["introduction"] and "##" not in row["introduction"]
    assert "70 이상" in rows[2]["introduction"]
    rows[1]["title"] = ""
    assert python_workshop.workshop_catalog()[1]["title"] == "녹음실 예약 판정"


@pytest.mark.parametrize("preset", ["", "python-", "01-studio", "../python-bicycle", "python-bicycle ",
                                    "python-02-signal/solution.py", None, 4, [], {}])
def test_invalid_preset_never_becomes_a_resource_path(monkeypatch, preset):
    monkeypatch.setattr(python_workshop, "files", lambda _: pytest.fail("should reject before resource access"))
    with pytest.raises(ValueError, match="목록"):
        python_workshop.build_workshop(preset)


def test_corrupt_bank_never_publishes_changed_test_or_private_text(tmp_path, monkeypatch):
    resources = tmp_path / "workshops"
    resources.mkdir()
    (resources / BANK.name).write_text(BANK.read_text(encoding="utf-8").replace('"public": false',
                                                                              '"public": true'), encoding="utf-8")
    monkeypatch.setattr(python_workshop, "files", lambda _: tmp_path)
    for fn in [python_workshop.workshop_catalog, lambda: python_workshop.build_workshop("python-04-votes")]:
        with pytest.raises(ValueError, match="버전"):
            fn()


def test_creation_is_private_and_retries_do_not_change_another_draft(tmp_path, monkeypatch):
    paths = AppPaths.from_value(tmp_path / "data").ensure()
    monkeypatch.setattr(assignment_admin.RunnerImageAvailabilityChecker, "check", lambda self, image: None)
    admin = assignment_admin.AssignmentAdminService(
        PlatformStateStore(paths.database), paths, grading_runtime="docker",
        runner_image="registry.example.edu/autograde/fixed-stdio@sha256:" + "a" * 64)
    for preset in python_workshop.PRESETS:
        kwargs = dict(creation_key="request-for-" + preset, preset=preset)
        draft = admin.create_python_workshop(COURSE, **kwargs)
        assert draft["visibility"] == "draft" and not draft["published_assignment_id"]
        assert draft["opens_at"] is None and draft["due_at"] is None and draft["latest_check"] is None
        assert {item["role"] for item in draft["uploads"]} == {"starter", "solution", "negative"}
        assert draft["title"] == python_workshop.build_workshop(preset)["document"]["title"]
        assert admin.create_python_workshop(COURSE, **kwargs) == draft
    with pytest.raises(PlatformConflict):
        admin.create_python_workshop(COURSE, creation_key="request-for-python-02-signal", preset="python-04-votes")
    assert len(admin.list_drafts(COURSE)) == len(python_workshop.PRESETS)
