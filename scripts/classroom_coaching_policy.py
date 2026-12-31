"""Pinned same-edition upgrade for the Python coaching portal and instructor API.

This module ships as upgrade_web.py next to the frozen deployment engine. Both
the full installation manifest and the runtime extracted from its wheel must
match. Neither the stored course data nor its schema participates in these pins.
"""
import json
from pathlib import Path
import zipfile
import zlib

TRANSITION = "coaching-r10.49.31-r10.49.32"
RELEASES = {
    "c9e2775703a7f15041955675c0263d3229fd8a6844ce89f7767a29ebcfed36e7": ("standard", 31),
    "8b208d1db4390477439688996135324c1161463dff97d17f0684bde8018d6d75": ("google", 31),
    "16c9f8004db87d98095a7b2092bdcb6949fd0a74c7560c4d03967ae4688f931a": ("standard", 32),
    "4302e5a2c1c408f584eb61428ffe008cdb0917262c671e5d37a984f046cafc92": ("google", 32),
}
PAYLOADS = {
    ("standard", 31): "1d24f6cd5fa4735796789388fda3dc7d7ea2a1e55400e82bab9bde32fbae4fa9",
    ("google", 31): "74e42c7c2e241ed96a4237269c40c117a05ed25d33389e9d8b880c120cb9bc91",
    ("standard", 32): "1bbbd72eb71e5044d36fd599bd1ada94edbd7eb1968d5279335065abdf3ac733",
    ("google", 32): "ad2e298dc4a4d2306aff34b8ba8a673c861fbbd0c1a4e1e88f6792a448a370c8",
}
COACHING = {
    "standard": "40285f928d02b6c24572b6e6d729290734903171d36cf5c8759a3e4a9326a2ab",
    "google": "563e7ab99547f68d9a57d9320a06da6ade25074a849f60af1298ac585d29d5da",
}


def _unique(pairs):
    values = dict(pairs)
    if len(values) != len(pairs):
        raise ValueError("설치 목록에 중복된 파일이 있습니다.")
    return values


def _review(source: Path):
    import upgrade_compatibility as core

    root = source.resolve(strict=True)
    if root != source.absolute():
        raise ValueError("설치 원본의 실제 경로를 지정하세요.")
    manifest = core._file(root, ".autograde-source-manifest.json")
    files = json.loads(manifest.read_bytes(), object_pairs_hook=_unique)
    fingerprint = core._fingerprint(files)
    if fingerprint not in RELEASES:
        raise ValueError("검증한 R10.49.31 또는 R10.49.32의 설치 목록을 확인하세요.")
    release = RELEASES[fingerprint]
    for name, expected in files.items():
        path = core._file(root, name)
        if core._sha(path.read_bytes()) != expected:
            raise ValueError("설치 목록과 실제 파일이 다릅니다. 원본 파일을 확인하세요.")
    payload = core._inspect(root)
    digest = core._fingerprint(payload)
    if core._GUIDANCE_SCHEMA not in payload or digest != PAYLOADS[release]:
        raise ValueError("서버 패키지와 설치 기록이 다릅니다.")
    return release, fingerprint, digest


def check_compatibility(current_source: Path, candidate_source: Path, operation="upgrade"):
    import upgrade_compatibility as core

    if operation not in ("upgrade-plan", "upgrade"):
        raise ValueError("이전 버전 복귀 불가 · 완료된 전환은 자동으로 되돌릴 수 없습니다.")
    try:
        (before, start), previous, old = _review(current_source)
        (edition, end), target, new = _review(candidate_source)
    except (OSError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error, json.JSONDecodeError,
            UnicodeError) as exc:
        raise ValueError("설치 원본과 서버 패키지를 확인하세요.") from exc
    if before != edition or start not in (31, 32) or end != 32:
        raise ValueError("R10.49.31에서 같은 판의 R10.49.32로만 전환할 수 있습니다.")
    result = dict(core._FORMATS, platform_schema=28, source_platform_schema=28, edition=edition,
                  storage_sha256=old, migration_required=False, rollback_supported=False)
    if start != end:
        result.update(reviewed_transition=TRANSITION, target_sha256=new,
                      source_manifest_sha256=previous, target_manifest_sha256=target)
    return result
