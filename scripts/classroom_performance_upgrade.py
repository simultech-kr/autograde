"""Standalone R10.49.38 → R10.49.39 compatibility policy for the external updater.

The web and database formats are unchanged. The new worker accepts the old
fixed-stdio recipe. Do not advertise an automatic downgrade in the reverse
direction: the original worker cannot grade a lab created by the new one.
"""
import json
from pathlib import Path
import zipfile
import zlib

if __package__ == "scripts":
    from scripts import classroom_bicycle_policy as tree
else:
    import upgrade_tree as tree


RELEASES = {
    "902cbf09c69fa14dfcb2d5812c17ae262d949cfde928e3fef55993a2aec1efb7": ("standard", 38),
    "ccd6083c0dff008a2fe2892e9307bf2b5aa63d9da587357b57bbea2329474f7a": ("google", 38),
    "f249f998a3176ba7abcc9ad5911a4261a81c61654606cbc21cc59a24f08195da": ("standard", 39),
    "bb8afc363b95b553384d9064ac11ae51c5424569a861fe4559700310c69ff139": ("google", 39),
}
PAYLOADS = {
    ("standard", 38): "3c6280b4fb21538648d982bf3281a25c195c433a2a6ccaa893d10c9bd5831bda",
    ("google", 38): "dae7eaaaaa7d52b31398bc53be5e70e838ec778663949b74ef02224809ae8581",
    ("standard", 39): "75ac376c0913bb4607e16f720b93d84affd7a0d47e001ee45dfc4949527a9983",
    ("google", 39): "e592253b3a21591f65781465eb4eaacdbbc6313ee98e9651552ef18fd17bd2b6",
}


def transition(start):
    if type(start) is not int or start != 38:
        raise ValueError("먼저 같은 판의 R10.49.38을 설치하고 수업과 백업을 확인하세요.")
    return "performance-r10.49.38-r10.49.39"


def _review(core, source: Path, *, installed):
    root = source.resolve(strict=True)
    if root != source.absolute():
        raise ValueError("설치 원본의 실제 경로를 지정하세요.")
    files = json.loads(core._file(root, tree._MANIFEST).read_bytes(), object_pairs_hook=tree._unique)
    manifest = core._fingerprint(files)
    if manifest not in RELEASES:
        raise ValueError("검증한 R10.49.38 또는 R10.49.39의 설치 목록을 확인하세요.")
    release = RELEASES[manifest]
    tree._check_tree(core, root, files, release[0], installed)
    payload = core._inspect(root)
    digest = core._fingerprint(payload)
    if digest != PAYLOADS[release] or core._GUIDANCE_SCHEMA not in payload:
        raise ValueError("서버 패키지와 설치 기록이 다릅니다.")
    return release, manifest, digest


def check_compatibility(current_source: Path, candidate_source: Path, operation="upgrade"):
    if operation not in ("upgrade-plan", "upgrade"):
        raise ValueError("완료된 전환은 자동으로 되돌릴 수 없습니다.")
    import upgrade_compatibility as core

    try:
        (before, start), original, old = _review(core, current_source, installed=True)
        (edition, end), target, new = _review(core, candidate_source, installed=False)
    except (OSError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error, json.JSONDecodeError,
            UnicodeError) as exc:
        raise ValueError("설치 원본과 서버 패키지를 확인하세요.") from exc
    if before != edition or end != 39:
        raise ValueError("같은 판의 R10.49.39로만 전환할 수 있습니다.")
    result = dict(core._FORMATS, platform_schema=28, source_platform_schema=28, edition=edition,
                  storage_sha256=old, migration_required=False, rollback_supported=False)
    if start != end:
        result.update(reviewed_transition=transition(start), target_sha256=new,
                      source_manifest_sha256=original, target_manifest_sha256=target,
                      proxy_policy="manual-review-required")
    return result
