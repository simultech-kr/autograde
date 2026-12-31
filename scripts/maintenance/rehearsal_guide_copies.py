"""Verify, retire or restore one unpacked guide ZIP from four historical Mac rehearsals."""
from argparse import ArgumentParser
from contextlib import ExitStack
from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import stat
import subprocess
import sys
import time
from zipfile import ZipFile, BadZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts.delivery_signature.verify import _regular, _unique
from scripts.maintenance import qa_run, retired_trial_copies as copies, teaching_checks as tc, verified_builds as vb
from scripts.qa_files import _read, _require

NAME = tc.NAME
KIT = "Autograde-Python-Instructor-Kit.zip"
GUIDE = "Autograde-Python-0.5.34"
MOMENT = 315500400000000000
ERROR = "리허설 원본, Presenter, 시험 기록, 보존 표식 또는 사용 상태를 확인하세요."
# Size and SHA-256 of ZIP, release manifest, unpacked manifest, distribution manifest and teacher trial.
CHECKS = {
    "R3": (51419761,
        "7090494d9058c7309811823ba6cdf0a105c3ff8779b5db6abf5603aa0f7d264d",
        "d92ac4a69ce6e98365060703d26e84cab214adf1707e382c9d8d1bc7a0720649",
        "d039adbb3a72a29304953604f576ff76fa9bdd955c0dc57bb9e89f25ac6ebd1e",
        "0d2a3dab9e4b1de010124370c3ee42cd37cede0936337cb6056a8d505d28317b",
        "1c61314d92a4d55929afd80a508ba478bc53c745cf750a1f2bbbc6ec8fdb2a57",
    ),
    "R4": (51427349,
        "4251da58ac442d5cee06a67973638b38cb03f1cd8072825604202a7a41bd3866",
        "ec2ef15f52c6853910e8fa322622a2daf1978559a1029b265adfa2aa24193ad5",
        "4894eff30d1a9ebefb32e38f4fb34b8b6a1a827437ff611c98d7bc8d245fca19",
        "2ab2c5f291d8dbe092c3b6e9a70e978f2c1709a1ce6d8f5583bcb5403ae87b28",
        "1a8b0c9735434fe5cb61c838bd686e73976bf79cf4814a957db37cb7c7368343",
    ),
    "R7": (51434182,
        "fb6bee282eef26a493a4d8156b4101374341131e3facf25fa4db9cd7b0f2c9aa",
        "6d7762d4544831d63fadf9b9338a3f3b36a5f104c782612f990a64c7bb4f91ad",
        "6460d4a70a94721c9b6c70568987ac9c077de0e0488615e48aad1d1e040bbdfc",
        "4ff923a78fc568fa9ed13ebd67408e2f690f3e2e274fee927ac7d9f248a32ea1",
        "7d09f4069b2e95cfcabce75cd8dc738bf86ef3994ef441473e35545deb6c59f6",
    ),
    "R8.1": (51443836,
        "ef5c02981e51e89bda6c4ef8bfcd10282b5e251ce87addbce9f99fcef941440b",
        "41730314f2e5d8c307684b52b4ba9e17c70505b1cc76bee61863d4a3f2383765",
        "9cc709238a1461008c3ff9fac83aba43e920a914033376cae9a7f7818705f5b2",
        "5ab42f278259322e4c41a5399edaa537f0c1311235a84a11f334f71ed22c9858",
        "b8fd16201571b7309ce3624137e5d3b9024305a58428d8e570c84edfc42055f2",
    ),
}


def _inspect(root, paths):
    folders = tc._inspect(root, paths)
    _require(not any(os.path.lexists(str(p) + tag) for p in paths
                     for tag in (".building", ".preserve", ".retain", ".in-use")), ERROR)
    return folders


def _digest(path):
    with _regular(path) as (stream, _):
        return file_digest(stream, "sha256").hexdigest()


def _presenter(path, distribution, members):
    with _regular(path) as (stream, _):
        digest = file_digest(stream, "sha256").hexdigest()
        _require(distribution.count(f"{digest}  {path.name}") == 1, ERROR)
        stream.seek(0)
        with ZipFile(stream) as archive:
            expected = {GUIDE + "/" + name: value for name, value in members.items()}
            for entry in archive.infolist():
                _require(entry.filename in expected and entry.orig_filename == entry.filename
                         and stat.S_ISREG(entry.external_attr >> 16) and entry.file_size < 64 << 20, ERROR)
                with archive.open(entry) as member:
                    _require(file_digest(member, "sha256").hexdigest() == expected.pop(entry.filename), ERROR)
            _require(not expected, ERROR)


def run(root, key, *, apply=False, restore=False, verify=False):
    _require(key in CHECKS and sum((apply, restore, verify)) <= 1 and root.is_absolute()
             and root.resolve() == root, ERROR)
    size, digest, pin, review, dist_pin, trial_pin = CHECKS[key]
    base = root / copies.BASE
    home = base / ("rehearsal-r" + key[1:]) / "0.5.34"
    source, kit = home / "teacher" / NAME, home / "teacher" / KIT
    target = home / "guide" / GUIDE / NAME
    sums, proof = home / "SHA256SUMS", target.parent / "SHA256SUMS"
    trial, dist = home / "qa/teacher-trial.json", home / "DISTRIBUTION-SHA256SUMS"
    presenter = home / f"Autograde-Python-Presenter-0.5.34-{key}.zip"
    record = base / f".rehearsal-guide-{key}.json"
    item = copies.Copy(str(source.relative_to(base)), str(target.relative_to(base)),
                       digest, size, 0o600, 0o600, pin, review)
    vb.folder(root, base)
    with vb.exclusive(base), ExitStack() as stack:
        cutoff = time.time() - vb.AGE
        paths = [source, kit, sums, proof, dist, trial, presenter, target, record]
        folders = _inspect(root, paths)
        if not verify:
            vb.idle(target.parent)
        existing, recorded = os.path.lexists(target), os.path.lexists(record)
        _require(existing or recorded, ERROR)
        state = {p: copies._guard(p, cutoff, 0o600 if p == source else None) for p in paths[:-2]}
        original = copies._read_pin(sums, pin).decode().splitlines()
        kit_digest = _digest(kit)
        for fingerprint, name in ((digest, "teacher/" + NAME), (kit_digest, "teacher/" + KIT),
                                  (trial_pin, "qa/teacher-trial.json")):
            _require(original.count(f"{fingerprint}  {name}") == 1, ERROR)
        evidence = json.loads(copies._read_pin(trial, trial_pin), object_pairs_hook=_unique)
        result = evidence["kit"]
        _require(evidence["kit_sha256"] == kit_digest and evidence["kit_members_verified"] == 10
                 and result["fresh_install"] is True and result["backup_and_restore"] is True
                 and result["guided_browser_grading"] == [60, 100] and result["previous_best"] == 60, ERROR)
        members = {proof.name: review}
        for line in copies._read_pin(proof, review).decode().splitlines():
            expected, name = line.split("  ", 1)
            _require(name not in members and name not in ("", ".", "..") and Path(name).name == name, ERROR)
            members[name] = expected
            if name != NAME:
                path = target.parent / name
                paths.append(path)
                state[path] = copies._guard(path, cutoff)
                _require(_digest(path) == expected, ERROR)
        _require(members.get(NAME) == digest and _inspect(root, paths) == folders, ERROR)
        _presenter(presenter, copies._read_pin(dist, dist_pin).decode().splitlines(), members)
        if existing:
            state[target] = copies._guard(target, cutoff, item.mode)
            _require(state[target][:2] != state[source][:2] and state[target][5] == MOMENT, ERROR)
        receipt = copies._receipt("rehearsal-guide-" + key, item, state[source], MOMENT, folders[target.parent])
        raw = (json.dumps(receipt, ensure_ascii=False, sort_keys=True, indent=2) + "\n").encode()
        if recorded:
            state[record] = copies._guard(record, time.time(), 0o600)
            _require(_read(record, 4096) == raw, ERROR)
        fd = os.open(base, vb.DIRECTORY)
        stack.callback(os.close, fd)
        parent = os.open(target.parent, vb.DIRECTORY)
        stack.callback(os.close, parent)
        names = set(members) - (set() if existing else {NAME})
        _require(set(os.listdir(parent)) == names, ERROR)

        def check():
            if not verify:
                vb.idle(source)
                vb.idle(presenter)
                if existing:
                    vb.idle(target)
            _require(_inspect(root, paths) == folders and folders[base] == vb.stamp(os.fstat(fd))[:3]
                     and folders[target.parent] == vb.stamp(os.fstat(parent))[:3]
                     and all(copies._guard(p, time.time()) == s for p, s in state.items())
                     and os.path.lexists(record) == (record in state)
                     and os.path.lexists(target) == existing, ERROR)
            current = set(os.listdir(parent))
            if restore and not existing:
                extra = current - names
                _require(names <= current and len(extra) == 1 and re.fullmatch(r"\.restore-[a-f0-9]{24}", extra.pop()), ERROR)
            else:
                _require(current == names, ERROR)
            if existing:
                _require(vb.stamp(os.stat(NAME, dir_fd=parent, follow_symlinks=False)) == state[target], ERROR)

        status = "retired"
        if restore and not existing:
            copies._restore(parent, NAME, source, state[source], item, MOMENT, check)
            status = "restored"
        else:
            copies._compare(source, state[source], item, target if existing else None, state.get(target))
            check()
            if existing:
                status = "present" if restore or verify else "eligible"
            if apply and existing:
                if not recorded:
                    qa_run._record(fd, record.name, receipt)
                    state[record] = copies._guard(record, time.time(), 0o600)
                    _require(_read(record, 4096) == raw, ERROR)
                check()
                os.unlink(NAME, dir_fd=parent)
                os.fsync(parent)
                status = "removed"
    return dict(case=key, status=status, bytes=size, sha256=digest, checked_entries=len(members),
                source=item.source, copy=item.target, receipt=record.name)


def main(argv=None):
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--case", choices=CHECKS)
    mode = parser.add_mutually_exclusive_group()
    for flag in ("apply", "restore", "verify"):
        mode.add_argument("--" + flag, action="store_true")
    args = parser.parse_args(argv)
    if (args.apply or args.restore) and not args.case:
        parser.error("--apply 및 --restore 작업에는 --case가 필요합니다.")
    if sys.platform != "darwin" or os.getuid() != os.geteuid() or not os.getuid():
        parser.error("Mac 일반 계정에서 실행하세요.")
    for case in ([args.case] if args.case else CHECKS):
        try:
            result = run(vb.ROOT, case, apply=args.apply, restore=args.restore, verify=args.verify)
        except (OSError, ValueError, RuntimeError, TypeError, KeyError, subprocess.SubprocessError, BadZipFile):
            parser.error(case + " " + ERROR)
        print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()

