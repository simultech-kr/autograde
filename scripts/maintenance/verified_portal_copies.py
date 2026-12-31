"""Retire only recorded intermediate ZIPs from completed local faculty packaging trials."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.maintenance import verified_builds as vb
from scripts.qa_files import _read

# Reviewed, immutable delivery manifest, retained member, and the ONLY staging
# folders eligible for that one filename. Never derive this mapping by scanning.
SETS = {
    "Autograde-Python-Classroom-R10.49.17": (
        "f605f28e267cd94a874359b34d2399b7f36ec06d9c45da43aa76de04c249a620",
        "operations/Autograde-Python-Institution-R10.49.17.zip", ("roll17/release",)),
    "Autograde-Python-R10.49.10": (
        "5f01479c92907e70cb7c2ac3074a11d45e48baba3d8c470c4771ead1f5737125",
        "operations/Autograde-Python-Institution-R10.49.10.zip", ("ready-lesson", "ready-lesson/inputs")),
    "Autograde-Python-R10.49.11": (
        "a0e398ca79718ecc0f5cb8cfa8f26dcc1c7e3f712e842135e585355b926b553d",
        "operations/Autograde-Python-Institution-R10.49.11.zip", ("outage/delivery",)),
    "Autograde-Python-R10.49.19": (
        "0277ffb630cd65e4ffbd53938a85db591de6b48b410cd37325571b49a92b1ecc",
        "operations/Autograde-Python-Setup-R10.49.19.zip", ("roll19/setup",)),
    "Autograde-Python-R10.49.9": (
        "25ca52cd82f188c1e735a8a3e576c9452d44f6d3ac831c0378744fdfad4827a5",
        "operations/Autograde-Python-Institution-R10.49.9.zip", ("term-field-check", "term-field-check/recheck")),
    "python-classroom-mac-1049-2": (
        "94eb7baa3fa976e778d13e6f6f249e36bf3bd051d5feeff3d8c202ed77f5cb68",
        "Autograde-Python-Classroom-Setup-10.49.2-arm64.zip", ("live492.MYHpvP",)),
    "python-professor-delivery": (
        "62b88149c8942e523e756d230f246a6044432d41de002d578cdc5c3cb84d3bd2",
        "mac/Autograde-Python-Setup-10.49.0-arm64.zip", ("package.NQ3HNT/mac",)),
}
# A later feedback trial borrowed the .19 archives. Require its own final,
# successful classroom records as well as the original delivery manifest.
FEEDBACK_PACKAGE = "Autograde-Python-R10.49.19"
FEEDBACK_RECEIPTS = {
    "standard": "0b80ee20f71ed1f6c83fa82ae2984ef74ecdb27120e868864eab239f98686a29",
    "google": "4e908e6d8bbd0c6bbfb0d951efccf1986f6769258201a6dae03a0f163f6a2324",
}
SIZE_LIMIT = 2 << 30


def check_file(path, cutoff, pin):
    before = vb.regular(path, SIZE_LIMIT, cutoff)
    with path.open("rb") as stream:
        vb.require(vb.stamp(os.fstat(stream.fileno())) == before and file_digest(stream, "sha256").hexdigest() == pin
                   and vb.stamp(os.fstat(stream.fileno())) == before, "내용 또는 파일 변경")
    return before


def delivery(root, package, pin, member, cutoff):
    """Verify every listed member and require successful classroom evidence, not just matching ZIPs."""
    directory = root.parent / "output" / package
    vb.folder(root.parent, directory)
    sums = directory / "SHA256SUMS"
    files = {sums: check_file(sums, cutoff, pin)}
    raw = _read(sums, 128 << 10)
    vb.require(sha256(raw).hexdigest() == pin, "전달본 변경")
    expected = None
    passed = 0
    for line in raw.decode().splitlines():
        digest, name = line.split("  ", 1)
        file = directory / name
        vb.require(name == Path(name).as_posix() and not Path(name).is_absolute()
                   and ".." not in Path(name).parts and file not in files, "전달본 경로 오류")
        vb.folder(directory, file.parent)
        files[file] = check_file(file, cutoff, digest)
        if name == member:
            expected = digest
        if file.name == "classroom-20.json" or name in ("checks/google.json", "checks/standard.json"):
            proof = json.loads(_read(file, 1 << 20))
            vb.require(isinstance(proof, dict) and proof.get("passed") is True and proof.get("synthetic") is True
                       and proof.get("production_approved") is False, "시험 통과 확인 필요")
            passed += 1
    vb.require(expected and passed, "시험 기록 또는 보관 ZIP 누락")
    return expected, files


def guard(root, target):
    base = root / "build/python-professor-check"
    vb.require(target.is_relative_to(base) and target.suffix == ".zip", "작업 사본 경로 확인 필요")
    vb.folder(root, target.parent)
    for folder in target.parents:
        if folder == root:
            break
        vb.require(not folder.stat().st_mode & 0o022 and not any(os.path.lexists(folder / name) for name in
                   (".keep", ".building", "SHA256SUMS", ".git")), "보존 표시 또는 경로 확인 필요")
    rel = str(target.relative_to(root))
    git = ["git", "-C", str(root)]
    ignored = subprocess.run([*git, "check-ignore", "-q", "--", rel], capture_output=True, timeout=10)
    tracked = subprocess.run([*git, "ls-files", "-z", "--", rel], capture_output=True, timeout=10)
    vb.require(ignored.returncode == tracked.returncode == 0 and not tracked.stdout, "Git 보호 경로")
    vb.require(stat.S_IMODE(target.lstat().st_mode) == 0o600, "개인 작업 파일 권한 확인 필요")
    vb.check_metadata(target)
    vb.idle(target)


def retire(root, target, cutoff, package, pin, member, apply, *, feedback=None):
    guard(root, target)
    expected, originals = delivery(root, package, pin, member, cutoff)
    if feedback is not None:
        case = root / "build/python-professor-check/save23"
        proof = case / f"feedback-{feedback}-patch24.json"
        vb.require(target == case / "deps" / feedback / "macos-arm64.zip" and package == FEEDBACK_PACKAGE
                   and member == f"operations/offline/{feedback}/macos-arm64.zip", "시험 경로 불일치")
        originals[proof] = check_file(proof, cutoff, FEEDBACK_RECEIPTS[feedback])
        result = json.loads(_read(proof, 8192))
        vb.require(isinstance(result, dict) and result.get("edition") == feedback
                   and result.get("passed") is True and result.get("synthetic") is True
                   and result.get("production_approved") is False, "최근 수업 시험 확인 필요")
    copy = check_file(target, cutoff, expected)
    vb.require(copy[:2] not in (info[:2] for info in originals.values()), "보관 파일과 물리적으로 동일")
    fd = os.open(target.parent, vb.DIRECTORY)
    try:
        guard(root, target)
        vb.require(all(vb.regular(p, SIZE_LIMIT, cutoff) == state for p, state in originals.items())
                   and os.path.samestat(os.fstat(fd), target.parent.lstat())
                   and vb.stamp(os.stat(target.name, dir_fd=fd, follow_symlinks=False)) == copy, "재검사 중 변경")
        if apply:
            os.unlink(target.name, dir_fd=fd)
        return dict(status="removed" if apply else "eligible", bytes=copy[3], sha256=expected,
                    delivery=package + "/" + member, files_verified=len(originals) - 1 - int(feedback is not None))
    finally:
        os.close(fd)


def sweep(root, apply=False):
    vb.require(root.is_absolute() and root.resolve(strict=True) == root, "실제 저장소 경로 필요")
    cutoff = time.time() - vb.AGE
    results = []
    jobs = [(package, pin, member, folder, None) for package, (pin, member, folders) in SETS.items()
            for folder in folders]
    if FEEDBACK_PACKAGE in SETS:
        for edition in FEEDBACK_RECEIPTS:
            jobs.append((FEEDBACK_PACKAGE, SETS[FEEDBACK_PACKAGE][0], f"operations/offline/{edition}/macos-arm64.zip",
                         f"save23/deps/{edition}", edition))
    for package, pin, member, folder, feedback in jobs:
        copy = root / "build/python-professor-check" / folder / Path(member).name
        if not os.path.lexists(copy):
            continue
        try:
            entry = retire(root, copy, cutoff, package, pin, member, apply, feedback=feedback)
        except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
            entry = dict(status="retained", reason=str(exc) if type(exc) is ValueError else type(exc).__name__)
        results.append(dict(copy=str(copy.relative_to(root)), **entry))
    return results


if __name__ == "__main__":
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--apply", action="store_true", help="대조를 통과한 임시 ZIP만 정리합니다.")
    args = parser.parse_args()
    if sys.platform != "darwin" or os.getuid() == 0:
        parser.error("Mac 일반 계정으로 실행하세요.")
    print(json.dumps(sweep(vb.ROOT, args.apply), ensure_ascii=False, indent=2))
