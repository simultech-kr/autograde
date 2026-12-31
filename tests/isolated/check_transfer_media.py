"""Compare the executable payload of a tested Ubuntu kit with its handoff.

This checks local build products, not arbitrary downloads or publisher identity.
"""
import argparse
from contextlib import contextmanager
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile, ZIP_STORED

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts import build_quiz_room as quiz
from scripts import build_portal_room
from scripts import build_transfer_room as room, build_publication_room as issued, build_draft_room as draft

RELEASES = {40: room.RELEASE, 41: draft.RELEASE, 44: quiz.RELEASE,
            **{target: release for target, (release, _) in build_portal_room.TARGETS.items()}}


@contextmanager
def _verified_media(path, expected):
    """Read the same file descriptor throughout verification, even if the filename changes."""
    with path.open("rb") as file:
        if not re.fullmatch("[a-f0-9]{64}", expected) or file_digest(file, "sha256").hexdigest() != expected:
            raise ValueError("기준값과 ZIP이 일치하지 않습니다.")
        file.seek(0)
        with ZipFile(file) as media:
            yield media


def _components(media, cpu, release):
    """Confirm the actual runner, both servers, the CPU-specific grader and operator files."""
    base = f"{release.name}/{cpu}/"
    kit = media.read(base + f"{release.name}-{cpu}.zip")
    if sha256(kit).hexdigest() != release.kits[cpu]:
        raise ValueError("CPU 시험 도구가 다릅니다.")
    field = issued.field
    pins = {
        "QA3.pyz": field.runner_hash(release.target),
        "grader.pyz": field.prep.grader.GRADERS[cpu],
        "README.md": sha256(media.read(base + "README.md")).hexdigest(),
        "START.html": sha256(media.read(base + "START.html")).hexdigest(),
        **{f"server/{edition}.tar.gz": pin for edition, pin in field.RELEASES[release.target].items()},
    }
    expected = [*pins, "prepare.pyz", "classroom.py"]
    with ZipFile(BytesIO(kit)) as payload:
        if sorted(payload.namelist()) != sorted(expected + ["SHA256SUMS"]):
            raise ValueError("CPU 시험 도구의 파일 목록이 다릅니다.")
        hashes = {}
        for leaf in sorted(expected):
            with payload.open(leaf) as stream:
                hashes[leaf] = file_digest(stream, "sha256").hexdigest()
        lines = "".join(f"{pin}  {leaf}\n" for leaf, pin in hashes.items())
        if (any(hashes[k] != pin for k, pin in pins.items())
                or payload.read("SHA256SUMS") != lines.encode("ascii")):
            raise ValueError("CPU별 서버와 채점기, 점검기 및 안내를 확인하세요.")
        with ZipFile(BytesIO(payload.read("prepare.pyz"))) as tool:
            for leaf in ("classroom.py", "START.html"):
                if tool.read(leaf) != payload.read(leaf):
                    raise ValueError("수동 점검과 자동 점검 구성품이 다릅니다.")
    return hashes


def check(path, expected, *, release=room.RELEASE, components=None):
    name = release.name
    members = {"__main__.py", name + "/check-lab.py", name + "/SHA256SUMS"}
    for prefix in ("", "amd64/", "arm64/"):
        members.update(name + "/" + prefix + leaf for leaf in ("START.html", "README.md"))
    members.add(name + "/RESULTS.html")
    pins = {}
    for cpu, pin in release.kits.items():
        pins[f"{name}/{cpu}/{name}-{cpu}.zip"] = pin
        for edition, bundle in issued.room.BUNDLES[cpu].items():
            pins[f"{name}/offline/{edition}/ubuntu-{cpu}.zip"] = bundle
    members.update(pins)
    with _verified_media(path, expected) as media:
        if sorted(media.namelist()) != sorted(members):
            raise ValueError("예상한 배포 목록이 아닙니다.")
        if any(item.compress_type != ZIP_STORED or item.external_attr != 0o100600 << 16
               or item.file_size != item.compress_size or not 0 < item.file_size <= 120 << 20
               for item in media.infolist()):
            raise ValueError("배포 파일 형식이나 권한이 다릅니다.")
        fingerprints = {}
        for member in sorted(members):
            with media.open(member) as stream:
                fingerprints[member] = file_digest(stream, "sha256").hexdigest()
        if any(fingerprints[k] != v for k, v in pins.items()):
            raise ValueError("서버·채점기·의존성을 확인하세요.")
        for direct, member in [(True, "__main__.py"), (False, name + "/check-lab.py")]:
            if media.read(member) != issued.command(direct=direct, release=release):
                raise ValueError("검증된 실행 명령이 아닙니다.")
        manifest = name + "/SHA256SUMS"
        lines = sorted(f"{v}  {k.removeprefix(name + '/')}\n" for k, v in fingerprints.items()
                       if k not in ("__main__.py", manifest))
        if media.read(manifest) != "".join(lines).encode():
            raise ValueError("검증 목록이 다릅니다.")
        details = {cpu: _components(media, cpu, release) for cpu in release.kits}
        if components is not None:
            components.update(details)
    return fingerprints


def compare(before, after, *, release=room.RELEASE):
    permitted = {release.name + "/" + name for name in ("README.md", "START.html", "RESULTS.html", "SHA256SUMS")}
    if before.keys() != after.keys() or any(v != after[k] for k, v in before.items() if k not in permitted):
        raise ValueError("모의 수업 이후 실행 구성품이 변경되었습니다.")
    return [k for k, v in before.items() if v != after[k]]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("trial", type=Path)
    parser.add_argument("trial_sha256")
    parser.add_argument("final", type=Path)
    parser.add_argument("final_sha256")
    parser.add_argument("--target", type=int, choices=tuple(RELEASES), default=40)
    args = parser.parse_args()
    release = RELEASES[args.target]
    components = {}
    before = check(args.trial, args.trial_sha256, release=release)
    after = check(args.final, args.final_sha256, release=release, components=components)
    changed = compare(before, after, release=release)
    extra = dict(components=components) if args.target != 40 else {}
    print(json.dumps(dict(trial_sha256=args.trial_sha256, final_sha256=args.final_sha256,
                          changed=changed, identical=len(before)-len(changed), production_approved=False,
                          version=release.version, members=after, **extra), indent=2))
