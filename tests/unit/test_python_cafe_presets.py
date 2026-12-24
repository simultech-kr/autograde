"""Match the optional one-click café presets to the reviewed classroom materials."""
import json
from pathlib import Path

import pytest

from autograde import assignment_admin, python_semester, python_workshop
from autograde.assignment_documents import starter_readme


ROOT = Path(__file__).resolve().parents[2]
BANK = ROOT / "src/autograde/workshops/python_cafe.json"
KEYS = ("python-cafe-01-functions", "python-cafe-02-validation", "python-cafe-03-receipt")


def reviewed(key):
    path = ROOT / "examples/python-first-class" / key.removeprefix("python-cafe-")
    source = {name: (path / name).read_text(encoding="utf-8")
              for name in ("README.md", "starter.py", "negative.py", "solution.py")}
    source["tests.json"] = json.loads((path / "tests.json").read_bytes())
    return source


def test_cafe_is_separate_from_the_existing_lesson_bank_and_schedule():
    assert python_workshop.CAFE_PRESETS == KEYS
    assert python_workshop.DRAFT_PRESETS == (python_workshop.QUICK_START, *python_workshop.PRESETS, *KEYS)
    assert not set(KEYS).intersection(python_workshop.PRESETS)
    assert len(python_semester.STEPS) == 10
    assert set(python_semester.bank()) == set(python_semester.STEPS)
    assert json.loads(BANK.read_bytes()) == {key: reviewed(key) for key in KEYS}


@pytest.mark.parametrize("key", KEYS)
def test_cafe_preset_uses_the_exact_reviewed_public_and_private_materials(key, monkeypatch, tmp_path):
    source = reviewed(key)
    monkeypatch.chdir(tmp_path)
    lesson = python_workshop.build_workshop(key)
    doc = lesson["document"]
    assert doc == python_workshop._lesson_document(source)
    assert doc["description"] == source["README.md"].strip()
    assert (doc["language"], doc["platform"], doc["mode"]) == ("python", "linux", "direct")
    assert doc["opens_at"] is doc["due_at"] is None
    assert [t["weight"] for t in doc["tests"]] == [20] * 5
    assert [t["public"] for t in doc["tests"]] == [True, True, False, False, False]
    assert assignment_admin.practice_examples(doc) == [
        {name: case[name] for name in ("title", "input", "output")} for case in doc["tests"][:2]]
    public = assignment_admin._zip_files(lesson["starter"], "python")
    assert public == {"main.py": source["starter.py"].encode(), "README.md": starter_readme(doc).encode()}
    private, config = assignment_admin._grading_bundle(lesson["grading"], "python")
    assert config == source["tests.json"] == json.loads(private.pop("tests.json"))
    assert config["negative_score"] == 60
    assert private == {f"{name}/main.py": source[name + ".py"].encode() for name in ("negative", "solution")}
    for case in doc["tests"][2:]:
        for field in ("title", "hint", "evaluation"):
            assert all(case[field].encode() not in data for data in public.values())
        assert ("\n" + case["input"]).encode() not in public["README.md"]


def test_cafe_cards_use_only_public_summaries_without_building_archives(monkeypatch):
    monkeypatch.setattr(python_workshop, "_archive_files", lambda _: pytest.fail("unexpected ZIP build"))
    rows = python_workshop.cafe_catalog()
    assert tuple(entry["preset"] for entry in rows) == KEYS
    for entry in rows:
        source = reviewed(entry["preset"])
        title, intro = source["README.md"].split("\n## ", 1)[0].split("\n", 1)
        sample = source["tests.json"]["tests"][0]
        assert entry["topic"]
        assert entry == dict(preset=entry["preset"], title=title.removeprefix("# "),
                             topic=entry["topic"], introduction=intro.strip().replace("**", ""),
                             example_input=sample["input"].rstrip(), example_output=sample["output"].rstrip(),
                             test_count=5, practice_count=2, max_score=100)
    rows[0]["title"] = ""
    assert python_workshop.cafe_catalog()[0]["title"] == "캠퍼스 카페 01 · 주문별 결제 금액"


@pytest.mark.parametrize("fault", ["missing", "invalid", "altered"])
def test_unverified_cafe_data_cannot_be_displayed_or_imported(fault, monkeypatch, tmp_path):
    resources = tmp_path / "workshops"
    resources.mkdir()
    if fault == "altered":
        bank = json.loads(BANK.read_bytes())
        bank[KEYS[0]]["tests.json"]["tests"][2]["public"] = True
        (resources / BANK.name).write_text(json.dumps(bank, ensure_ascii=False), encoding="utf-8")
    elif fault == "invalid":
        (resources / BANK.name).write_bytes(b"\xff")
    monkeypatch.setattr(python_workshop, "files", lambda _: tmp_path)
    with pytest.raises(ValueError):
        python_workshop.cafe_catalog()
    for key in KEYS:
        with pytest.raises(ValueError):
            python_workshop.build_workshop(key)


def test_unrecognized_cafe_key_is_never_looked_up(monkeypatch):
    monkeypatch.setattr(python_workshop, "files", lambda _: pytest.fail("unexpected file access"))
    for key in ("python-cafe-01-functions/solution.py", "../python-cafe-02-validation", "python-cafe-"):
        with pytest.raises(ValueError):
            python_workshop.build_workshop(key)
