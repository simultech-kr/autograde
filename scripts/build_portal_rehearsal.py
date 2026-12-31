"""Ship an offline rehearsal command without redistributing the dependency payloads."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.build_deadlines_update import _take
from scripts.build_readiness_update import _archive
from scripts.institution_receiving.receive import _write
from scripts.portal_update.rehearsal_inputs import catalog, TARGETS, WHEELS
from scripts.qa_files import _cli_path, _read, _require

NAME = "Autograde-Build-Check-e27cbae6b282.pyz"
PROFILES = ROOT / "docs/testing/assets/grade212/offline-profiles.json"
PROFILE_PIN = "253bfb2c139204b56dcaa44666f0e505df8b6330cecf7bea5febe65d2bf5e490"
LOCK = "47a28991cb664cea664a67544e8ae59906a212094816838ea2938ac40a55adfa"
ERROR = "연습 도구의 지원 목록과 설치 원본, 출력 경로를 확인하세요."
MAIN = """import os, sys
if not (sys.platform in ("linux","darwin") and sys.version_info[:2] == (3,12)
        and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
        and os.getuid() == os.geteuid() != 0):
    print("일반 계정으로 python3.12 -ISB와 실행 파일을 사용하세요.", file=sys.stderr)
    raise SystemExit(2)
from scripts.portal_update.rehearsal import main
from verified_catalog import INPUTS
raise SystemExit(main(INPUTS))
"""


def profiles(media):
    current = catalog(media)
    encoded = json.dumps(current, sort_keys=True, separators=(",", ":")).encode()
    _require(sha256(encoded).hexdigest() == LOCK, ERROR)
    raw = _read(PROFILES, 64 << 10)
    _require(sha256(raw).hexdigest() == PROFILE_PIN, ERROR)
    old = json.loads(raw)["profiles"]
    _require(old.keys() == current["packages"].keys(), ERROR)
    current["kits"] = {}
    for ed in WHEELS:
        for os_cpu in TARGETS:
            name = f"{ed}-{os_cpu}"
            row = old[name]
            source = current["installers"][row["installer_sha256"]]
            _require(source["edition"] == row["edition"] == ed
                     and row["release"] == source["release"] == "3d1ca87cd4ba"
                     and row["target"] == os_cpu and row["npm"] == 68 and row["python"] == WHEELS[ed], ERROR)
            current["kits"][name] = row["sha256"]
    return current


def package(media):
    inputs = profiles(media)
    text = _read(ROOT / "scripts/portal_offline.py", 64 << 10).decode()
    # Keep only the existing host checks, environment, dummy profile and build.
    # Installation, network probes and the deployment CLI are not entry points.
    common = text[:text.index("INDEX = ")] + _take(text, "CPUS")
    common += text[text.index("class Stop("):text.index("def cache_path(")]
    common += _take(text, "host environment isolated tools profile_for trial")
    publisher = _read(ROOT / "scripts/institution_receiving/receive.py", 64 << 10).decode()
    trusted = "import os, sys, ctypes\n" + _take(publisher, "_publish")
    items = {"__main__.py": MAIN.encode(), "verified_catalog.py": ("INPUTS = " + repr(inputs) + "\n").encode(),
             "scripts/portal_offline.py": common.encode(),
             "scripts/institution_receiving/receive.py": trusted.encode()}
    for stem in ("scripts", "scripts/portal_installer", "scripts/portal_update", "scripts/institution_receiving"):
        items[stem + "/__init__.py"] = b""
    for name in ("scripts/portal_installer/prepare.py", "scripts/portal_update/rehearsal.py"):
        items[name] = _read(ROOT / name, 64 << 10)
    return _archive(items, python=True)


def build(media, output, *, check=False):
    _require(output.name == NAME and output.is_absolute() and output.parent.resolve(strict=True) == output.parent,
             ERROR)
    blob = package(media)
    if not check:
        _require(not os.path.lexists(output), ERROR)
        _write(output, blob)
    _require(_read(output, 1 << 20) == blob, ERROR)
    return dict(tool=NAME, sha256=sha256(blob).hexdigest(), bytes=len(blob), installers=4,
                offline_profiles=6, production_approved=False)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    opts = parser.parse_args()
    os.umask(0o077)
    try:
        print(json.dumps(build(opts.media, opts.output, check=opts.check), sort_keys=True))
    except (OSError, TypeError, KeyError, IndexError, ValueError, RuntimeError):
        parser.error(ERROR)
