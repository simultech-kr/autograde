"""Opt-in, synthetic Python grading check. No course, learner, or persistent data."""
from __future__ import annotations

import io
import json
from pathlib import Path
import tempfile
import time
import zipfile

from .assignment_languages import authoring_languages
from .fixed_stdio_grader import FixedStdioContainerGrader, write_recipe
from .operations_grading_engine import check_grading_engine, check_instructor_image
from .platform_bundle import BundleStore
from .platform_grader import InfrastructureGradingError
from .python_workshop import build_workshop
from .workspace import WorkspaceBuilder


def _failure(code, summary, action):
    return dict(code=code, summary=summary, action=action)


def _compare(result, issue, expected):
    # A syntax/runtime failure can also earn zero. Require a normal run of
    # every case for both answers, just as during instructor publication.
    if issue or result.rubric.get("compile", {}).get("status") != "passed":
        return False
    outcome = "passed" if expected == 100 else "failed"
    return (result.max_score == 100 and result.score == expected and
            all(result.rubric.get(f"case_{i}", {}).get("status") == outcome for i in range(1, 6)))


def _exercise(root, runtime, image):
    # Only the reviewed resources in the installed wheel. Neither a URL nor a
    # form may supply code, a path, a test case, an image, or a command.
    sample = build_workshop()
    document = sample["document"]
    if len(document["tests"]) != 5 or document["negative_score"] != 0:
        raise ValueError("unexpected workshop revision")
    assessment, data = root / "assessment", root / "data"
    assessment.mkdir()
    data.mkdir()
    write_recipe(assessment)
    (data / "tests.json").write_text(json.dumps({k: document[k] for k in ("mode", "language", "tests")}),
                                      encoding="utf-8")
    store = BundleStore(root / "bundles")
    builder = WorkspaceBuilder(root / "work")
    with (zipfile.ZipFile(io.BytesIO(sample["grading"])) as sources,
          FixedStdioContainerGrader(runtime=runtime) as grader):
        for label, expected in (("solution", 100), ("negative", 0)):
            source = root / label
            source.mkdir()
            (source / "main.py").write_bytes(sources.read(label + "/main.py"))
            artifact = store.create_from_directory(source, kind="submission")
            workspace = builder.prepare(label, artifact.path, assessment, data,
                                        expected_source_sha256=artifact.digest)
            result, issue = grader.check_python_example(workspace=workspace, runner_image=image, max_score=100)
            if not _compare(result, issue, expected):
                return False
    return True


def exercise_python(runtime, image):
    """Run only after checking the locally installed image. Return fixed, public diagnostics."""
    if runtime not in {"docker", "podman"} or not image:
        return disabled()
    started = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix="autograde-python-check-") as tmp:
            passed = _exercise(Path(tmp).resolve(strict=True), runtime, image)
    except InfrastructureGradingError:
        return _failure("python_runtime_unavailable", "격리 환경에서 Python 3.12 실행을 확인하지 못했습니다.",
                        "승인한 fixed-stdio 이미지에 Python 3.12가 있는지, 컨테이너 실행 권한과 자원 한도를 확인하세요.")
    except Exception:
        # Errors can contain workspace paths, CLI output, or private image references.
        return _failure("python_check_failed", "Python 예제 준비 또는 채점 점검이 중단됐습니다.",
                        "서버 설치본의 자전거 대여료 예제 파일과 임시 폴더의 쓰기 권한·여유 공간을 확인하세요.")
    if not passed:
        return _failure("python_score_mismatch", "예제의 점수 또는 테스트별 실행 결과가 예상과 다릅니다.",
                        "과제 공개 전에 자전거 대여료 예제의 정답과 오답을 별도 초안에서 검증하고 항목별 결과를 확인하세요.")
    return dict(code="ok", summary="Python 3.12 실채점 통과 · 정답 100점, 오답 0점",
                solution_score=100, negative_score=0, tests_per_answer=5,
                elapsed_ms=round((time.monotonic() - started) * 1000), action="")


def disabled():
    return _failure("python_check_disabled", "이 서버에서 Python 과제 검증을 사용할 수 없습니다.",
                    "교수자 과제 등록, Python 허용 언어, 격리 채점 엔진과 승인 이미지 설정을 확인하세요.")


def check_configured_python(values):
    runtime = values["grading_runtime"]
    if (not values.get("instructor_assignment_web_enabled") or runtime not in {"docker", "podman"}
            or "python" not in authoring_languages(runtime, values.get("instructor_assignment_languages"))):
        return disabled()
    engine = check_grading_engine(runtime)
    if engine["code"] != "ok":
        return engine
    pin = values.get("instructor_runner_image")
    image = check_instructor_image(runtime, pin)
    return image if image["code"] != "ok" else exercise_python(runtime, pin)
