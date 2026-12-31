"""Optional features for new installations using the frozen v1 deployment renderer.

The renderer is also embedded byte-for-byte in historical offline setup tools.
Those tools must neither gain new options nor produce different archives.
"""
from __future__ import annotations

import json
from pathlib import Path

if __package__:
    from . import deployment_config as base
else:
    import deployment_config as base


RUNTIME_DIRECTORIES = base.RUNTIME_DIRECTORIES
DeploymentConfigError = base.DeploymentConfigError
RUBRIC = "instructor_rubric_web_enabled"


def validate_profile(raw):
    if not isinstance(raw, dict) or RUBRIC not in raw:
        return base.validate_profile(raw)
    fields = dict(raw)
    enabled = fields.pop(RUBRIC)
    if type(enabled) is not bool:
        raise DeploymentConfigError(f"{RUBRIC} must be a JSON boolean")
    return {**base.validate_profile(fields), RUBRIC: enabled}


def load_profile(path):
    path = Path(path)
    if path.is_symlink() or not path.is_file() or path.stat().st_size > base.MAX_PROFILE_BYTES:
        raise DeploymentConfigError("profile must be a regular UTF-8 JSON file up to 64 KiB")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=base._pairs,
                         parse_constant=base._constant)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as exc:
        raise DeploymentConfigError("profile must be valid UTF-8 JSON") from exc
    return validate_profile(raw)


def render_installation(profile, source_dir, install_dir):
    fields = validate_profile(profile)
    enabled = fields.pop(RUBRIC, False)
    files = base.render_installation(fields, source_dir, install_dir)
    if enabled:
        files["pilot.csv"] += f"{RUBRIC},true\n"
    return files
