"""Build the R10.49.45 new-install evaluation from the verified .44 private vault.

Use the issued .44 pair for the lab and an independent input comparison. Only
four pinned recovery and erasure modules come from the working tree. No live data is used.
"""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

if __package__:
    from . import build_score_catalog_institution as previous, quiz_source_history as history
    from .verify_quiz_vendor import absolute, environment, publish
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_score_catalog_institution as previous
    import quiz_source_history as history
    from verify_quiz_vendor import absolute, environment, publish

VERSION = "R10.49.45"
PARENT = "75481c712df20cd7190760e8632219058eab9404"
PREFIX = "Autograde-Python-Vendor-Source-R10.49.44/"
VAULT = "0d44288ad27f0aee9e9857c286754192c8b99b8dee122c7cd2a70d9592596316"
BUNDLE = "6d8e68b56bc1086fd339d8d32b6363f23624b1ca349980911ca0b0772c67fa62"
LAB = "cd187fe73106f7a2394ea654b22851ce850e1146372c7cf59715aca4f73470b6"
CHANGES = frozenset({
    "src/autograde/backup_integrity.py", "src/autograde/restore_students.py",
    "src/autograde/course_privacy_archive.py", "src/autograde/course_privacy_files.py",
})
INPUTS = "2dd3cd95a97882659ef025d35dd06a1af48b74d1da9cea301701019aef079470"
ARCHIVES = {
    "standard": "3a64475ca3c05cd4691d3e3de18148876fb291dd645451418ef089ca07aa38b5",
    "google": "eea637540b3958464d54f6b6af6bfa761c3d3fd8f689c7b36901ca442b44ea8a",
}
GUIDE = """## 운영자 · 수업을 복원하기 전에

1. 현재 수업의 웹 서버와 채점 작업자를 중지합니다. 마지막 저장·공개·제출·채점 이후의
   백업과 별도로 기록한 SHA-256, 현재 수업 데이터의 일관된 보존 사본을 준비합니다.
   이 평가판은 신규 설치용입니다. 기존 설치 폴더나 운영 자료에 덮어쓰지 마세요.
2. 복원 연습과 실제 복원에서 보존 사본을 비교 대상으로 지정합니다.
   현재 수업 데이터와 대조할 때(`compare_data_root`) 교수자 과제 이력에는 비공개 초안도 포함됩니다.
   백업 시점과 사본의 과제 이력이 다르면 복원을 중지하고 마지막 변경 이후의 백업을 확인하세요.
3. 백업 파일의 지문만 확인하거나 수업 파기 기록만 사용한 경우에는 보존 사본과의 대조가
   이루어지지 않습니다. 비교 대상이 없는 상태를 최신 과제 이력 확인으로 간주하지 마세요.
   복원 후 학생은 새로 로그인하고 IDE에서 과제를 열려면 수령 코드를 다시 발급받습니다.

"""

legacy = previous.previous


GUARD_CHECK = """
from contextlib import closing
from pathlib import Path
import sqlite3
import sys
site = Path(sys.argv[1])
sys.path.insert(0, str(site))
from autograde import backup_integrity, course_privacy_archive, course_privacy_files, restore_students
from autograde.assignment_admin import initialize_assignment_admin
from autograde.platform_state import PlatformStateStore
from autograde.rubric_store import RubricStore
from autograde.settings import AppPaths
for module in (backup_integrity, course_privacy_archive, course_privacy_files, restore_students):
    assert Path(module.__file__).resolve().is_relative_to(site)
state = PlatformStateStore(site.parent / "restore-smoke.sqlite3")
initialize_assignment_admin(state)
with closing(sqlite3.connect(state.database)) as live, closing(sqlite3.connect(":memory:")) as saved:
    live.row_factory = saved.row_factory = sqlite3.Row
    live.backup(saved)
    restore_students.check_students(saved, live)
    live.execute("INSERT INTO instructor_assignment_drafts "
                 "(draft_id,course_key,revision,document_json,created_at,updated_at) "
                 "VALUES ('draft_check','py101',1,'{}','2026-01-01','2026-01-01')")
    for older, newer in ((saved, live), (live, saved)):
        try:
            restore_students.check_students(older, newer)
        except backup_integrity.SnapshotCheckError as error:
            assert error.code == "assignment_history_mismatch"
        else:
            raise AssertionError("Installed backup checker would drop or resurrect an instructor draft")
# A disposable fixture intentionally leaves an unreferenced marker in a live
# SQLite page. Verify that the installed cleanup removes it, preserving live rows.
marker = b"synthetic-closed-class-submission-8022"
with state._connection() as db:
    db.execute("PRAGMA secure_delete=OFF")
    db.execute("CREATE TABLE smoke_marker (id INTEGER PRIMARY KEY, code BLOB NOT NULL)")
    db.executemany("INSERT INTO smoke_marker(code) VALUES (?)", [(b"first",), (marker,), (b"last",)])
    db.execute("DELETE FROM smoke_marker WHERE id=2")
    assert db.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()[0] == 0
assert marker in state.database.read_bytes()
course_privacy_archive.checkpoint_erasure(state)
assert marker not in state.database.read_bytes()
with state._connection() as db:
    assert [row[0] for row in db.execute("SELECT code FROM smoke_marker ORDER BY id")] == [b"first", b"last"]
# The rubric ledger is a separate SQLite file. Test it independently, with
# one previous deletion and one record still visible until closure.
paths = AppPaths(site.parent / "rubric").ensure()
store = RubricStore(paths.root / "rubric-catalog.sqlite3")
store.initialize()
with store._connect() as db:
    db.execute("PRAGMA secure_delete=OFF")
    for key, value in (("active", "first"), ("closed", "stale-marker-synthetic"),
                       ("active", "last"), ("closed", "current-marker-synthetic")):
        store._audit(db, "sample", key, "synthetic", value)
    db.execute("DELETE FROM rubric_audit WHERE object_ref='stale-marker-synthetic'")
markers = (b"stale-marker-synthetic", b"current-marker-synthetic")
assert all(marker in store.path.read_bytes() for marker in markers)
course_privacy_files._cleanup_rubric(paths, "closed")
assert not any(marker in store.path.read_bytes() for marker in markers)
with store._connect() as db:
    assert sorted(row[0] for row in db.execute("SELECT object_ref FROM rubric_audit")) == ["first", "last"]
    assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    try:
        store._audit(db, "sample", "closed", "synthetic", "reintroduced")
    except sqlite3.IntegrityError as error:
        assert "course_privacy_closed" in str(error)
    else:
        raise AssertionError("Archived class accepted new evidence")
"""


def _smoke(recipe, kit, archive, wheels):
    previous._smoke(recipe, kit, archive, wheels)
    with recipe.installed_site(kit, archive, wheels) as (site, env):
        subprocess.run([sys.executable, "-ISB", "-c", GUARD_CHECK, str(site)], check=True, timeout=60,
                       cwd=site.parent, env=env)


def read_verified(server: Path, edition: str):
    return legacy._read_edition(server, edition, ARCHIVES)


def _checkout(vault, work):
    raw = legacy._checked(vault, VAULT, 12 << 20)
    bundle = work / "source.bundle"
    root = work / "source"
    with ZipFile(BytesIO(raw)) as archive:
        bundle.write_bytes(archive.read(PREFIX + "source.bundle"))
        setup = archive.read(PREFIX + legacy.WHEEL)
    if history.checkout(bundle, BUNDLE, root, previous.VERSION) != PARENT:
        raise ValueError("복원한 R10.49.44 기준 버전이 다릅니다.")
    cache = root / ".cache/python-institution-build"
    cache.mkdir(parents=True)
    (cache / legacy.WHEEL).write_bytes(setup)
    return root


def _issued(server):
    """Verify both edition archives before any lab data reaches the builder."""
    manifests = []
    for edition in ("standard", "google"):
        raw, lab, _ = previous.read_verified(server, edition)
        if sha256(lab).hexdigest() != LAB:
            raise ValueError("기존 Python 실습 ZIP의 지문이 다릅니다.")
        with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as tar:
            manifest = json.load(tar.extractfile("Autograde-Institution-Python/source/.autograde-source-manifest.json"))
            manifests.append({key: pin for key, pin in manifest.items() if not key.startswith("release/")})
    if len(manifests[0]) != 425 or manifests[0] != manifests[1]:
        raise ValueError("두 판의 기존 소스 구성이 다릅니다.")
    return manifests[0], lab


def _patch(root):
    changes = legacy._sources(sorted(CHANGES))
    hashes = {name: sha256(data).hexdigest() for name, data in changes.items()}
    if sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() != INPUTS:
        raise ValueError("과제 이력 복원과 수업 보관 검사에 필요한 파일의 지문을 확인하세요.")
    return legacy._commit(root, changes, VERSION, PARENT, INPUTS)


def _assemble(root, stage, wheels, issued):
    files, contents = _issued(issued)
    lab = stage.parent / "Autograde-Python-Lab.zip"
    lab.write_bytes(contents)
    sys.path.insert(0, str(root / "scripts"))
    import build_bicycle_institution as recipe

    kit = recipe.builder()
    if kit.ROOT != root or kit.snapshot(root, True) != (files, PARENT, False):
        raise ValueError("복원한 저장소와 발행한 R10.49.44의 입력이 다릅니다.")
    commit = _patch(root)
    snapshot = kit.snapshot(root, True)
    patched, revision, dirty = snapshot
    if (dirty or revision != commit or patched.keys() != files.keys()
            or {name for name in patched if patched[name] != files[name]} != CHANGES):
        raise ValueError("복원과 수업 보관 검사 외에 다른 소스가 변경되었습니다.")
    legacy._package(recipe, kit, snapshot, stage, lab, wheels, VERSION, PARENT,
                    GUIDE + previous.GUIDE + legacy.GUIDE, read_verified, extra_smoke=_smoke)


def build(vault: Path, issued: Path, wheelhouse: Path, output: Path):
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise ValueError("Python 3.12에서 최적화 옵션 없이 실행하세요.")
    output = legacy.history._new(absolute(output))
    vault, issued, wheelhouse = (legacy.history._physical(absolute(path)) for path in (vault, issued, wheelhouse))
    with TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp)
        root = _checkout(vault, work)
        stage = work / "candidate"
        stage.mkdir(mode=0o700)
        code = ("from pathlib import Path; import sys; sys.path.insert(0,sys.argv[1]);"
                "import build_quiz_recovery_institution as release;"
                "release._assemble(*map(Path,sys.argv[2:]))")
        subprocess.run([sys.executable, "-ISB", "-c", code, Path(__file__).resolve().parent,
                        root, stage, wheelhouse, issued], check=True, cwd=work, env=environment(work), timeout=600)
        publish(stage, output)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    for arg in ("--vault", "--issued", "--wheelhouse", "--output"):
        parser.add_argument(arg, type=Path, required=True)
    args = parser.parse_args()
    build(args.vault, args.issued, args.wheelhouse, args.output)
