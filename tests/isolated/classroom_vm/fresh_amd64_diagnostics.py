"""Redacted setup failure classifications for the offline .62 VM only."""
import json
from pathlib import Path


def classify_setup(stdout):
    """Return only constants. Even a valid setup check may quote private input."""
    try:
        result = json.loads(stdout)
    except (ValueError, TypeError, RecursionError):
        return []
    if not isinstance(result, dict) or result.get("ok") is not False or not isinstance(result.get("checks"), list):
        return []
    codes = ("profile", "proxy", "binaries", "docker", "prepare", "preflight", "install", "inspect")
    prefixes = (("웹 빌드에 실패했습니다.", "web-build"), ("점검 시간이 초과됐습니다.", "timeout"),
                ("Node.js 24.15", "node-version"), ("Python 3.12", "python"),
                ("로컬 채점 이미지", "image"), ("로컬 Linux Docker", "engine"),
                ("설치가 중단됐습니다.", "install"), ("경로와 접근 권한", "paths"))
    errors = []
    for row in result["checks"][:32]:
        if not isinstance(row, dict) or row.get("status") != "error":
            continue
        stage = next((code for code in codes if row.get("code") == code), "other")
        msg = row.get("message")
        hint = next((tag for prefix, tag in prefixes if isinstance(msg, str) and msg.startswith(prefix)), "other")
        errors.append([stage, hint])
    return errors


def build_state(root, vmstat=Path("/proc/vmstat")):
    """Report only the current guest's OOM counter and known Next build stages."""
    kills = None
    try:
        for line in vmstat.read_text(encoding="ascii").splitlines():
            if line.startswith("oom_kill ") and line[9:].isdecimal():
                kills = int(line[9:])
    except (ValueError, OSError):
        pass
    stages = ("start", "compile", "compile-server", "webpack-compile-edge-server",
              "webpack-compile-client", "type-checking", "static-generation")
    stage = None
    path = root / "source/web/.next/diagnostics/build-diagnostics.json"
    try:
        if path.resolve(strict=True) == path and path.is_file() and path.stat().st_size <= 16384:
            doc = json.loads(path.read_bytes())
            if isinstance(doc, dict):
                stage = next((s for s in stages if doc.get("buildStage") == s), "other")
    except (OSError, ValueError, RecursionError, RuntimeError):
        pass
    return dict(oom_kill=kills, next_build_stage=stage)
