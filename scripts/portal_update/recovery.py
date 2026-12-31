"""Copied into the external switcher. The caller holds the supervisor lock."""


def verify_pending(tool, profile, log, previous, target, releases):
    """Reject a foreign journal before moving files or removing its recovery record."""
    import hashlib
    import json

    def identity(manifest):
        raw = json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
        return releases.get(hashlib.sha256(raw).hexdigest())

    before = identity(previous)
    if (not before or before[1] != 46 or identity(target) != (before[0], 47)
            or log.get("current_release") != tool.release_id(profile, previous)
            or log.get("target_release") != tool.release_id(profile, target)):
        raise ValueError("다른 전환 기록입니다. 해당 전환에 사용한 도구로 복구하세요.")
