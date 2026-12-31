"""Release the local Python exercise picker on the reviewed .43 institutional base."""
from __future__ import annotations

from argparse import ArgumentParser
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile

if __package__:
    from . import build_workbook_institution as previous
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_workbook_institution as previous

VERSION = "R10.49.44"
PARENT = "d636b448a5c1dd5e577e3cef0f905370b5b05377"
ADDITIONS = {
    "src/autograde/instructor_score_picker.py", "src/autograde/python_score_catalog.py",
    "src/autograde/workshops/python_score_catalog.json",
}
RECIPE = "examples/python-workshop/build_kit.py"
CHANGES = ADDITIONS | {
    RECIPE,
    "pyproject.toml", "scripts/deploy/deploy.py", "src/autograde/instructor_web.py",
    "src/autograde/instructor_upload.py", "src/autograde/instructor_term_import.py",
    "src/autograde/instructor_term_import_browser.py", "src/autograde/python_term_import.py",
}
INPUTS = "e6a5db4fd0933c5add1915e4666e94cb6b979be57d867ff8785b324bbd53c673"
ARCHIVES = {
    "standard": "fa8caf461f6e9825f7f892be54f45ba8a20133f64879cc6477ffb9c2c612bc2b",
    "google": "5758131f49be93449d7b4d9e6a30be730931720ecca5a3df13503c45ba04625c",
}
GUIDE = """## 교수자 · ZIP 없이 Python 퀴즈 점수 실습 만들기

1. 대상 분반에서 **과제 관리 → 새 과제 등록**을 열고 **퀴즈 점수 분석 → 문제와 조건 선택**을 누릅니다.
2. 1~3문제를 선택한 뒤 기준 점수와 반영 개수를 정합니다. 문제마다 **문제와 예제 3개**에서 입력과 기대 출력을 확인합니다.
3. **과제 목록 확인**을 누릅니다. 각 문제는 100점입니다. 3개는 연습 가능한 공개 예제이고 2개는 비공개 테스트입니다.
   **조건 수정**을 선택하면 이전 검토를 취소하고 문제 구성을 바꿀 수 있습니다.
4. 일정과 분반을 확인한 뒤 **비공개 초안 만들기**를 누릅니다. 이때는 학생에게 공개되지 않습니다.
5. 각 초안을 열어 내용, 일정과 채점 기준을 확인합니다. 정답 100점, 예시 오답 60점을 검증하고 학생 미리보기를 확인한 뒤 공개하세요.
   동일한 문제를 오프라인 수업 묶음으로 등록했다면 기존 초안을 이용합니다.

운영자용 설치본에는 정답과 비공개 테스트가 들어 있습니다. 서버 폴더와 설치본을 학생에게 제공하지 마세요.
오프라인에서 미리 자료를 만든 경우에만 아래 ZIP 경로를 이용합니다.

"""


def read_verified(server: Path, edition: str):
    return previous._read_edition(server, edition, ARCHIVES)


def _smoke(recipe, kit, archive, wheels):
    with recipe.installed_site(kit, archive, wheels) as (site, env):
        script = ("import sys; sys.path.insert(0, sys.argv[1])\n" + kit.deploy.SCORE_CATALOG_CHECK
                  + "\nfrom hashlib import sha256\n"
                    "assert sha256(archive).hexdigest() == 'da9eae00e3848ac32766549f33124277dc299f841d5b18ac5c714badc006352a'\n"
                    "assert len(read_archive(python_score_catalog.catalog('streak-70'))) == 1\n")
        subprocess.run([sys.executable, "-ISB", "-c", script, str(site)], cwd=site.parent,
                       env=env, check=True, timeout=60)


def _assemble(root, stage, lab, wheels, issued):
    if previous._patch(root, issued) != PARENT:
        raise ValueError("이전 평가판의 기준 소스를 확인하세요.")
    data, _, _ = previous.read_verified(issued, "standard")
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as archive:
        name = "Autograde-Institution-Python/source/.autograde-source-manifest.json"
        prior = json.load(archive.extractfile(name))
    baseline = {key: value for key, value in prior.items() if not key.startswith("release/")}
    changes = previous._sources(sorted(CHANGES))
    commit = previous._commit(root, changes, VERSION, PARENT, INPUTS)
    # Import only after the pinned patch so the installer performs the new wheel checks.
    sys.path.insert(0, str(root / "scripts"))
    import build_bicycle_institution as recipe

    kit = recipe.builder()
    snapshot = kit.snapshot(root, True)
    files, revision, dirty = snapshot
    modified = {name for name in files if files[name] != baseline.get(name)}
    if (dirty or revision != commit or set(files) != baseline.keys() | ADDITIONS or modified != CHANGES - {RECIPE}
            or kit.deploy.SCORE_CATALOG_ASSETS != ADDITIONS):
        raise ValueError("검토한 파일 범위 또는 이전 판과의 차이가 달라졌습니다.")
    kit.deploy.check_score_catalog_source(root, files)
    previous._package(recipe, kit, snapshot, stage, lab, wheels, VERSION, PARENT,
                      GUIDE + previous.GUIDE, read_verified, extra_smoke=_smoke)


def build(vault, lab, wheelhouse, issued, output):
    previous._build(vault, lab, wheelhouse, output, "build_score_catalog_institution", issued)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    for name in ("vault", "lab", "wheelhouse", "issued", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    build(args.vault, args.lab, args.wheelhouse, args.issued, args.output)
