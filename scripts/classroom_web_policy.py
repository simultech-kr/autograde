"""Review a portal-only transition, using the storage inspector of the shipped installer."""
import json
from pathlib import Path
import zipfile
import zlib

# Keys are canonical SHA-256s of complete source manifests. Versioned outside
# the payload: neither signed-off source tree must be patched to recognise the other.
RELEASES = {
    "268d265aa122676db5a17f5d149c421ee24698cc48ef75145df5d4bdc8c4dd90": ("standard", 30),
    "4a4d071a4075c959c2c886514b1891b817d3c93213e738ffd331292efcc0a661": ("google", 30),
    "c9e2775703a7f15041955675c0263d3229fd8a6844ce89f7767a29ebcfed36e7": ("standard", 31),
    "8b208d1db4390477439688996135324c1161463dff97d17f0684bde8018d6d75": ("google", 31),
}
PAYLOAD = {
    "standard": "1d24f6cd5fa4735796789388fda3dc7d7ea2a1e55400e82bab9bde32fbae4fa9",
    "google": "74e42c7c2e241ed96a4237269c40c117a05ed25d33389e9d8b880c120cb9bc91",
}
PRACTICE = {
    "standard": "fc5d40a22b95918383ccdfe94641c8d80806c3f77d9f9146ac29210149a12766",
    "google": "942daa70257600d288cc742d84aa04450efe8d15f2ea71cc0d9ebfe483db238f",
}
TRANSITION = "practice-r10.49.30-r10.49.31"


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("설치 목록에서 같은 파일을 두 번 지정했습니다.")
    return result


def _review(source: Path):
    import upgrade_compatibility as core

    if source.is_symlink():
        raise ValueError("설치 원본 경로를 지정하세요.")
    root = source.resolve(strict=True)
    raw = core._file(root, ".autograde-source-manifest.json").read_bytes()
    files = json.loads(raw, object_pairs_hook=_unique)
    fingerprint = core._fingerprint(files)
    if fingerprint not in RELEASES:
        raise ValueError("검증한 R10.49.30 또는 R10.49.31의 설치 목록을 확인하세요.")
    edition, version = RELEASES[fingerprint]
    for name, expected in files.items():
        if core._sha(core._file(root, name).read_bytes()) != expected:
            raise ValueError("설치 목록과 실제 파일이 다릅니다. 원본 파일을 확인하세요.")
    payload = core._inspect(root)
    if core._GUIDANCE_SCHEMA not in payload or core._fingerprint(payload) != PAYLOAD[edition]:
        raise ValueError("기존 채점 서버와 같은 판의 설치 원본을 확인하세요.")
    return edition, version, fingerprint


def check_compatibility(current_source: Path, candidate_source: Path, operation="upgrade"):
    import upgrade_compatibility as core

    if operation not in ("upgrade-plan", "upgrade"):
        raise ValueError("이전 버전 복귀 불가 · 완료된 전환은 자동으로 되돌릴 수 없습니다.")
    try:
        before, start, previous = _review(current_source)
        edition, end, target = _review(candidate_source)
    except (OSError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error, json.JSONDecodeError) as exc:
        raise ValueError("두 설치본의 원본 목록과 서버 패키지를 확인하세요.") from exc
    if before != edition or start not in (30, 31) or end != 31:
        raise ValueError("R10.49.30에서 같은 판의 R10.49.31로만 전환할 수 있습니다.")
    report = dict(core._FORMATS, platform_schema=28, source_platform_schema=28, edition=edition,
                  storage_sha256=PAYLOAD[edition], migration_required=False, rollback_supported=False)
    if previous != target:
        report.update(reviewed_transition=TRANSITION, target_sha256=PAYLOAD[edition],
                      source_manifest_sha256=previous, target_manifest_sha256=target)
    return report
