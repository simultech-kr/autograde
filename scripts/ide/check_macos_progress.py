"""Recheck the retained Mac 0.5.42 and VS Code preview without launching or extracting either."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from zipfile import BadZipFile, ZipFile

ROOT = Path(__file__).resolve().parents[2]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.delivery_signature.verify import _regular, _require, _unique
from scripts.ide.package_macos_seat import PROGRESS_VERSION, TOOLS, ZIP, _digest, _report, verify_pair
from scripts.ide.seat_receipts import match, verify_captures
from scripts.portal_update.progress_release import COMMITS, INSTALLERS
from scripts.qa_files import _cli_path, _read


EVIDENCE = ROOT / "docs/testing/assets/seat110"
MAC = "Autograde-IDE-Mac-0.5.42-49a917e7"
PREVIEW = "Autograde-VSCode-0.5.42-3caecae7"
VSIX = "autograde-vscode-0.5.42-local-preview.vsix"
MAC_PIN = "49a917e77c37e6f472d1b1a026b38f3033ee193527491e3e334fb43e250effdf"
VSIX_PIN = "3caecae7837dbb7debc5f076b0b8fa58a0e299b9d21115fb0fbca2fd5e148b79"
MAC_LIST = "832edc02563514cb430a87e6112bce03fd97e0eb1b98ca6f96ea2d39ccc2214f"
PREVIEW_LIST = "e33018ce193c080b1b07473b759d1167b771e625a5477abdd5ed87ce8a2c8189"
VSCODE_REPORT = "34eeecc0809cfc17587b9509861aaf757f1ce9adfcefc4044158ef44d2303f5b"
WRONG = "Mac IDE, VSIX와 두 설치 시험 기록을 확인하세요."
BUILTIN = "Autograde IDE.app/Contents/Resources/editor/app/extensions/autograde/"


def _contents(stream, prefix, *, version=PROGRESS_VERSION):
    files = {}
    manifest = None
    with ZipFile(stream) as archive:
        total = 0
        for entry in archive.infolist():
            if not entry.filename.startswith(prefix) or entry.is_dir():
                continue
            key = entry.filename[len(prefix):]
            total += entry.file_size
            _require(total <= 64 << 20 and key not in files, WRONG)
            value = archive.read(entry)
            files[key] = hashlib.sha256(value).hexdigest()
            if key == "package.json":
                manifest = json.loads(value, object_pairs_hook=_unique)
    _require("package.json" in files and type(manifest) is dict
             and manifest.get("version") == version, WRONG)
    return manifest, {k: v for k, v in files.items()
                      if k.startswith(("out/", "resources/", "media/", "node_modules/"))}


def _inspect(folder, filename, pin, checklist, extras, prefix):
    # File names come from this tool, never from the provided checksum list.
    with _regular(folder / filename) as (stream, size):
        _require(0 < size <= 2 << 30 and hashlib.file_digest(stream, "sha256").hexdigest() == pin, WRONG)
        stream.seek(0)
        content = _contents(stream, prefix)
    sums = {filename: pin}
    for name in extras:
        sums[name] = hashlib.sha256(_read(folder / name, 1 << 20)).hexdigest()
    expected = "".join(f"{value}  {name}\n" for name, value in sorted(sums.items())).encode()
    _require(_read(folder / "SHA256SUMS", 4096) == expected
             and hashlib.sha256(expected).hexdigest() == checklist, WRONG)
    return content


def _compare(builtin, preview):
    first, deployed = builtin
    other, packaged = preview
    runtime = {k: v for k, v in other.items() if k not in ("scripts", "devDependencies")}
    _require(first == runtime and deployed == packaged and len(deployed) == 245, WRONG)
    scripts = [k for k in deployed if k.startswith("out/")]
    _require(len(scripts) == 80 and all(k.endswith(".js") for k in scripts)
             and "out/submissionResultMonitor.js" in scripts, WRONG)
    return len(scripts)


def verify(media):
    folder = media / MAC
    extras = ["START.html", "mac-check/ad-hoc-demo.cdhash", *("mac-check/" + t for t in TOOLS)]
    mac = _inspect(folder, ZIP, MAC_PIN, MAC_LIST, extras, BUILTIN)
    vsix = _inspect(media / PREVIEW, VSIX, VSIX_PIN, PREVIEW_LIST, ["README.txt"], "extension/")
    count = _compare(mac, vsix)
    match(_report(EVIDENCE / "vsix.json"),
          dict(version=PROGRESS_VERSION, vsix_sha256=VSIX_PIN, passed=True, signed=False,
               published=False, scratch_removed=True, production_approved=False, tests=922, test_modules=68))
    verify_pair(EVIDENCE, MAC_PIN)
    cdhash = _read(folder / "mac-check/ad-hoc-demo.cdhash", 80)
    expected = _report(EVIDENCE / "shared/summary.json")["mac_cdhash"]
    _require(cdhash == (expected + "\n").encode(), WRONG)
    return dict(verified=True, extension=PROGRESS_VERSION, javascript=count, runtime_files=len(mac[1]),
                archive_sha256=MAC_PIN, vsix_sha256=VSIX_PIN, production_approved=False)


def vscode_record(folder):
    report = _report(folder / "summary.json")
    match(report, dict(passed=True, synthetic=True, production_approved=False,
                       platform="macos", operator_zip="standard", source_commit=COMMITS[2],
                       archive_sha256=INSTALLERS["standard", 2], extension=PROGRESS_VERSION,
                       vsix_sha256=VSIX_PIN, matched_runtime_files=245, launches=2,
                       picker_cancelled_and_resumed=True, tools_stayed_open=True,
                       fresh_claim_required=True, saved_draft_preserved=True,
                       unique_receipts=3, other_student_submissions=0,
                       dashboard_matched=True, portal_matched=True,
                       extension_removed=True, source_after_uninstall=True))
    cleanup = report.get("scratch_removed")
    if cleanup is True:
        _require("retained_empty_directories" not in report, WRONG)
    else:
        match(report, dict(scratch_removed=False, retained_empty_directories=4))
    _require(type(report.get("temporary_file_bytes")) is int and report["temporary_file_bytes"] > 0
             and type(report.get("editor")) is str and report["editor"].strip(), WRONG)
    routes = report.get("routes")
    _require(type(routes) is list and len(routes) == 1 and type(routes[0]) is dict, WRONG)
    services = ("api", "api_route", "instructor_login", "instructor_portal", "next",
                "student_bootstrap", "student_portal", "web")
    for scope in ("internal", "https"):
        checks = routes[0].get(scope)
        match(checks, dict.fromkeys(services, True))
    _require(type(report.get("scores")) is list and len(report["scores"]) == 3, WRONG)
    for index, (score, best) in enumerate(((60, None), (100, 60), (60, 100)), 1):
        row = report["scores"][index - 1]
        match(row, dict(seat="A", score=score, previous_best=best, capture=f"score-{index}.png"))
    verify_captures(folder, report)
    return report


def verify_vscode(media):
    _, files = _inspect(media / PREVIEW, VSIX, VSIX_PIN, PREVIEW_LIST, ["README.txt"], "extension/")
    archive = media / ("Autograde-Portal-Python-" + COMMITS[2][:12]) / "Autograde-Portal-standard.zip"
    _require(_digest(archive) == INSTALLERS["standard", 2] and len(files) == 245, WRONG)
    folder = EVIDENCE.parent / "seat111"
    _require(hashlib.sha256(_read(folder / "summary.json", 65536)).hexdigest() == VSCODE_REPORT, WRONG)
    report = vscode_record(folder)
    return dict(verified=True, production_approved=False, extension=PROGRESS_VERSION,
                editor=report["editor"], runtime_files=len(files), vsix_sha256=VSIX_PIN,
                submissions=report["unique_receipts"], scratch_removed=report["scratch_removed"],
                retained_empty_directories=report.get("retained_empty_directories", 0))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", required=True, type=_cli_path, help="두 시험판 폴더의 상위 경로")
    parser.add_argument("--vscode", action="store_true", help="일반 VS Code 설치 기록과 표준 서버 ZIP만 대조")
    args = parser.parse_args()
    try:
        result = verify_vscode(args.media) if args.vscode else verify(args.media)
    except (OSError, ValueError, TypeError, BadZipFile, KeyError, RuntimeError):
        parser.exit(1, WRONG + "\n")
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
