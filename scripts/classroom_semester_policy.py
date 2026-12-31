"""Pinned R10.49.32–36 to R10.49.37 upgrade policy, loaded outside the installation."""
import json
from pathlib import Path
import zipfile
import zlib

if __package__ == "scripts":
    from scripts import classroom_bicycle_policy as previous
else:
    # maintain.py verifies the exact previous policy before staging this file.
    import upgrade_tree as previous


RELEASES = {
    **previous.RELEASES,
    "4f6ffd0e07f02d168214b98f0663e07198a47850979242cdf967cd83ba224d75": ("standard", 37),
    "ff68e10ca3154288514a58093bcdefad5400e23fa98dce27ca01956eb60c12a9": ("google", 37),
}
PAYLOADS = {
    **previous.PAYLOADS,
    ("standard", 37): "63a00d4290dd38e08fec65bb9d7dbf24004827b873c20240597dfdc633c9c083",
    ("google", 37): "a19e61ea177ce4fce0a51592ded3400fc9f76b75c99baed6c33ef48140c485fe",
}
SEMESTER = {
    "standard": "90d2eaee62b5d16bfa2c718f9be7925098ce629c8b743e6ef0668ab7f16e5052",
    "google": "4467c4bfaa496bfadb0a7807e5fc04bc0751131f573bafc4a9f983c06e51475d",
}


def transition(start):
    if type(start) is not int or start not in range(32, 37):
        raise ValueError("R10.49.32부터 R10.49.36까지의 설치본을 확인하세요.")
    return f"semester-r10.49.{start}-r10.49.37"


def _review(core, source: Path, *, installed):
    root = source.resolve(strict=True)
    if root != source.absolute():
        raise ValueError("설치 원본의 실제 경로를 지정하세요.")
    files = json.loads(core._file(root, previous._MANIFEST).read_bytes(), object_pairs_hook=previous._unique)
    fingerprint = core._fingerprint(files)
    if fingerprint not in RELEASES:
        raise ValueError("검증한 R10.49.32~37의 설치 목록을 확인하세요.")
    release = RELEASES[fingerprint]
    previous._check_tree(core, root, files, release[0], installed)
    payload = core._inspect(root)
    digest = core._fingerprint(payload)
    if core._GUIDANCE_SCHEMA not in payload or digest != PAYLOADS[release]:
        raise ValueError("서버 패키지와 설치 기록이 다릅니다.")
    return release, fingerprint, digest


def check_compatibility(current_source: Path, candidate_source: Path, operation="upgrade"):
    if operation not in ("upgrade-plan", "upgrade"):
        raise ValueError("이전 버전 복귀 불가 · 완료된 전환은 자동으로 되돌릴 수 없습니다.")
    import upgrade_compatibility as core

    try:
        (before, start), original, old = _review(core, current_source, installed=True)
        (edition, end), target, new = _review(core, candidate_source, installed=False)
    except (OSError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error, json.JSONDecodeError,
            UnicodeError) as exc:
        raise ValueError("설치 원본과 서버 패키지를 확인하세요.") from exc
    if before != edition or end != 37:
        raise ValueError("검증된 같은 판의 R10.49.37로만 전환할 수 있습니다.")
    result = dict(core._FORMATS, platform_schema=28, source_platform_schema=28, edition=edition,
                  storage_sha256=old, migration_required=False, rollback_supported=False)
    if start != end:
        result.update(reviewed_transition=transition(start), target_sha256=new,
                      source_manifest_sha256=original, target_manifest_sha256=target,
                      proxy_policy="manual-review-required")
        if start == 32:
            result["practice_draft_initialization"] = "first-start"
    return result
