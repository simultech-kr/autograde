"""External upgrade_web.py for the R10.49.45 to .46 classroom grader.

Only the fixed-stdio grader and the container lifecycle change. Pin the whole
release and the installed payload separately. No application code from the
candidate or a course database is needed to compare those two snapshots.
"""
import json
from pathlib import Path
import zipfile
import zlib

if __package__ == "scripts":
    from scripts import classroom_bicycle_policy as tree
    from scripts.deploy import upgrade_compatibility as core
else:
    # These modules are staged alongside this file by the offline updater.
    import upgrade_tree as tree
    import upgrade_compatibility as core


TRANSITION = "fast-classroom-r10.49.45-r10.49.46"
RELEASES = {
    "be6be78a4f894dad414cce4293c3eb2180b206d0b97ed8636a59fa648de14833": ("standard", 45),
    "56076f779d1e2ea8ae5cb9f2f9ded285208579d8f5272ba9670d13f03ffc179d": ("google", 45),
    "25de1044cc501ac11265360c31d27a4b1a32c2102b34ea587bdf961fea4e915c": ("standard", 46),
    "5cb56b35a727d9791a0d49da8a10acf7ef093be56f7500f14743b9610e9e379d": ("google", 46),
}
PAYLOADS = {
    ("standard", 45): "2ee18a79c4a41f7d2db23740511f128e679470b0f5e90b37e9fe1217643be066",
    ("google", 45): "40961604d808834f8da629271204cd0ae2f43679af45849e2f87b56f88184084",
    ("standard", 46): "5e6541afa420fa8be7666844a8731b75cb7a9da20d46f496350ea521ba3001c2",
    ("google", 46): "7a34ff99a8e4ec9f4fa691bfd6be4eb3ad7b1f34474ec7c7552f3931732006bf",
}


def transition(start):
    if type(start) is not int or start != 45:
        raise ValueError("같은 판의 R10.49.45 설치본과 백업을 확인하세요.")
    return TRANSITION


def _review(source: Path, *, installed: bool):
    root = source.resolve(strict=True)
    if root != source.absolute():
        raise ValueError("설치 원본의 실제 경로를 지정하세요.")
    files = json.loads(core._file(root, tree._MANIFEST).read_bytes(), object_pairs_hook=tree._unique)
    manifest = core._fingerprint(files)
    release = RELEASES.get(manifest)
    if not release:
        raise ValueError("검증한 R10.49.45 또는 R10.49.46의 설치 목록을 확인하세요.")
    tree._check_tree(core, root, files, release[0], installed)
    payload = core._inspect(root)
    digest = core._fingerprint(payload)
    if digest != PAYLOADS[release] or core._GUIDANCE_SCHEMA not in payload:
        raise ValueError("서버 패키지와 설치 기록이 다릅니다.")
    return release, manifest, digest


def check_compatibility(current_source: Path, candidate_source: Path, operation="upgrade"):
    if operation not in ("upgrade-plan", "upgrade"):
        raise ValueError("완료된 전환은 자동으로 되돌릴 수 없습니다.")
    try:
        (before, start), original, old = _review(current_source, installed=True)
        (edition, end), target, new = _review(candidate_source, installed=False)
    except (OSError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error, json.JSONDecodeError,
            UnicodeError) as exc:
        raise ValueError("설치 원본과 서버 패키지를 확인하세요.") from exc
    if before != edition or end != 46:
        raise ValueError("같은 판의 R10.49.46으로만 전환할 수 있습니다.")
    result = dict(core._FORMATS, platform_schema=28, source_platform_schema=28, edition=edition,
                  storage_sha256=old, migration_required=False, rollback_supported=False)
    if start != end:
        result.update(reviewed_transition=transition(start), target_sha256=new,
                      source_manifest_sha256=original, target_manifest_sha256=target,
                      proxy_policy="manual-review-required")
    return result
