"""Assemble or verify the offline new-installation inspector for two portal releases."""
import argparse
import ast
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_readiness_site as current, check_gradebook_site as previous
from scripts.qa_files import _cli_path, _read, _require

FOLDER = "Autograde-Portal-Install-Check-" + current.VERSION
COMMAND = "Install-Check.pyz"
ERROR = "신규 설치 점검 도구의 입력 지문과 출력 경로를 확인하세요."
PINS = {
    "scripts/deploy/deploy.py": "544214552d9d3ee8c468730e228215f75a46df3393f9fdcb8440668c0f6d8074",
    "scripts/deploy/deployment_config.py": "801a0b58fb92c2d85f08e2d42a59c4d3d180d07e0dc45ef8e89237b10e0c15ab",
    "scripts/deploy/installation_profile.py": "e338e5c9805fe66372e64114616c55d63ef131c9d9543eebba82d539cd05b058",
    "scripts/check_gradebook_site.py": current.TEMPLATES["check_gradebook_site.py"],
}


def _script(name):
    raw = _read(ROOT / name, 256 << 10)
    if name in PINS:
        _require(sha256(raw).hexdigest() == PINS[name], ERROR)
    return raw


def _policy():
    # Reuse only the read-only service renderer and build tree rules from
    # the reviewed installer. Never import deploy.py from a site or run it.
    text = _script("scripts/deploy/deploy.py").decode()
    allowed = {"_service_config", "_check_build_tree"}
    pieces = {node.name: ast.get_source_segment(text, node) for node in ast.parse(text).body
              if isinstance(node, ast.FunctionDef) and node.name in allowed}
    _require(pieces.keys() == allowed, ERROR)
    releases = {previous.RELEASE: previous.MANIFESTS, current.VERSION: current.MANIFESTS}
    header = ("import os, plistlib, re, stat, sys\nfrom pathlib import Path\n"
              "from scripts.deploy.deployment_config import ASGI_STOP_TIMEOUT\n"
              f"RELEASES = {json.dumps(releases, sort_keys=True)}\n")
    return (header + "\n\n".join(pieces.values()) + "\n").encode()


def files():
    modules = {name: _script(name) for name in PINS if name != "scripts/deploy/deploy.py"}
    for name in ("install_diagnosis", "portal_failure"):
        path = f"scripts/portal_installer/{name}.py"
        modules[path] = _script(path)
    for name in ("scripts", "scripts/deploy", "scripts/portal_installer"):
        modules[name + "/__init__.py"] = b""
    modules["_policy.py"] = _policy()
    modules["__main__.py"] = _script("scripts/portal_installer/portal_inspect.py")
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, raw in sorted(modules.items()):
            compile(raw, name, "exec")
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            archive.writestr(info, raw)
    result = {COMMAND: stream.getvalue(),
              "START-HERE.md": _read(ROOT / "docs/operations/portal-install-help.md", 32 << 10)}
    result["SHA256SUMS"] = "".join(f"{sha256(body).hexdigest()}  {name}\n"
                                  for name, body in sorted(result.items())).encode()
    return result


def build(folder, *, check=False):
    # Use the same deterministic outer ZIP and no-overwrite verification as the site kit.
    package = current._packager()
    payloads = files()
    package.FOLDER, package.COMMAND, package.ERROR = FOLDER, COMMAND, ERROR
    package.PIN = sha256(payloads[COMMAND]).hexdigest()
    package.files = lambda: payloads
    return package.build(folder, check=check)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(args.output, check=args.check), sort_keys=True, indent=2))
    except (OSError, ValueError, KeyError):
        parser.error(ERROR)
