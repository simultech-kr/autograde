"""Rebuild the issued classroom checker or a release-specific portal checker."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_python_acceptance as pack


RUNNER = "6e5bc6fee8c8f41ebf590828e793fdae34c8ca717fee31e9e749439fefa3331d"
LAB_RUNNER = "ecebe49f1e9f4b4d8d68f300c417e8ce44a585ea2bf5618c22533828197af89a"
UX_RUNNER = "72275b335982e7b69024a73acf911692341e541d80bb57248aafa5f843aecf5a"


def program():
    # .38 checks _EDITOR_PENDING in each student's downloaded HTML and
    # verifies orderly ASGI shutdown. The issued .31 checker predates both.
    files = {name: pack._source(pack.ROOT, name)
             for name in (*pack.QA_FILES, "tests/isolated/test_python_lesson_export.py")}
    files["__main__.py"] = pack._source(pack.ROOT, pack.LAUNCHER)
    files["qa-requirements.txt"] = pack._requirements(pack._source(pack.ROOT, "uv.lock"))
    data = pack._archive(files)
    if sha256(data).hexdigest() != RUNNER:
        raise ValueError("R10.49.38 모의 수업 점검기에 사용된 파일을 확인하세요.")
    return data


def lab_program():
    """Add the student timing fixture only to fresh .49 portal web rehearsals."""
    from scripts.portal_update.lab_release import ARCHIVES

    data = _portal_program(ARCHIVES)
    if sha256(data).hexdigest() != LAB_RUNNER:
        raise ValueError("R10.49.49 학생 채점 결과 조회 점검기 원본을 확인하세요.")
    return data


def ux_program():
    """Exercise the student timer and each teacher review path on .50."""
    from scripts.portal_update.ux_release import ARCHIVES

    data = _portal_program(ARCHIVES, review=True)
    if sha256(data).hexdigest() != UX_RUNNER:
        raise ValueError("R10.49.50 학생 결과와 제출 이력 점검기 원본을 확인하세요.")
    return data


def _portal_program(archives, *, review=False):
    with ZipFile(BytesIO(program())) as base:
        files = {name: base.read(name) for name in base.namelist()}
    adapter = "tests/isolated/portal_active_results.py"
    files[adapter] = pack._source(pack.ROOT, adapter)
    # Read the archive identity already verified by the launcher. The existing
    # capacity check remains the default for other kits and IDE scenarios.
    files["tests/isolated/conftest.py"] += f"""

def pytest_configure(config):
    if (config.getoption("--institution-web-class-size") is not None
            and config.getoption("--candidate-sha256") in {tuple(sorted(archives.values()))!r}
            and not config.getoption("--upgrade-from-archive")):
        config.pluginmanager.import_plugin("portal_active_results")
""".encode("ascii")
    if review:
        path = "tests/isolated/portal_review_returns.py"
        files[path] = pack._source(pack.ROOT, path)
        files["tests/isolated/conftest.py"] += b'        config.pluginmanager.import_plugin("portal_review_returns")\n'
    return pack._archive(files)


if __name__ == "__main__":
    import argparse
    import os

    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("output", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--portal49", action="store_true", help="Build the .49 portal web timing checker")
    mode.add_argument("--portal50", action="store_true", help="Build the .50 results and review checker")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        data = ux_program() if args.portal50 else lab_program() if args.portal49 else program()
        with args.output.open("xb") as target:
            target.write(data)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(sha256(data).hexdigest(), args.output.name)
