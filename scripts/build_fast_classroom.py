"""Build the R10.49.46 classroom grader with the verified R10.49.45 institution sources."""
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

if __package__:
    from . import build_quiz_recovery_institution as previous
else:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import build_quiz_recovery_institution as previous

VERSION = "R10.49.46"
PARENT = "cd25886a797fdfb0bb8a0019889625da7a85e494"
CHANGES = frozenset({"src/autograde/fixed_stdio_grader.py", "src/autograde/platform_grader.py"})
INPUTS = "3fed4bb2c89bca0919fff3a6d7628ce936c7fde7d99ac7065155d4647bf07ecb"
ARCHIVES = {
    "standard": "144e2ea474e84ffda1256ae7652991591dd329b8072eedd73e6b93edabe52c8d",
    "google": "6dc69908824823e3bc726ac787421fcb7d09b6b26b14d11e2b876f48a8d3d4ff",
}
SOURCE = "Autograde-Institution-Python/source/"
GUIDE = """## 채점 작업자 설정 확인

실제 수업 전에 Ubuntu 시험 환경에서 같은 과제를 작업자 4개와 8개로 각각 시험하세요.
접수 완료와 점수 공개를 구분합니다. 점수를 기다리는 학생에게는 채점 상태 확인을 안내하세요.
기관의 실제 네트워크와 학생 PC에서 결과를 확인하기 전에는 응답 시간을 보장할 수 없습니다.

"""
legacy = previous.legacy


def read_verified(server: Path, edition: str):
    return legacy._read_edition(server, edition, ARCHIVES)


def _restore(root, issued):
    # Rebuild the parent's isolated history from issued bytes. The working tree
    # never supplies the .45 files, including its README and privacy fixes.
    manifests = []
    for edition in ("standard", "google"):
        raw, lab, _ = previous.read_verified(issued, edition)
        if sha256(lab).hexdigest() != previous.LAB:
            raise ValueError("기존 수업 자료와 다른 ZIP입니다.")
        with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
            manifest = json.load(archive.extractfile(SOURCE + ".autograde-source-manifest.json"))
            manifests.append({key: value for key, value in manifest.items() if not key.startswith("release/")})
            if edition == "standard":
                restored = {key: archive.extractfile(SOURCE + key).read() for key in sorted(previous.CHANGES)}
    if len(manifests[0]) != 425 or manifests[0] != manifests[1]:
        raise ValueError("기준 서버 두 판의 설치 소스가 다릅니다.")
    commit = legacy._commit(root, restored, previous.VERSION, previous.PARENT, previous.INPUTS)
    if commit != PARENT:
        raise ValueError("기준 평가판의 복원 이력을 확인하세요.")
    return manifests[0], lab


def _patch(root):
    changes = legacy._sources(sorted(CHANGES))
    hashes = {key: sha256(blob).hexdigest() for key, blob in changes.items()}
    if sha256(json.dumps(hashes, sort_keys=True).encode()).hexdigest() != INPUTS:
        raise ValueError("검토한 채점기와 소스가 다릅니다.")
    return legacy._commit(root, changes, VERSION, PARENT, INPUTS)


def _assemble(root, stage, wheels, issued):
    files, contents = _restore(root, issued)
    lab = stage.parent / "Autograde-Python-Lab.zip"
    lab.write_bytes(contents)
    sys.path.insert(0, str(root / "scripts"))
    import build_bicycle_institution as recipe

    kit = recipe.builder()
    if kit.ROOT != root or kit.snapshot(root, True) != (files, PARENT, False):
        raise ValueError("복원한 저장소와 발행한 R10.49.45의 입력이 다릅니다.")
    commit = _patch(root)
    snapshot = kit.snapshot(root, True)
    patched, revision, dirty = snapshot
    if (dirty or revision != commit or patched.keys() != files.keys()
            or {name for name in patched if patched[name] != files[name]} != CHANGES):
        raise ValueError("검토한 채점기 외에 다른 소스가 변경되었습니다.")
    legacy._package(recipe, kit, snapshot, stage, lab, wheels, VERSION, PARENT,
                    GUIDE + previous.GUIDE + previous.previous.GUIDE + legacy.GUIDE,
                    read_verified, extra_smoke=previous._smoke)


def build(vault: Path, issued: Path, wheelhouse: Path, output: Path):
    if sys.version_info[:2] != (3, 12) or not __debug__:
        raise ValueError("Python 3.12에서 최적화 옵션 없이 실행하세요.")
    output = legacy.history._new(previous.absolute(output))
    vault, issued, wheelhouse = (legacy.history._physical(previous.absolute(path))
                                for path in (vault, issued, wheelhouse))
    with TemporaryDirectory(dir=output.parent) as tmp:
        work = Path(tmp)
        root = previous._checkout(vault, work)
        stage = work / "candidate"
        stage.mkdir(mode=0o700)
        code = ("from pathlib import Path; import sys; sys.path.insert(0,sys.argv[1]);"
                "import build_fast_classroom as release;"
                "release._assemble(*map(Path,sys.argv[2:]))")
        subprocess.run([sys.executable, "-ISB", "-c", code, Path(__file__).resolve().parent,
                        root, stage, wheelhouse, issued], check=True, cwd=work,
                       env=previous.environment(work), timeout=600)
        previous.publish(stage, output)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("vault", "issued", "wheelhouse", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    build(args.vault, args.issued, args.wheelhouse, args.output)
