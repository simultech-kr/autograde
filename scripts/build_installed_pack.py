"""Build the standalone post-installation inventory tool for the operations-history release."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_history_site as site
from scripts.build_portal_health import archive
from scripts.institution_receiving.receive import _publish, _write
from scripts.qa_files import _cli_path, _read, _require

ASSETS = ROOT / "scripts/installed_pack"
FOLDER = "Autograde-Installed-Pack-" + site.VERSION
COMMAND = "Installed-Pack.pyz"
BASELINE = "503752db283718f6dc8a32492b7087f111e06d6286e0c8f95c999f77a951b8b8"
PRIOR = {
    "python_env": "64e077c38d28aaea3b21bb115f5cf21b6fabc0daab9c7567a032e8a25cac6b54",
    "web": "1d6927bf511b865384fd0ebe0ccfa03e88926a220529345dbd1db3a51e77f583",
    "report": "28a76d23b68e8306bfeb8003525ea1ce16287457b23767b79920cc642dfd72de",
    "kit": "a9b189af5d81c4487e0ae59a3adf0c8b1a4fb38163a6baff19886d750ebd57eb",
}
ERROR = "설치 패키지 대조 도구용 원본, 출력 위치 및 기존 파일을 확인하세요."
ENTRY = """import sys
try:
    import current_site, selections
    from scripts.installed_pack.cli import main
except ImportError:
    print("설치 서버의 Python 3.12 전체 패키지와 표준 라이브러리를 확인하세요.", file=sys.stderr)
    raise SystemExit(2)
raise SystemExit(main(current_site, selections.PROFILES))
""".encode()


def catalogue():
    raw = _read(ASSETS / "catalogue.json", 48 << 10)
    _require(sha256(raw).hexdigest() == "c3621fe4209cefef6527d0b9e3565a37dda53b9e16165d5eda303936b1b4ca31", ERROR)
    return raw


def page():
    text = _read(ASSETS / "view.html", 32 << 10).decode().replace("\r\n", "\n")
    for filename, key in (("view.css", "STYLE"), ("view.js", "SCRIPT")):
        body = _read(ASSETS / filename, 96 << 10).decode().replace("\r\n", "\n")
        if key == "SCRIPT":
            _require(body.count("@CATALOGUE@") == 1, ERROR)
            body = body.replace("@CATALOGUE@", catalogue().decode().strip())
        digest = b64encode(sha256(body.encode()).digest()).decode("ascii")
        for marker, value in (("@" + key + "@", body), ("@" + key + "_HASH@", digest)):
            _require(text.count(marker) == 1, ERROR)
            text = text.replace(marker, value)
    return text.encode()


def application(media, *, recompute=False):
    from scripts.installed_pack import sources

    raw = _read(ASSETS / "baseline.json", 32 << 10)
    _require(sha256(raw).hexdigest() == BASELINE, ERROR)
    if recompute:
        _require(sources.compute(media) == raw and sources.catalogue(media) == catalogue(), ERROR)
    profiles = sources.select(media, json.loads(raw))
    # The reference data consists only of pinned identifiers, booleans and digests.
    selection = json.dumps(profiles, sort_keys=True, separators=(",", ":"))
    parts = {"__main__.py": ENTRY, "scripts/__init__.py": b"", "scripts/installation_review/__init__.py": b"",
             "scripts/installed_pack/__init__.py": b"", "current_site.py": site._command(),
             "selections.py": ("import json\nPROFILES = json.loads(" + repr(selection) + ")\n").encode()}
    for name, digest in PRIOR.items():
        path = "scripts/installation_review/" + name + ".py"
        body = _read(ROOT / path, 64 << 10)
        _require(sha256(body).hexdigest() == digest, ERROR)
        parts[path] = body
    for name in ("cli.py", "npm_tree.py", "wheels.py"):
        parts["scripts/installed_pack/" + name] = _read(ASSETS / name, 64 << 10)
    for name, body in parts.items():
        compile(body, name, "exec")
    return archive(parts)


def files(media, *, recompute=False):
    parts = {"START.html": page(), COMMAND: application(media, recompute=recompute)}
    parts["SHA256SUMS"] = "".join(f"{sha256(raw).hexdigest()}  {name}\n"
                                  for name, raw in sorted(parts.items())).encode()
    return parts


def _folder(folder, parts):
    _require(folder.resolve(strict=True) == folder and set(os.listdir(folder)) == parts.keys()
             and all(_read(folder / name, len(raw)) == raw for name, raw in parts.items()), ERROR)


def build(media, folder, *, check=False, recompute=False):
    _require(folder.name == FOLDER and folder.is_absolute() and folder.parent.resolve(strict=True) == folder.parent,
             ERROR)
    dest = folder.with_suffix(".zip")
    data = files(media, recompute=recompute)
    bundle = archive({FOLDER + "/" + name: raw for name, raw in data.items()})
    if not check:
        _require(not os.path.lexists(dest), ERROR)
        with TemporaryDirectory(prefix=".pack-", dir=folder.parent) as tmp:
            stage = Path(tmp)
            if not os.path.lexists(folder):
                (stage / FOLDER).mkdir(mode=0o700)
                for name, raw in data.items():
                    _write(stage / FOLDER / name, raw)
                _folder(stage / FOLDER, data)
                _publish(stage / FOLDER, folder)
            _folder(folder, data)
            _write(stage / dest.name, bundle)
            _require(_read(stage / dest.name, len(bundle)) == bundle, ERROR)
            _publish(stage / dest.name, dest)
    _folder(folder, data)
    _require(_read(dest, len(bundle)) == bundle, ERROR)
    return dict(verified=True, release=site.VERSION, baseline_sha256=BASELINE, production_approved=False,
                zip_sha256=sha256(bundle).hexdigest(), zip_bytes=len(bundle),
                entries={name: sha256(body).hexdigest() for name, body in data.items()})


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=_cli_path, required=True)
    parser.add_argument("--media", type=_cli_path, required=True)
    parser.add_argument("--check", action="store_true")
    parser.add_argument("--recompute", action="store_true", help="Verify all six offline dependency bundles again.")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        result = build(args.media, args.output, check=args.check, recompute=args.recompute)
    except (ValueError, OSError):
        parser.error(ERROR)
    print(json.dumps(result, sort_keys=True, indent=2))
