"""Reproducible Ubuntu field kits. The build uses local, pinned inputs."""
import argparse
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import sys
import tempfile
from zipfile import ZipFile

if __package__:
    from .classroom_quiz_policy import QUIZ
    from .classroom_recovery_policy import RECOVERY
    from . import build_python_acceptance as pack, classroom_maintenance, field_briefing, ubuntu_prepare_4927 as prep
    from . import classroom_performance_policy, classroom_publication_policy, classroom_web_policy
    from . import classroom_draft_policy, classroom_transfer_policy, publication_field_runner, ubuntu_arm_field
else:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    try:
        from scripts.classroom_quiz_policy import QUIZ
        from scripts.classroom_recovery_policy import RECOVERY
        from scripts import build_python_acceptance as pack, classroom_maintenance, field_briefing, ubuntu_prepare_4927 as prep
        from scripts import classroom_performance_policy, classroom_publication_policy, classroom_web_policy
        from scripts import classroom_draft_policy, classroom_transfer_policy, publication_field_runner, ubuntu_arm_field
    finally:
        sys.path.pop(0)


RELEASES = {
    27: classroom_maintenance.CURRENT,
    28: classroom_maintenance.RECEIPT,
    29: classroom_maintenance.PORTAL,
    30: classroom_maintenance.FEEDBACK,
    31: classroom_web_policy.PRACTICE,
    38: classroom_publication_policy.PUBLICATION,
    39: classroom_performance_policy.PERFORMANCE,
    40: classroom_transfer_policy.TRANSFER,
    41: classroom_draft_policy.DRAFT,
    44: QUIZ,
    45: RECOVERY,
    46: field_briefing.servers(46),
    48: field_briefing.servers(48),
    49: field_briefing.servers(49),
    50: field_briefing.servers(50),
}
PUBLICATION_CHECKS = (38, 39, 40, 41, 44, 45, 46, 48, 49, 50)
DUAL_ARCH = (31, *PUBLICATION_CHECKS)
COMPARISON = {
    "Autograde-Compare.pyz": "3c19fada4b4882560519fe3b201d5366d236b250d7c9dafa842b161ce5ef5bee",
    "review-targets.json": "5230cd7d447bb13e87204add34ad93e98d508b9025a50e49f589e88ff393f1af",
}
PRACTICE_COMPARISON = {
    "Autograde-Compare.pyz": "55fb792ee2dbb2cbf4d905923201ce6d2b6c1094e0432831baa50c3c843c2ffc",
    "review-targets.json": "3a52600a6c1e34356812d14edac2b29f642b2884cf27a55f9a55cb863995a480",
}


def runner_hash(target):
    if target == 50:
        return publication_field_runner.UX_RUNNER
    if target == 49:
        return publication_field_runner.LAB_RUNNER
    return publication_field_runner.RUNNER if target in PUBLICATION_CHECKS else prep.RUNNER


def comparison(target, arch):
    if target in PUBLICATION_CHECKS and arch in ("amd64", "arm64"):
        # The original installation comparators only cover earlier releases.
        return {}
    if arch == "arm64" and target == 31:
        # The installation comparator covers Mac ARM64 and Ubuntu AMD64.
        # The ARM Ubuntu rehearsal never ships that tool or claims its result.
        return {}
    if arch != "amd64":
        raise ValueError("Ubuntu ARM64 수업 점검은 R10.49.31, R10.49.38~41, R10.49.44~46 또는 R10.49.48~49를 선택하세요.")
    return {30: COMPARISON, 31: PRACTICE_COMPARISON}.get(target, {})


def _release_source(name, target):
    """Bind a single pair of reviewed server hashes at build time.

    Keep the two original standalone .27 scripts reproducible. The verifier
    on the lab PC cannot select a different version via argv, env or a file.
    """
    if target not in RELEASES:
        raise ValueError("지원하지 않는 Ubuntu 수업 점검 버전입니다.")
    source = pack._source(pack.ROOT, "scripts/" + name)
    base = RELEASES[27]
    if pack._literal(source, "SERVERS") != base or b"R10.49.27" not in source:
        raise ValueError("R10.49.27 수업 점검 도구의 원본을 확인하세요.")
    for edition, pin in base.items():
        if source.count(pin.encode()) != 1:
            raise ValueError("서버 원본 검증값이 중복되거나 없습니다.")
        source = source.replace(pin.encode(), RELEASES[target][edition].encode())
    source = source.replace(b"R10.49.27", f"R10.49.{target}".encode())
    if target in PUBLICATION_CHECKS:
        if source.count(prep.RUNNER.encode()) != 1:
            raise ValueError("기존 점검기 SHA-256을 확인하세요.")
        source = source.replace(prep.RUNNER.encode(), runner_hash(target).encode())
    if pack._literal(source, "SERVERS") != RELEASES[target]:
        raise ValueError("준비 도구와 대상 서버 버전이 다릅니다.")
    return source


def classroom_source(target=27, *, arch="amd64"):
    comparison(target, arch)
    source = _release_source("ubuntu_classroom_4927.py", target)
    if target in DUAL_ARCH:
        guard = b'require(arch and release.get("ID")'
        label = "ARM64" if arch == "arm64" else "x86-64"
        if source.count(guard) != 1:
            raise ValueError("Ubuntu 장비 확인 위치가 바뀌었습니다.")
        source = source.replace(guard, f'require(arch == "{arch}" and release.get("ID")'.encode())
        source = source.replace("Ubuntu 24.04 x86-64 또는 ARM64".encode(), f"Ubuntu 24.04 {label}".encode())
    if target >= 29:
        # Pass the already verified record directly to the standalone renderer.
        anchor = b"\n\n\ndef main(argv=None):"
        success = 'print("통과 · 실습 다운로드'.encode()
        if source.count(anchor) != 1 or source.count(success) != 1:
            raise ValueError("수업 결과 반환 위치를 확인하세요.")
        source = source.replace(anchor, b"\n    return data" + anchor)
        source = source.replace(success, 'print("측정 완료 · 실습 다운로드'.encode())
    for key, expected in (("RUNNER", runner_hash(target)), ("IMAGES", prep.grader.IMAGES)):
        if pack._literal(source, key) != expected:
            raise ValueError(f"수업 검증기와 준비 도구의 {key} 기준이 다릅니다.")
    return source


def preparation(target=27, *, arch="amd64"):
    reviewed = comparison(target, arch)
    main = _release_source("ubuntu_prepare_4927.py", target)
    if pack._literal(main, "RUNNER") != runner_hash(target):
        raise ValueError("준비 도구와 모의 수업 실행기가 다릅니다.")
    viewer = {}
    arm = arch == "arm64"
    if target >= 29:
        main = field_briefing.packaged_main(main)
        result = pack._source(pack.ROOT, "scripts/field_result.py")
        if target in DUAL_ARCH:
            # Preserve the issued x86-only result renderer for .29 and .30.
            guard = b'data["arch"] != "x86_64"'
            if result.count(guard) != 1:
                raise ValueError("Ubuntu 결과 화면의 CPU 확인 위치를 점검하세요.")
            result = result.replace(guard, b'data["arch"] != config["ubuntu_arch"]')
        if target in PUBLICATION_CHECKS:
            guard = b'data["arch"] != config["ubuntu_arch"]'
            result = result.replace(guard, guard +
                                    b'\n            or data["kit_sha256"] not in config["servers"].values()'
                                    b'\n            or data["runner_sha256"] != config["tool"]')
            compile(result, "field_result.py", "exec")
        viewer = {"field_result.py": result, "START.html": field_briefing.render(
            target=target, ubuntu_arm_bundles=ubuntu_arm_field.BUNDLES if arm else None)}
    if reviewed:
        # Check the two review files with the rest of the kit. Only an operator
        # explicitly invoking the comparator can read an installed classroom.
        anchor = b"    files = locks(kit, runner, edition)"
        if main.count(anchor) != 1:
            raise ValueError("설치본 대조 도구 확인 위치를 점검하세요.")
        pins = "".join(f'    pinned(root / "{name}", "{pin}", 2 << 20)\n'
                       for name, pin in reviewed.items()).encode("ascii")
        main = main.replace(anchor, pins + anchor)
        compile(main, "prepare.pyz", "exec")
    offline = pack._source(pack.ROOT, "scripts/prepare_offline_classroom.py")
    if arm:
        main, offline = ubuntu_arm_field.sources(main, offline)
    return pack._archive({
        "__main__.py": main, **viewer,
        "classroom.py": classroom_source(target, arch=arch),
        "prepare_offline_classroom.py": offline,
        **{name: pack._source(pack.ROOT, "scripts/" + name)
           for name in ("classroom_trial.py", "ubuntu_trial_guard_4920.py")},
    })


def archive(server, runner, grader, guide, *, target=27, review=None, arch="amd64"):
    tool = preparation(target, arch=arch)
    # A concurrent edit cannot give the manual and automatic paths different verifiers.
    with ZipFile(BytesIO(tool)) as embedded:
        source = embedded.read("classroom.py")
        viewer = {"START.html": embedded.read("START.html")} if target >= 29 else {}
    reviewed = comparison(target, arch)
    if bool(reviewed) != (review is not None):
        raise ValueError("R10.49.30과 R10.49.31 Ubuntu x86-64에만 해당 판의 --review 폴더를 지정하세요.")
    if reviewed:
        viewer.update({name: prep.pinned(review / name, pin, 2 << 20) for name, pin in reviewed.items()})
    files = {
        **viewer,
        "README.md": prep.offline.local(prep.location(guide), 1 << 20),
        "prepare.pyz": tool,
        "classroom.py": source,
        "QA3.pyz": prep.pinned(runner, runner_hash(target), 2 << 20),
        "grader.pyz": prep.pinned(grader, prep.grader.GRADERS[arch], 64 << 20),
    }
    # A newer guide may also mention an older release in an upgrade note.
    heading = files["README.md"].decode("utf-8").partition("\n")[0]
    if f"R10.49.{target}" not in heading.split():
        raise ValueError("설치 안내와 대상 버전을 확인하세요.")
    if target in DUAL_ARCH and ("ARM64" if arch == "arm64" else "x86-64") not in heading.split():
        raise ValueError("설치 안내와 시험 장비의 CPU를 확인하세요.")
    for edition, pin in RELEASES[target].items():
        kit = prep.pinned(server / f"{edition}.tar.gz", pin, 10 << 20)
        locks = prep.locks(kit, files["QA3.pyz"], edition)
        if arch == "arm64":
            ubuntu_arm_field.packages(locks)
        files[f"server/{edition}.tar.gz"] = kit
    files["SHA256SUMS"] = "".join(
        f"{sha256(data).hexdigest()}  {name}\n" for name, data in sorted(files.items())
    ).encode("ascii")
    return pack._archive(files)


def build(server, runner, grader, guide, output, *, target=27, review=None, arch="amd64"):
    dest = prep.offline._new(prep.location(output))
    data = archive(server, runner, grader, guide, target=target, review=review, arch=arch)
    with tempfile.TemporaryDirectory(dir=dest.parent) as tmp:
        stage = Path(tmp) / "field.zip"
        stage.write_bytes(data)
        os.link(stage, dest)
    return sha256(data).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--target", type=int, choices=tuple(RELEASES), default=27,
                        help="R10.49 release number (default 27)")
    parser.add_argument("--server", required=True, type=Path, help="Selected release's server/ directory")
    parser.add_argument("--runner", required=True, type=Path, help="QA3.pyz")
    parser.add_argument("--grader", required=True, type=Path, help="Matching Linux CPU grader (amd64 or arm64)")
    parser.add_argument("--guide", required=True, type=Path, help="UTF-8 README.md source")
    parser.add_argument("--arch", choices=("amd64", "arm64"), default="amd64")
    parser.add_argument("--review", type=Path, help="Matching Ubuntu AMD64 verifier for R10.49.30 or .31")
    parser.add_argument("--output", required=True, type=Path, help="New ZIP path")
    args = parser.parse_args()
    try:
        print(f"{build(**vars(args))}  {args.output.name}")
    except (prep.offline.Stop, OSError, ValueError) as exc:
        parser.exit(1, f"생성 중단 · {exc}\n")
