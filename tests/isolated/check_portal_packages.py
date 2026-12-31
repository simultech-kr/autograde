"""Build both portal editions for QA, check their shipped code, retain only two receipts."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
from scripts import build_portal_candidate as candidate
from scripts.build_python_institution import SETUPTOOLS_SHA256, SETUPTOOLS_WHEEL
from scripts.maintenance import deferred_cleanup
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _cli_path, _read, _require

FAIL = "시험 입력이나 기록이 다릅니다. 원본과 검사 경로를 확인하세요."
EDITIONS = candidate.EDITIONS


def digest(data):
    return sha256(data).hexdigest()


def fingerprint(tools, lab, expected):
    inputs = candidate.source.inspect(ROOT)[0]
    _require(inputs["inputs_sha256"] == expected, "검토한 소스 지문을 확인하세요.")
    _require(digest(_read(tools / SETUPTOOLS_WHEEL, 8 << 20)) == SETUPTOOLS_SHA256, FAIL)
    tests = [Path(__file__), Path(deferred_cleanup.__file__), Path(candidate.__file__),
             Path(candidate.source.__file__), ROOT / "scripts/portal_installer/prepare.py",
             ROOT / "scripts/maintenance/stable_run.py", ROOT / "scripts/maintenance/verified_builds.py",
             ROOT / "scripts/maintenance/qa_run.py"]
    data = dict(inputs=expected, tools=SETUPTOOLS_SHA256, python_lab=digest(_read(lab, 64 << 20)),
                checks=[digest(_read(path, 256 << 10)) for path in tests])
    return digest(candidate._json(data)), inputs["inputs"]["installation"]


def compare(files, inputs):
    """Installer intentionally rewrites two readmes for its audience."""
    err = "설치 소스 또는 Python 패키지가 검토한 소스와 다릅니다."
    modules = {}
    checked = 0
    for path, pin in inputs.items():
        if path in ("README.md", "web/README.md"):
            continue
        _require(digest(files.get("source/" + path, b"")) == pin and "source/" + path in files, err)
        checked += 1
        if path.startswith("src/autograde/") and path.endswith(".py"):
            modules[path[4:]] = pin
    wheels = [v for k, v in files.items() if k.startswith("source/release/") and k.endswith(".whl")]
    _require(len(wheels) == 1 and modules, err)
    with ZipFile(BytesIO(wheels[0])) as package:
        names = [name for name in package.namelist() if name.endswith(".py")]
        _require(sorted(names) == sorted(modules), err)
        for name, pin in modules.items():
            _require(digest(package.read(name)) == pin, err)
    return dict(source_files=checked, python_modules=len(modules), wheel_sha256=digest(wheels[0]))


def build(work, tools, lab, expected, inputs):
    folder = work / "build"
    review = candidate.build(folder, expected, tools, lab)
    _require(review["passed"] is True and review["scratch_removed"] is True
             and review["production_approved"] is False and review["inputs_sha256"] == expected, FAIL)
    packages = folder / "candidate"
    candidate.verify(packages, review["candidate_sha256"])
    portal = packages / "portal"
    release = json.loads(_read(portal / "release.json", 64 << 10))
    result = {}
    for edition in EDITIONS:
        raw = _read(portal / f"Autograde-Portal-{edition}.zip", 34 << 20)
        _require(digest(raw) == review["installers"][edition], FAIL)
        files = verified_server(BytesIO(raw), edition, release["editions"][edition]["server_sha256"])
        result[edition] = dict(compare(files, inputs), zip_sha256=digest(raw))
    candidate.verify(packages, review["candidate_sha256"])
    size = sum(p.stat().st_size for p in packages.rglob("*") if p.is_file())
    return dict(editions=result, candidate_bytes=size, source_commit=review["source_commit"],
                candidate_sha256=review["candidate_sha256"])


def validate(record, key, expected):
    _require(isinstance(record, dict) and record.get("passed") is True
             and type(record.get("candidate_bytes")) is int and record["candidate_bytes"] > 0
             and record.get("production_approved") is False and record.get("inputs_sha256") == expected
             and record.get("trial_sha256") == key and set(record.get("editions", {})) == set(EDITIONS)
             and re.fullmatch("[0-9a-f]{40}", record.get("source_commit", ""))
             and re.fullmatch("[0-9a-f]{64}", record.get("candidate_sha256", "")), FAIL)
    for entry in record["editions"].values():
        _require(all(type(entry.get(name)) is int and entry[name] > 0 for name in ("source_files", "python_modules"))
                 and all(re.fullmatch("[0-9a-f]{64}", entry.get(name, "")) for name in ("zip_sha256", "wheel_sha256")), FAIL)


def complete(output, key, expected):
    _require(output.resolve(strict=True) == output and set(os.listdir(output)) == {"summary.json", "verified.json"}, FAIL)
    raw = _read(output / "verified.json", 8192)
    proof = json.loads(raw)
    validate(proof, key, expected)
    _require("scratch_removed" not in proof and candidate._json(proof) == raw
             and candidate._json(dict(proof, scratch_removed=True)) == _read(output / "summary.json", 8192), FAIL)
    return proof


def run(output, build_tools, python_lab, expected_inputs_sha256):
    expected = expected_inputs_sha256
    _require(output.is_absolute() and output.resolve() == output and output.parent.is_dir()
             and not python_lab.resolve().is_relative_to(output) and output != ROOT
             and not ROOT.is_relative_to(output), FAIL)
    key, inputs = fingerprint(build_tools, python_lab, expected)
    built = False
    if not (output.is_dir() and set(os.listdir(output)) == {"summary.json", "verified.json"}):
        with deferred_cleanup.attempt(output, build_tools, retry_key=key) as (work, record):
            if work is not None:
                result = build(work, build_tools, python_lab, expected, inputs)
                _require(fingerprint(build_tools, python_lab, expected)[0] == key, FAIL)
                record.update(result, trial_sha256=key, inputs_sha256=expected,
                              passed=True, production_approved=False)
                built = True
            validate(record, key, expected)
    proof = complete(output, key, expected)
    return dict(proof, built_now=built, scratch_removed=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("output", "build-tools", "python-lab"):
        cli.add_argument("--" + name, type=_cli_path, required=True)
    cli.add_argument("--expected-inputs-sha256", required=True)
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and sys.platform == "darwin" and os.geteuid() == os.getuid() != 0):
        cli.error("Use Python 3.12 -ISB as an ordinary user on macOS.")
    os.umask(0o077)
    print(json.dumps(run(**vars(cli.parse_args())), sort_keys=True))
