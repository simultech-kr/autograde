"""Reconcile the two archived source lists with the four reviewed readiness changes."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import re
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
if __name__ == "__main__":
    sys.path[:0] = [str(HERE), str(ROOT)]

import check_gradebook_release as release
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _cli_path, _read, _require

ASSETS = ROOT / "docs/testing/assets"
ARCHIVED = {
    "grade175": "1bb0afdd7c631f83de922db108b6d26477edfd9376693a503d8b81182084211e",
    "grade176": "9f3cbf114961bfc0ab02340af10412e797ec268061ba46998c60a39041e2287d",
}
CHANGED = {f"src/autograde/{name}.py" for name in (
    "operations", "operations_readiness", "instructor_course_start", "instructor_browser")}
ERROR = "기존 설치판의 보존 기록과 수업 준비 점검 변경분을 확인하세요."


def _manifest(path, pin=None):
    raw = _read(path, 2 << 20)
    _require(pin is None or sha256(raw).hexdigest() == pin, ERROR)
    result = {}
    for line in raw.decode("utf-8").splitlines():
        match = re.fullmatch(r"([0-9a-f]{64})  (.+)", line)
        _require(match and match[2] not in result, ERROR)
        result[match[2]] = match[1]
    return result


def _media_inputs(media):
    verified = release.check(media)
    raw = _read(release.location(media) / "source/inputs.json", 2 << 20)
    inputs = json.loads(raw, object_pairs_hook=_unique)["inputs"]
    digest = sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    _require(verified["passed"] is True and digest == verified["inputs_sha256"] == release.PROFILE.inputs_sha256
             and CHANGED <= inputs["installation"].keys(), ERROR)
    return {**inputs["installation"], **inputs["build"]}


def check(media=None):
    latest = ASSETS / "grade178"
    current = _manifest(latest / "source.sha256", _manifest(latest / "SHA256SUMS")["source.sha256"])
    _require(CHANGED <= current.keys(), ERROR)
    originals = _media_inputs(media) if media is not None else {}
    archived, counts = {}, {}
    for name, pin in ARCHIVED.items():
        table = _manifest(ASSETS / name / "source.sha256", pin)
        _require(CHANGED <= table.keys() and originals.items() <= table.items(), ERROR)
        _require(all(archived[k] == table[k] for k in archived.keys() & table.keys()), ERROR)
        counts[name] = len(table)
        archived.update(table)
    # Read only paths from independently pinned historical manifests. No exclusion glob.
    for name, old in archived.items():
        expected = current[name] if name in CHANGED else old
        _require((expected != old) == (name in CHANGED), ERROR)
        _require(sha256(_read(ROOT / name, 8 << 20)).hexdigest() == expected, ERROR)
    return dict(passed=True, release=release.PROFILE.revision, archived_manifests=counts,
                unchanged_files=len(archived) - len(CHANGED), current_grade178_files=sorted(CHANGED),
                originals="verified_media" if originals else "archived_manifests_only",
                media_checked=media is not None, media_inputs=len(originals), production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path)
    if not (__debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated
            and sys.flags.no_site and sys.dont_write_bytecode):
        cli.error("Python 3.12 -ISB로 실행하세요.")
    try:
        print(json.dumps(check(cli.parse_args().media), sort_keys=True, indent=2))
    except (OSError, ValueError, TypeError, KeyError, RuntimeError):
        cli.error(ERROR)
