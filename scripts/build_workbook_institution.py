"""Offline, new-install evaluation of teacher workbook import (R10.49.43).

The archived Git checkout supplies the reviewed .42 build recipes and inputs.
Carry only the reviewed import changes forward. The developer working tree,
its Git history, generated lab files and faculty answers are never collected.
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

HERE = Path(__file__).resolve().parent
if __package__:
    from . import python_trial_history as history
else:
    sys.path.insert(0, str(HERE))
    import python_trial_history as history

VERSION = "R10.49.43"
VAULT = "cc6b6253d711985418e01ce4f91b5e4f7510efabb887bad0766ddaac3d81c89b"
PARENT = "762da9f8e4fc905f94c7d3b5e1f068d3fd496489"
PREFIX = "Autograde-Python-Vendor-Source-41-42/"
WHEEL = "setuptools-84.2.1-py3-none-any.whl"
CHANGES = (
    "instructor_import_browser.py", "instructor_term_import.py", "instructor_term_import_browser.py",
    "instructor_web.py", "python_term_archive.py", "python_term_import.py",
)
INPUTS = "4e4bbd5404425b3ede7a2b62f1806c1329f178fb1864dae433282fa9fa631839"
ARCHIVES = {
    "standard": "9974ee2fc3bd65bd54972d3a6e2d6b1fc75f90d974c2d085c2cc96018c3767b0",
    "google": "933ddca433d46e0d9e68a29c39dc9c2595f034c8e6c14ad772b0329249cc16b5",
}
GUIDE = """## 교수자 · 점수 실습 세 문제를 한 번에 등록하기

1. 교수자 시연 파일에서 **세 문제 묶기 → 교수자용 ZIP**을 받습니다. 정답이 있으므로 교수자만 보관하세요.
2. 대상 분반에서 **과제 관리 → Python 학기 ZIP 가져오기**를 엽니다.
   다운로드한 ZIP을 풀지 않고 선택한 뒤 **과제 목록 확인**을 누릅니다.
3. 문제 제목과 배점을 확인하고 필요한 문제를 고릅니다. 예제 세 문제의 합계는 300점입니다.
   과제마다 공개 3개와 비공개 2개를 채점합니다. 공개 3개는 제출 전 연습에도 사용합니다.
4. 필요하면 주간 일정을 정하고 분반을 다시 확인한 뒤 **선택한 과제 가져오기**를 누릅니다.
   저장 결과에서 **초안 열기**를 선택하세요. 아직 학생에게 보이지 않습니다.
5. 각 초안을 검증해 정답 100점과 예시 오답 60점을 확인하고 학생 미리보기를 연 뒤 공개하세요.
   이미 같은 분반의 다른 묶음에서 가져온 문제는 선택할 수 없습니다. 과제 관리에서 기존 초안을 여세요.

아래 자전거 대여료 문제는 별도 시연입니다. 세 문제만 진행할 때는 만들지 않아도 됩니다.

"""


def _checked(path, expected, limit):
    data, _ = history._read(history._physical(path), limit)
    if sha256(data).hexdigest() != expected:
        raise ValueError("검토한 원본과 다른 파일입니다. " + path.name)
    return data


def _read_edition(server: Path, edition: str, archives: dict) -> tuple[bytes, bytes, str]:
    """Authenticate the entire tarball before reading the bundled lab or installing the wheel."""
    if edition not in archives:
        raise ValueError("표준판 또는 Google 연동판을 선택하세요.")
    pin = archives[edition]
    data = _checked(server / (edition + ".tar.gz"), pin, 12 << 20)
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as tar:
        lab = tar.extractfile("Autograde-Institution-Python/source/release/Autograde-Python-Lab.zip").read()
    return data, lab, pin


def read_verified(server: Path, edition: str) -> tuple[bytes, bytes, str]:
    return _read_edition(server, edition, ARCHIVES)


def _checkout(vault, temp):
    raw = _checked(vault, VAULT, 12 << 20)
    bundle, root = temp / "source.bundle", temp / "source"
    with ZipFile(BytesIO(raw)) as z:
        payload, tools = z.read(PREFIX + "source.bundle"), z.read(PREFIX + WHEEL)
    bundle.write_bytes(payload)
    if history.checkout(bundle, sha256(payload).hexdigest(), root) != PARENT:
        raise ValueError("복원한 기준 버전이 다릅니다.")
    dest = root / ".cache/python-institution-build"
    dest.mkdir(parents=True)
    (dest / WHEEL).write_bytes(tools)
    return root


def _sources(paths):
    changes = {}
    for name in paths:
        data, _ = history._read(history._physical(HERE.parent / name), 2 << 20)
        changes[name] = data
    return changes


def _patch(root, issued=None):
    names = ["src/autograde/" + filename for filename in CHANGES]
    if issued is None:
        changes = _sources(names)
    else:
        # Use the original, verified payload to replay .43 after the checkout moves on.
        raw, _, _ = read_verified(issued, "standard")
        with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
            changes = {key: archive.extractfile("Autograde-Institution-Python/source/" + key).read()
                       for key in names}
    return _commit(root, changes, VERSION, PARENT, INPUTS)


def _commit(root, changes, version, parent, expected):
    """An isolated archive snapshot, with no personal identity or time from this machine."""
    hashes = {name: sha256(data).hexdigest() for name, data in changes.items()}
    if sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() != expected:
        raise ValueError("가져오기 기능과 화면의 검토된 파일이 필요합니다.")
    git = history._git
    if git(root, "rev-parse", "HEAD").decode().strip() != parent or git(root, "status", "--porcelain"):
        raise ValueError("평가판 기준 소스가 다릅니다.")
    for name, data in changes.items():
        (root / name).write_bytes(data)
    git(root, "add", "--", *changes)
    tree = git(root, "write-tree").decode().strip()
    identity = history._identity(version)
    obj = (f"tree {tree}\nparent {parent}\nauthor {identity}\ncommitter {identity}\n\n".encode()
           + history._message(version))
    commit = git(root, "hash-object", "-t", "commit", "-w", "--stdin", data=obj).decode().strip()
    git(root, "update-ref", "HEAD", commit, parent)
    modified = git(root, "diff", "--name-only", parent, commit).decode().splitlines()
    if set(modified) != set(changes) or git(root, "status", "--porcelain"):
        raise ValueError("평가판의 파일 범위가 달라졌습니다.")
    return commit


def _assemble(root, stage, lab, wheels, issued=None):
    # Called only inside the clean interpreter below. All build code comes
    # from the hash-checked vendor checkout. No release factory is monkeypatched.
    sys.path.insert(0, str(root / "scripts"))
    import build_bicycle_institution as recipe

    kit = recipe.builder()
    baseline, parent, dirty = kit.snapshot(root, True)
    recipe.check_inventory(baseline)
    if dirty or parent != PARENT:
        raise ValueError("평가판 기준 소스가 다릅니다.")
    commit = _patch(root, issued)
    snapshot = kit.snapshot(root, True)
    files, revision, dirty = snapshot
    if dirty or revision != commit or set(files) != set(baseline):
        raise ValueError("평가판 소스가 변경되었습니다.")
    _package(recipe, kit, snapshot, stage, lab, wheels, VERSION, PARENT, GUIDE, read_verified)


def _package(recipe, kit, snapshot, stage, lab, wheels, version, parent, intro, verify, *,
             extra_smoke=None, reproduce_only=False):
    # The private recovery command can reproduce the original bytes without
    # native wheels. The issuance path always requires both installation tests.
    if reproduce_only and (wheels is not None or extra_smoke is not None):
        raise ValueError("설치 검증을 요청한 경우 두 판을 모두 설치하세요.")
    files, commit, _ = snapshot
    editions = {}
    for edition in ARCHIVES:
        archive = stage / "server" / (edition + ".tar.gz")
        kit.build(archive, trial=True, python_lab=lab, with_google=edition == "google")
        receipt = recipe.verify_archive(kit, archive, edition, files)
        if receipt["modified"] or receipt["source_commit"] != commit:
            raise ValueError("평가판 이력 확인에 실패했습니다.")
        if not reproduce_only:
            recipe.smoke_install(kit, archive, edition, wheels)
            if extra_smoke:
                extra_smoke(recipe, kit, archive, wheels)
        editions[edition] = receipt
    if kit.snapshot(kit.ROOT, True) != snapshot or len({e["wheel_sha256"] for e in editions.values()}) != 1:
        raise ValueError("두 판의 서버 소스가 서로 다릅니다.")
    report = dict(candidate=version, parent_snapshot=parent, new_install_only=True, editions=editions)
    print(json.dumps(report, sort_keys=True), flush=True)
    for edition in editions:
        verify(stage / "server", edition)
    (stage / "CHECK.json").write_text(json.dumps(report, sort_keys=True, indent=2) + "\n", encoding="utf-8")
    anchor = "## 교수자 · 자전거 대여료 문제 만들기"
    if recipe.README.count(anchor) != 1:
        raise ValueError("설치 안내를 확인하세요.")
    guide = recipe.README.replace(recipe.VERSION, version).replace(anchor, intro + anchor)
    (stage / "README.md").write_text(guide, encoding="utf-8")
    sums = "".join(f"{kit.sha(p)}  {p.relative_to(stage).as_posix()}\n" for p in sorted(stage.rglob("*")) if p.is_file())
    (stage / "SHA256SUMS").write_text(sums, encoding="ascii")


def build(vault, lab, wheelhouse, output, *, issued=None):
    _build(vault, lab, wheelhouse, output, "build_workbook_institution", issued)


def _build(vault, lab, wheelhouse, output, module, issued):
    output = history._new(output)
    lab, wheelhouse = history._physical(lab), history._physical(wheelhouse)
    with TemporaryDirectory(dir=output.parent) as tmp:
        stage = Path(tmp) / "candidate"
        stage.mkdir(mode=0o700)
        root = _checkout(vault, Path(tmp))
        code = ("from pathlib import Path; import sys,importlib; sys.path.insert(0,sys.argv[1]);"
                "importlib.import_module(sys.argv[2])._assemble(*map(Path,sys.argv[3:]))")
        env = dict(PATH=os.environ["PATH"], HOME=tmp, GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull,
                   GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
        sources = [history._physical(issued)] if issued is not None else []
        subprocess.run([sys.executable, "-ISB", "-c", code, HERE, module, root, stage, lab, wheelhouse, *sources],
                       cwd=tmp, env=env, check=True, timeout=600)
        history._new(output)
        stage.rename(output)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__)
    for arg in ("--vault", "--lab", "--wheelhouse", "--output"):
        parser.add_argument(arg, type=Path, required=True)
    parser.add_argument("--issued", type=Path, help="이미 배포한 R10.49.43 server 폴더에서 검토한 변경 파일 복원")
    args = parser.parse_args()
    build(args.vault, args.lab, args.wheelhouse, args.output, issued=args.issued)
