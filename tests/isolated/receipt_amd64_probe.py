"""Log only fixed diagnostic labels from the emulated installer's parent process."""
import json
from pathlib import Path
import re
import shutil


ERRORS = {"ValueError", "RuntimeError", "OSError", "PermissionError", "FileNotFoundError", "TimeoutExpired",
          "CalledProcessError"}
CLUES = {
    "pip": b"Successfully installed",
    "pip_check": b"No broken requirements",
    "pip_missing_package": b"No matching distribution",
    "missing_module": b"ModuleNotFoundError",
    "assert": b"AssertionError",
    "offline_cache": b"ENOTCACHED",
    "permissions": b"EACCES",
    "storage": b"ENOSPC",
    "space": b"No space left",
    "memory": b"out of memory",
    "node_heap": b"heap limit",
    "node_crash": b"Segmentation fault",
    "cpu": b"Illegal instruction",
    "signal": b"SIG",
    "tls": b"CERTIFICATE_VERIFY_FAILED",
    "host": b"getaddrinfo",
    "npm": b"npm error",
    "next": b"next build",
    "swc": b"SWC",
    "typescript": b"Type error:",
    "killed": b"Killed",
    "missing": b"No such file or directory",
    "not_found": b"not found",
    "timed_out": b"timed out",
    "compile": b"Failed to compile",
    "expired": b"expired",
    "vendor": "웹 구성 요소".encode(),
    "semver": b"semver",
    "docker": b"Docker",
    "bad_venv": b"ensurepip",
    "python_import": b"ImportError",
    "npm_package": b"Cannot find module",
    "traceback": b"Traceback (most recent call last)",
    "io_error": b"Input/output error",
    "hash": b"DO NOT MATCH THE HASHES",
    "cache": b"cache",
    "unexpected": b"unexpected",
    "build_done": b"Compiled successfully",
    "bundle": b"worker exited",
}
CHECKS = (".venv/bin/python", "source/web/node_modules/next/package.json",
          "source/web/.next", "source/web/.next/BUILD_ID", "services/autograde.service")


def explain(child, root):
    """Called before assertion in the lab fixture. Do not echo any child text or path."""
    stdout, stderr = child.stdout or b"", child.stderr or b""
    result = {}
    try:
        reply = json.loads(stderr.splitlines()[-1])
        if isinstance(reply, dict):
            result = reply
    except (IndexError, ValueError):
        pass
    error = result.get("error")
    code = error if isinstance(error, str) and error in ERRORS else "unknown"
    failure = re.fullmatch(r"(npm|node|python3?(?:\.12)?|docker|git|nginx) failed \(exit (-?\d{1,3})\); check its output\.",
                           str(result.get("message", "")))
    data = stdout + b"\n" + stderr
    available = Path("/proc/meminfo")
    mem = None
    if available.is_file():
        match = re.search(rb"^MemAvailable:\s+(\d+) kB", available.read_bytes(), re.M)
        if match:
            mem = int(match.group(1)) // 1024
    return dict(error=code, child_status=child.returncode,
                component=failure[1] if failure else None, component_status=int(failure[2]) if failure else None,
                milestones=[(root / path).exists() for path in CHECKS],
                free_mib=shutil.disk_usage(root.parent).free // (1 << 20), available_mib=mem,
                indicators=[label for label, needle in CLUES.items() if needle in data])
