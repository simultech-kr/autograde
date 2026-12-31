"""Isolated worker for verified R10.49.44 vendor inputs, invoked only by verify.py."""
from __future__ import annotations

from contextlib import redirect_stdout
import json
import os
from pathlib import Path
import shutil
import sys
import zlib

BASE = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(BASE))

from scripts import python_source_4930 as tools, quiz_source_history as history
from scripts.python_source_4930 import require, sha, read

VERSION = "R10.49.44"
INSTITUTION = "Autograde-Python-Institution-" + VERSION
FACULTY = "Autograde-Python-Faculty-" + VERSION + ".html"
SETUP = "Autograde-Python-Setup-" + VERSION + ".zip"
LAB = "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"
WHEEL = "3a99465d35dcb72d228528b0b6223db02ae661141714799b1a4f8b851b3dc1ec"


def build_server(repo, work, destination, wheels):
    # The compiler, package rules, workbook generator and examples must come
    # from the authenticated Git checkout. Only the outer recipe lives here.
    from scripts import build_score_catalog_institution as release
    sys.path.insert(0, str(repo / "scripts"))
    import build_bicycle_institution as recipe

    kit = recipe.builder()
    require(kit.ROOT == repo and release.VERSION == VERSION, "빌드 도구의 출처를 확인하세요.")
    original = kit.snapshot(repo, True)
    files, commit, dirty = original
    require(not dirty and commit == history.COMMITS[VERSION] and len(files) == 425,
            "제작용 저장소의 버전 또는 파일 구성이 다릅니다.")
    kit.deploy.check_score_catalog_source(repo, files)
    setup = repo / ".cache/python-institution-build"
    setup.mkdir(parents=True)
    shutil.copyfile(BASE / tools.SETUP, setup / tools.SETUP)
    lab = work / "lab/Autograde-Python-Lab.zip"
    tools.execute([sys.executable, "-ISB", "examples/python-workshop/browser/build_lab.py",
                   "--cache", BASE / "runtime", "--out", lab.parent, "--zip"],
                  repo, os.environ, "브라우저 실습 제작")
    require(sha(read(lab, 8 << 20)) == LAB, "브라우저 실습 ZIP이 다릅니다.")
    dest = destination / INSTITUTION
    dest.mkdir()
    release.previous._package(
        recipe, kit, original, dest, lab, wheels, VERSION, release.PARENT,
        release.GUIDE + release.previous.GUIDE, release.read_verified,
        extra_smoke=release._smoke if wheels else None, reproduce_only=wheels is None)
    # Recheck both the provenance and every file from inside the generated archives.
    from scripts import python_source_4944 as paired
    source = paired.load_engine()
    restored, _ = source.reviewed_sources(dest / "server", source.RELEASES[44])
    require({key: sha(data) for key, data in restored.items()} == files, "두 판의 소스가 Git 입력과 다릅니다.")
    receipt = json.loads(read(dest / "CHECK.json", 8192))
    for info in receipt["editions"].values():
        require(info["source_commit"] == commit and info["modified"] is False and info["wheel_sha256"] == WHEEL
                and info["trial"] is True and info["production_approved"] is False, "설치본 검증 기록이 다릅니다.")
    return restored, dict(archives=release.ARCHIVES, installed_offline=bool(wheels), lab_sha256=LAB,
                          wheel_sha256=WHEEL, source_files=len(restored), modified=False)


def build_presentation(work, destination):
    for name, flags in (
        ("pack_quiz_classroom.py", ["--server", destination / INSTITUTION, "--output", destination / SETUP]),
        ("build_quiz_faculty.py", [destination / FACULTY]),
    ):
        tools.execute([sys.executable, "-ISB", BASE / "scripts" / name, *flags], work, os.environ,
                      "교수자 안내와 신규 설치 자료 제작")


def run(work: Path, action: str, revision: str, wheels, npm):
    index = json.loads(read(BASE / "CONTENTS.json", 32 << 10))
    bundle_hash = index["files"]["source.bundle"]
    repo = work / "repository"
    commit = history.checkout(BASE / "source.bundle", bundle_hash, repo, revision)
    paths = history._git(repo, "ls-files", "-z").decode("utf-8").split("\0")[:-1]
    tree = {path: sha(read(repo / path, 16 << 20)) for path in paths}
    record = dict(version=revision, commit=commit, tree=history.TREES[revision], files=len(tree),
                  tree_sha256=sha(tools.encoded(tree)))
    require(record == index["versions"][revision], "복원한 Git 파일이 기준 목록과 다릅니다.")
    result = dict(ok=True, action=action, trial=True, production_approved=False, repository=record,
                  versions=history.COMMITS, bundle_sha256=bundle_hash, python=sys.version.split()[0],
                  zlib=zlib.ZLIB_RUNTIME_VERSION)
    if action == "rebuild":
        require(revision == VERSION, "설치 자료는 R10.49.44만 재현합니다.")
        destination = work / "delivery"
        destination.mkdir()
        restored, result["server"] = build_server(repo, work, destination, wheels)
        build_presentation(work, destination)
        if npm:
            result["web"] = tools.rebuild_web(restored, work, npm, dict(os.environ))
            require(result["web"]["app_paths"] == 9, "웹 경로 수가 다릅니다.")
        require(not history._git(repo, "status", "--porcelain"), "빌드 중 Git 입력이 바뀌었습니다.")
    return result


if __name__ == "__main__":
    try:
        work, action, version, wheelhouse, npm_cache = sys.argv[1:]
        with redirect_stdout(sys.stderr):
            report = run(Path(work), action, version, Path(wheelhouse) if wheelhouse else None,
                         Path(npm_cache) if npm_cache else None)
        print(json.dumps(report, sort_keys=True))
    except tools.Stop as exc:
        print(json.dumps({"ok": False, "message": str(exc)}))
