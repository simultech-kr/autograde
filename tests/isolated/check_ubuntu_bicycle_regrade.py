"""Isolated QA against the installed Ubuntu wheel and the approved R10.49.19 Python image.

Run in a fresh offline QA VM with .venv/bin/python -IB, passing the JSON output
of the approved amd64 grader's --check --json. No student data or real courses.
"""
import json
from importlib.resources import files
from pathlib import Path
import sys
import tempfile

import autograde
from autograde.operations_python import (
    BundleStore, FixedStdioContainerGrader, WorkspaceBuilder, build_workshop, write_recipe,
)

IMAGE = ("docker.io/library/autograde-kit-python-312-4427763a1ba36f5a@sha256:"
         "4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab")


def run(root, image):
    data, assessment = root / "data", root / "assessment"
    data.mkdir()
    assessment.mkdir()
    write_recipe(assessment)
    doc = build_workshop("python-bicycle")["document"]
    assert len(doc["tests"]) == 5
    (data / "tests.json").write_text(json.dumps({k: doc[k] for k in ("mode", "language", "tests")}))
    store = BundleStore(root / "bundles")
    builder = WorkspaceBuilder(root / "work")
    sources = files(autograde).joinpath("workshops/python_bicycle/instructor")
    attempts = []
    with FixedStdioContainerGrader(runtime="docker") as grader:
        for label, expected, errors in (("partial", 60, [3, 4]), ("solution", 100, [])):
            folder = root / label
            folder.mkdir()
            (folder / "main.py").write_bytes(sources.joinpath(label + ".py").read_bytes())
            artifact = store.create_from_directory(folder, kind="submission")
            work = builder.prepare(label, artifact.path, assessment, data, expected_source_sha256=artifact.digest)
            result, issue = grader.check_python_example(workspace=work, runner_image=image, max_score=100)
            assert not issue and result.rubric["compile"]["status"] == "passed"
            assert result.score == expected and result.max_score == 100
            for i in range(1, 6):
                assert result.rubric[f"case_{i}"]["status"] == ("failed" if i in errors else "passed")
            attempts.append(dict(example=label, score=result.score, failed_cases=errors))
    return dict(passed=True, synthetic=True, production_approved=False, tests_per_answer=5, attempts=attempts)


if __name__ == "__main__":
    if not sys.flags.isolated or not __debug__ or sys.prefix == sys.base_prefix:
        sys.exit("Use .venv/bin/python -IB without optimization")
    assert Path(autograde.__file__).resolve().is_relative_to(Path(sys.prefix))
    probe = json.loads(Path(sys.argv[1]).read_bytes())
    assert probe["ok"] is True and probe["probe"] == "ok" and probe["arch"] == "amd64"
    assert probe["runner_image"] == IMAGE
    with tempfile.TemporaryDirectory(prefix="ubuntu-bicycle-") as staging:
        print("BICYCLE-CHECK", json.dumps(run(Path(staging).resolve(), IMAGE)))
