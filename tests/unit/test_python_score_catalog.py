"""Verify the server's quiz chooser against the independently generated offline workbook."""
from collections import Counter
from hashlib import sha256
from importlib.resources import files
from itertools import product
import json

import pytest

from autograde import python_score_catalog as scores, python_term_archive as archive
from scripts.score_workshop import problems, server_catalog
from test_workbook_import import bundles, rows  # noqa: F401 -- fixture runs actual JS export code


def _spec(choices):
    return ",".join(f"{kind}-{value}" for kind, value in zip(problems.PARAMETERS, choices, strict=True)
                    if value is not None)


def _resource():
    return files("autograde").joinpath("workshops").joinpath("python_score_catalog.json")


def test_same_reviewed_inputs_and_default_zip_as_the_offline_exercises():
    assert server_catalog.generate() == _resource().read_bytes()
    raw = scores.catalog("count-75,streak-80,best-4")
    assert sha256(raw).hexdigest() == "da9eae00e3848ac32766549f33124277dc299f841d5b18ac5c714badc006352a"


def test_all_subsets_in_teaching_order_even_without_a_browser():
    counts = Counter()
    for values in product(*((None, *options) for options in problems.PARAMETERS.values())):
        spec = _spec(values)
        if not spec:
            continue
        blob = scores.catalog(spec)
        assert len(blob) <= 32 << 10
        docs = archive.read_archive(blob)
        assert docs.digests == tuple(archive._WORKBOOK_HASHES[key] for key in spec.split(","))
        counts[len(docs)] += 1
    assert counts == {1: 22, 2: 153, 3: 324}


def test_every_combination_matches_offline_writer_byte_for_byte(bundles):
    assert len(bundles) == 499
    for values, workbook in bundles.items():
        assert scores.catalog(_spec(values)) == workbook


def test_only_short_student_question_and_explicit_public_examples_are_visible():
    public = scores.public_examples()
    assert public.keys() == archive._WORKBOOK_HASHES.keys()
    for key, item in public.items():
        kind, n = key.split("-")
        contents = problems.lesson(kind, int(n))
        cases = contents["tests.json"]["tests"]
        assert set(item) == {"title", "description", "examples"}
        assert item["title"] == contents["README.md"].splitlines()[0].removeprefix("# ")
        assert 20 <= len(item["description"]) <= 170 and n in item["description"]
        assert len(item["examples"]) == 3
        assert item["examples"] == [dict(input=c["input"], output=c["output"]) for c in cases
                                    if c["public"] and c.get("practice")]
        visible = json.dumps(item, ensure_ascii=False)
        assert all(c["input"].strip() not in visible and c["title"] not in visible for c in cases if not c["public"])
        assert not any(word in visible for word in ["solution", "negative", "비공개", "def ", "return "])
    public["count-75"]["examples"][0]["input"] = "other class"
    assert "other class" not in str(scores.public_examples())


@pytest.mark.parametrize("spec", [
    None, b"count-75", ["count-75"], 1, True, "", ",", "count-75,", ",streak-85", "count-75,,best-4",
    "count-75,count-75", "streak-50,streak-85", "best-3,count-90", "streak-60,count-55,best-5",
    "best-0", "best-1", "best-6", "count-76", "count-95", "streak-5", "streak-100", "count-075",
    "COUNT-75", "count-７５", "best-3\n", " count-70", "../count-75", "count-75\0", "best-3," * 1024,
])
def test_only_canonical_inputs_accepted_before_reading_private_data(monkeypatch, spec):
    monkeypatch.setattr(scores, "_lessons", lambda: pytest.fail("invalid selector read private data"))
    with pytest.raises(ValueError, match="실습 문제"):
        scores.catalog(spec)


@pytest.mark.parametrize("mutation", ["missing", "truncated", "extra", "non_text", "wrong_key", "wrong_zip"])
def test_resource_damage_fails_closed_before_preview_or_import(monkeypatch, tmp_path, mutation):
    path = tmp_path / "workshops" / "python_score_catalog.json"
    path.parent.mkdir()
    data = json.loads(_resource().read_bytes())
    if mutation == "extra":
        data["best-6"] = data["best-5"]
    elif mutation == "wrong_key":
        data["count-75"] = data["count-70"]
    elif mutation == "wrong_zip":
        data["best-5"] = "UEsDBA=="
    elif mutation == "non_text":
        data["count-75"] = None
    if mutation != "missing":
        path.write_text("{" if mutation == "truncated" else json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(scores, "files", lambda _: tmp_path)
    scores._lessons.cache_clear()
    try:
        with pytest.raises(ValueError, match="설치 파일"):
            scores.public_examples()
        with pytest.raises(ValueError, match="설치 파일"):
            scores.catalog("count-75")
    finally:
        scores._lessons.cache_clear()
