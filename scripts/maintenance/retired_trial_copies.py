"""Inspect, retire or restore only the pinned copies from synthetic Python class demos."""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import file_digest, sha256
import json
import os
from pathlib import Path
from secrets import token_hex
import stat
import subprocess
import sys
import time
from typing import NamedTuple

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.delivery_signature.verify import _unique
from scripts.maintenance import qa_run, verified_builds as vb
from scripts.qa_files import _read, _require


BASE = Path("build/python-class-demo")
CHANGED = "대조 중 파일 또는 원본이 변경됐습니다."
PROTECTED = "경로, 권한 또는 보존 표식을 확인하세요."


class Copy(NamedTuple):
    source: str
    target: str
    digest: str
    size: int
    mode: int
    source_mode: int
    manifest: str
    evidence: str = ""


# Each mapping is reviewed independently of both directory contents and local receipts.
# The 0.5.34 evaluation uses a renamed ZIP and private permissions.
COPIES = {
    "portal-1033": Copy(
        "python-class-r1033/Autograde-Portal-R10.33-macos-arm64.zip",
        "r1032-institution-checks/rebuilt/Autograde-Portal-R10.33-macos-arm64.zip",
        "cc15b314086370f34267ebfa50a853c2a4ef560660d411e4f518d6f3c67abb7c", 55476235, 0o600, 0o600,
        "fbaf77a6a777bc91f70e622f3f3b5b3223bfa5f2f904098d2919249572d8f666"),
    "portal-1035": Copy(
        "python-portal-faculty/Autograde-Portal-R10.35-macos-arm64.zip",
        "installation-r148/rebuild/Autograde-Portal-R10.35-macos-arm64.zip",
        "d5e3c6c3349a628a2d0da3c7b8c94bf3b9fdb946d3ed1fce5bcdf675bd5a2724", 55605006, 0o600, 0o600,
        "1c77d1ea177bfebbd9d8f3ebbb58843b4699ef7bc5c639ab6ef5b42f38b451d1"),
}


def _evaluation(version, mac, linux, receipt):
    for key, system, folder, item in (("mac", "macOS-arm64.zip", version, mac),
                                       ("linux", "linux-x64.tar.gz", "linux-" + version, linux)):
        name = f"Autograde-IDE-{version}-{system}"
        retained = folder + "/" + name
        if version == "0.5.34":
            retained = version + "/" + ("Autograde IDE.app.zip" if key == "mac" else retained)
        size, digest, manifest = item
        COPIES[f"{key}-{version}"] = Copy(
            retained, f"{version}/evaluation/{folder}/{name}", digest, size,
            0o600 if version == "0.5.34" else 0o644, 0o644, manifest, receipt)


_evaluation(
    "0.5.31",
    (682766407, "3155c43b03e8661d7cda88dfebc87a2712ed0f8584069ad42a65adfd7701b151",
     "8615b674ed442aa35c103443fad4ff81c67b689f4713f89f6b891885a89b0893"),
    (621525767, "bb97a058002a647765f59cf62417b46ff577e44f0ee747cdaa80eb806b761c84",
     "6812ad102c9f8f9d0fff8882df86a5955e7ce8f0212eabe4676a3083fe787493"),
    "1e3287acf73c30bdf345985dc60204c51be2159ff952965f7280590afdd9f1a0")
_evaluation(
    "0.5.32",
    (682768032, "3d9a94b37c6f0fffff2bfbf4acd5a0063071602c2751a8c52bff9e85e7797ebd",
     "f2b2c1277f2c648b22e1e28476c95cf6eb795b90d41e6018662c1d805e0d9fc0"),
    (621526103, "b161fcca960c5eb7bd971f7cc8df0c65780e63fd35e34b87afbdbf0d5f4b2111",
     "3b19d2a232e8b0e0444f175654739f5f43976013b3d9546ba845d40433355c51"),
    "1bb94cea9c0b5db09f117db1c13d2f629a337dd98b1becf6dcbe57ec6eb491e9")
_evaluation(
    "0.5.34",
    (623495277, "75ac3a6066080412336e065740c8f595bb271db1cd46d605ec457031f3350d43",
     "e46d82fb447e62f9c14126985791f425bc4cac0ea3b041d0b64ef6865e76b18d"),
    (550774978, "2925a9f34b694569d91d830ca6c6a6bb418f3c86aa375586ec93df586ad2258a",
     "c8ec57414108ebf5dffe8284eef7d92082ff8e2105ba7373c16376ce672364b0"),
    "07b27c15865c7e44c7c4360221fd188518e8edddc2a50f27bd7e85751c83b511")


# These self-contained rehearsal folders are copies, never distribution inputs.
# Each own manifest is independent of the retained ZIP's original SHA record.
# Leave the original eight Copy fields (and their v1 receipts) unchanged.
PRACTICE = {
    "rehearsal-r3": "d92ac4a69ce6e98365060703d26e84cab214adf1707e382c9d8d1bc7a0720649",
    "rehearsal-r4": "ec2ef15f52c6853910e8fa322622a2daf1978559a1029b265adfa2aa24193ad5",
    "rehearsal-r7": "6d7762d4544831d63fadf9b9338a3f3b36a5f104c782612f990a64c7bb4f91ad",
    "rehearsal-r8.6": "42aa8948ddb30b932a80a8fcfa2b55cc09b5b67e6efcbb20e17071fe58fd54e8",
    "teaching-r91": "3ecba6b517b0a977a6b2f5f5a5410791be252525d3ff93fae677e2e20c0882da",
    "teaching-r92": "838048e62423810bcb8987a15449b722fe9143446f429f40831dd2069d83c738",
    "teaching-r93": "49178bc22e71323699714e70aec086c8d45992ad96d91775ba217b85f5e1b668",
    "mac-proof-93": "401445cd177c7e167f2fd7c6752b4fbb9d2ebef93210a4b37a2d2a5776649c40",
}
REBUILT = {"teaching-r93", "mac-proof-93"}


def _practice():
    retained = COPIES["mac-0.5.34"]
    for key, sums in PRACTICE.items():
        target = key + "/0.5.34/Autograde IDE.app.zip"
        if key in REBUILT:
            COPIES[key] = Copy(
                "mac-proof-93/Autograde IDE.app.zip", target,
                "56ecd9c76a2c8d15bf1ba856c8bd41fb84a412e4fa35558c4739671c92341054",
                615936500, 0o644, 0o644,
                "2e67863c95501ab4319dd835c2215fe741d86902292bbdb90ee823ad58634762", sums)
        else:
            COPIES[key] = retained._replace(target=target, mode=0o644, evidence=sums)


_practice()


def _paths(root, paths):
    _require(not any(os.path.lexists(root / flag) for flag in (".keep", ".building")), PROTECTED)
    folders = {}
    for path in paths:
        _require(path.is_relative_to(root / BASE) and ".." not in path.parts, PROTECTED)
        vb.folder(root, path.parent)
        for folder in path.parents:
            if folder == root:
                break
            if folder not in folders:
                stamp = vb.stamp(folder.lstat())
                _require(not stamp[2] & 0o022 and stamp[2] & 0o700 == 0o700
                         and folder.name in os.listdir(folder.parent)
                         and not any(os.path.lexists(folder / f) for f in (".keep", ".building", ".git")), PROTECTED)
                folders[folder] = stamp[:3]
        _require(not os.path.lexists(path.with_name(path.name + ".keep")), PROTECTED)
        if os.path.lexists(path):
            _require(path.name in os.listdir(path.parent), PROTECTED)
    return folders


def _git(root, paths):
    git = ["git", "-C", str(root)]
    opts = dict(capture_output=True, timeout=15, env=dict(os.environ, GIT_OPTIONAL_LOCKS="0"))
    here = subprocess.run([*git, "rev-parse", "--show-toplevel"], **opts)
    _require(here.returncode == 0 and not here.stderr and here.stdout == os.fsencode(root) + b"\n", "Git 경로 확인 필요")
    relative = [str(p.relative_to(root)) for p in paths]
    tracked = subprocess.run([*git, "ls-files", "-z", "--", *relative], **opts)
    ignored = subprocess.run([*git, "check-ignore", "-z", "--stdin"],
                             input=b"".join(os.fsencode(p) + b"\0" for p in relative), **opts)
    _require(tracked.returncode == ignored.returncode == 0 and not tracked.stdout
             and not tracked.stderr and not ignored.stderr
             and ignored.stdout.split(b"\0") == [os.fsencode(p) for p in relative] + [b""], "Git 보호 경로")


def _guard(path, cutoff, mode=None):
    stamp = vb.regular(path, 2 << 30, cutoff)
    _require(stat.S_IMODE(stamp[2]) in ((mode,) if mode else (0o600, 0o644))
             and not getattr(path.lstat(), "st_flags", 0), PROTECTED)
    vb.check_metadata(path)
    return stamp


def _read_pin(path, pin):
    raw = _read(path, 128 << 10)
    _require(sha256(raw).hexdigest() == pin, "보관 중인 시험 증거가 다릅니다.")
    return raw


def _compare(source, original, item, target=None, copy=None, output=None):
    """A retained original must match the reviewed digest and every byte of the staged copy."""
    with ExitStack() as stack:
        def reader(path, expected):
            flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
            stream = stack.enter_context(os.fdopen(os.open(path, flags), "rb"))
            _require(vb.stamp(os.fstat(stream.fileno())) == expected and expected[3] == item.size, CHANGED)
            return stream

        retained = reader(source, original)
        candidate = reader(target, copy) if target is not None else None
        digest = sha256()
        while data := retained.read(1 << 20):
            digest.update(data)
            if candidate is not None:
                _require(candidate.read(len(data)) == data, "보관 원본과 작업 사본이 다릅니다.")
            if output is not None:
                _require(output.write(data) == len(data), CHANGED)
        _require(digest.hexdigest() == item.digest and vb.stamp(os.fstat(retained.fileno())) == original, CHANGED)
        if candidate is not None:
            _require(not candidate.read(1) and vb.stamp(os.fstat(candidate.fileno())) == copy, CHANGED)


def _restore(parent, name, source, original, item, mtime, recheck):
    # Publish a complete, verified file without replacing any destination, even on a race.
    temp = ".restore-" + token_hex(12)
    fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=parent)
    identity = os.fstat(fd)
    try:
        with os.fdopen(fd, "wb") as out:
            _compare(source, original, item, output=out)
            out.flush()
            os.fchmod(fd, item.mode)
            os.utime(fd, ns=(mtime, mtime))
            os.fsync(fd)
            ready = vb.stamp(os.fstat(fd))
        _require(ready[2:6] == (stat.S_IFREG | item.mode, item.size, 1, mtime), CHANGED)
        with os.fdopen(os.open(temp, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent), "rb") as staged:
            _require(vb.stamp(os.fstat(staged.fileno())) == ready
                     and file_digest(staged, "sha256").hexdigest() == item.digest, CHANGED)
        recheck()
        _require(vb.stamp(os.stat(temp, dir_fd=parent, follow_symlinks=False)) == ready, CHANGED)
        os.link(temp, name, src_dir_fd=parent, dst_dir_fd=parent, follow_symlinks=False)
        os.fsync(parent)
    finally:
        if os.path.samestat(identity, os.stat(temp, dir_fd=parent, follow_symlinks=False)):
            os.unlink(temp, dir_fd=parent)
            os.fsync(parent)


def _receipt(key, item, original, mtime, parent):
    data = dict(schema="synthetic-trial-copy-v1", key=key, original=list(original),
                parent=list(parent), mtime_ns=mtime, **item._asdict())
    data["fingerprint"] = sha256(json.dumps(data, sort_keys=True).encode()).hexdigest()
    return data


def process(root, key, cutoff, *, apply=False, restore=False):
    _require(not (apply and restore), "정리와 복원은 동시에 할 수 없습니다.")
    item = COPIES[key]
    base = root / BASE
    source, target = base / item.source, base / item.target
    receipt = base / f".retired-trial-{key}.json"
    sums = source.with_name(source.name + ".sha256") if key in REBUILT else source.parent / "SHA256SUMS"
    paths = [source, target, receipt, sums]
    if item.evidence:
        proof = (target.parent / "SHA256SUMS" if key in PRACTICE
                 else target.parent.parent / "Python-Class-Verification.json")
        paths.append(proof)
    _require(len(set(paths)) == len(paths), PROTECTED)
    folders = _paths(root, paths)
    _git(root, paths)
    vb.idle(target.parent)
    vb.idle(source)
    state = {source: _guard(source, cutoff, item.source_mode), sums: _guard(sums, cutoff)}
    line = f"{item.digest}  {source.name}".encode()
    _require(_read_pin(sums, item.manifest).splitlines().count(line) == 1, "원본 지문 누락")
    if item.evidence:
        state[proof] = _guard(proof, cutoff)
        evidence = _read_pin(proof, item.evidence)
        if key in PRACTICE:
            _require(target.name == source.name and evidence.splitlines().count(line) == 1, "연습 사본 지문 누락")
        else:
            data = json.loads(evidence, object_pairs_hook=_unique)
            _require(data["packages"][target.relative_to(proof.parent).as_posix()] == item.digest, CHANGED)
    exists = os.path.lexists(target)
    if exists:
        state[target] = _guard(target, cutoff, item.mode)
        _require(state[target][:2] != state[source][:2], PROTECTED)
    recorded = os.path.lexists(receipt)
    if recorded:
        state[receipt] = _guard(receipt, time.time(), 0o600)
        raw = _read(receipt, 4096)
        moment = json.loads(raw, object_pairs_hook=_unique)["mtime_ns"]
        _require(type(moment) is int and 0 < moment <= int(cutoff * 10**9), CHANGED)
        data = _receipt(key, item, state[source], moment, folders[target.parent])
        _require(raw == (json.dumps(data, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()
                 and (not exists or state[target][5] == moment), "원본 또는 정리 기록이 변경됐습니다.")
    elif not exists:
        raise ValueError("정리 기록이 없는 누락 파일입니다. 임의로 만들지 않습니다.")
    else:
        moment = state[target][5]
        data = _receipt(key, item, state[source], moment, folders[target.parent])
    status = "present" if restore and exists else ("eligible" if exists else "retired")
    with ExitStack() as stack:
        base_fd = os.open(base, vb.DIRECTORY)
        stack.callback(os.close, base_fd)
        parent = os.open(target.parent, vb.DIRECTORY)
        stack.callback(os.close, parent)

        def recheck():
            _git(root, paths)
            vb.idle(source)
            if exists:
                vb.idle(target)
            _require(folders == _paths(root, paths) and folders[base] == vb.stamp(os.fstat(base_fd))[:3]
                     and folders[target.parent] == vb.stamp(os.fstat(parent))[:3]
                     and all(vb.regular(p, 2 << 30, time.time()) == s for p, s in state.items())
                     and os.path.lexists(target) == exists, CHANGED)
            if exists:
                _require(vb.stamp(os.stat(target.name, dir_fd=parent, follow_symlinks=False)) == state[target], CHANGED)

        if restore and not exists:
            _restore(parent, target.name, source, state[source], item, moment, recheck)
            status = "restored"
        else:
            _compare(source, state[source], item, target if exists else None, state.get(target))
            recheck()
            if apply and exists:
                if not recorded:
                    qa_run._record(base_fd, receipt.name, data)
                    state[receipt] = _guard(receipt, time.time(), 0o600)
                    _require(json.loads(_read(receipt, 4096), object_pairs_hook=_unique) == data, CHANGED)
                recheck()
                os.unlink(target.name, dir_fd=parent)
                os.fsync(parent)
                status = "removed"
    return dict(status=status, bytes=item.size, sha256=item.digest, source=item.source,
                copy=item.target, receipt=receipt.name)


def sweep(root, *, apply=False, restore=False, only=None):
    _require(root.is_absolute() and root.resolve(strict=True) == root, PROTECTED)
    vb.folder(root, root / BASE)
    rows = []
    if only in ("initial", "practice"):
        keys = [key for key in COPIES if (key in PRACTICE) == (only == "practice")]
    else:
        keys = [only] if only else COPIES
    with vb.exclusive(root / BASE):
        for key in keys:
            try:
                detail = process(root, key, time.time() - vb.AGE, apply=apply, restore=restore)
            except (OSError, ValueError, RuntimeError, KeyError, TypeError, RecursionError, subprocess.SubprocessError) as exc:
                detail = dict(status="retained", reason=str(exc) if type(exc) is ValueError else type(exc).__name__)
            rows.append(dict(key=key, **detail))
    return rows


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    actions = parser.add_mutually_exclusive_group()
    actions.add_argument("--apply", action="store_true", help="보관 원본과 같은 작업 사본만 정리합니다.")
    actions.add_argument("--restore", action="store_true", help="정리 기록이 있는 사본을 원래 경로에 복원합니다.")
    actions.add_argument("--dry-run", action="store_true", help="변경 없이 대조만 합니다. 기본값입니다.")
    parser.add_argument("--only", choices=["initial", "practice", *COPIES],
                        help="초기 평가·검사 사본(initial), 연습 ZIP 사본(practice), 또는 개별 사본을 지정합니다.")
    args = parser.parse_args(argv)
    if sys.platform != "darwin" or os.getuid() == 0:
        parser.error("Mac 일반 계정으로 실행하세요.")
    try:
        rows = sweep(vb.ROOT, apply=args.apply, restore=args.restore, only=args.only)
    except (ValueError, RuntimeError, OSError):
        parser.error("시험 경로와 다른 정리 작업의 실행 여부를 확인하세요.")
    print(json.dumps(rows, ensure_ascii=False, indent=2))
    return int(any(row["status"] == "retained" for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
