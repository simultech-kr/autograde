"""Embedded in the external .50 ↔ .51 tool, apart from both installations."""
import json
import zipfile
import zlib

import upgrade_compatibility as core
import upgrade_tree as tree

# Generated from the separately reviewed release list at packaging time.
TRANSITION = ""
REVERSE = ""
RELEASES = {}
PAYLOADS = {}
EXAMPLES = {}
# The maintenance subprocess owns this module. Use pair keys so a previous
# edition's extras are not accepted for a new archive.
tree._EXAMPLES.update(EXAMPLES)


def _review(path, *, installed):
    root = path.resolve(strict=True)
    if root != path.absolute():
        raise ValueError("설치 원본의 실제 경로를 지정하세요.")
    files = json.loads(core._file(root, tree._MANIFEST).read_bytes(), object_pairs_hook=tree._unique)
    manifest = core._fingerprint(files)
    pair = RELEASES.get(manifest)
    if not pair:
        raise ValueError("검증된 R10.49.50 또는 R10.49.51 설치본이 필요합니다.")
    tree._check_tree(core, root, files, pair, installed)
    payload = core._inspect(root)
    digest = core._fingerprint(payload)
    if digest != PAYLOADS[pair] or core._GUIDANCE_SCHEMA not in payload:
        raise ValueError("서버 패키지와 설치 기록이 다릅니다.")
    return pair, manifest, digest


def check_compatibility(current_source, candidate_source, operation="upgrade"):
    reverse = operation in ("rollback", "rollback-plan")
    if not reverse and operation not in ("upgrade", "upgrade-plan"):
        raise ValueError("허용되지 않은 전환 작업입니다.")
    try:
        (before, start), original, old = _review(current_source, installed=True)
        (edition, end), target, new = _review(candidate_source, installed=reverse)
    except (OSError, RuntimeError, zipfile.BadZipFile, EOFError, zlib.error, json.JSONDecodeError,
            UnicodeError) as exc:
        raise ValueError("설치 원본과 서버 패키지를 확인하세요.") from exc
    allowed = {(51, 50)} if reverse else {(50, 51), (51, 51)}
    if before != edition or (start, end) not in allowed:
        raise ValueError("같은 판에서 R10.49.50을 .51로 갱신하거나 직전 .50으로 복귀할 수 있습니다.")
    info = dict(core._FORMATS, platform_schema=28, source_platform_schema=28, edition=edition,
                storage_sha256=old, migration_required=False)
    if start != end:
        info.update(reviewed_transition=REVERSE if reverse else TRANSITION, target_sha256=new,
                    source_manifest_sha256=original, target_manifest_sha256=target,
                    rollback_supported=not reverse, proxy_policy="manual-review-required")
    return info
