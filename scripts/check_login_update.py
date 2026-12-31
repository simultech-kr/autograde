"""Verify the login update media and the recorded classroom round trips, without installation."""
from argparse import ArgumentParser
from hashlib import sha256
import json
from pathlib import Path
import sys
from zipfile import BadZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_login_update as kit
from scripts import check_progress_update as prior
from scripts.check_progress_update import WHEEL, changed, checked, require
from scripts.portal_update import login_release as release
from scripts.qa_files import _cli_path

RECORDS = ROOT / "docs/testing/assets/seat114"
PRESSURE = RECORDS.parent / "seat113"
NAME, UPDATER = kit.NAME, kit.PIN
GUIDE_CHECK = "1ed86f05808b05917bb3047c338a9044f6fdc98846c0596576e7f25e16e78722"
CHECKS = {
    "standard": "5b0126db89f552aca14c9df204e0b0f80371eeec7498a4b7697a28cea85a8fa2",
    "google": "a4905e4b5a5946926865e59e749a66269a66caf9bc1de7e49416ec1aa959a469",
}
INPUTS = {
    1: prior.INPUTS[2],
    2: "e6e87ef5077043a3737201bc08a43ca5f2237004c07980583fcb8a23deba7ee2",
}
BUNDLES = {
    1: prior.BUNDLES[2],
    2: "bac76e318d393aeb26118ef53a1eb5f3a3104bb2ce6fe273409b94d02b56dc7e",
}
BUILDS = {
    1: (prior.RECORDS / "build.json", "9878cf99ca24bcf249cdc2e6192fc74dd48fddb16fc0d07e006b0729ac1742e6"),
    2: (PRESSURE / "assembling.json", "283d612a4a1f655cf11c4dc220729c2d980d140ebf7e52788a4eb5ab3a5c24b3"),
}
PRESSURE_PINS = {
    "original": "74f9cd869ce9120d4279e1ef231991e5d250396fa8ef6bde4b19607ca8271ba1",
    "standard": "2d2ebc4c364000ec5218f5fa761dd05e50af83b30e45b3ddc9d65f2a6fff4d9b",
    "google": "a2d8e037d5520806ca190ee007f2efbc8d0078c85d8a30214e0c925c6482d30d",
}
STUDENTS = 40


def directory(n):
    return prior.directory(n, release)


def check_kit(base):
    folder = base / (directory(2) + "-Update")
    expected = kit.files()
    for name in (NAME, "START.html", "SHA256SUMS"):
        checked(folder / name, sha256(expected[name]).hexdigest())
    guide = RECORDS / "guide"
    report = json.loads(checked(guide / "summary.json", GUIDE_CHECK))
    require(report["passed"] is True and report["production_approved"] is False
            and report["guide_sha256"] == sha256(expected["START.html"]).hexdigest()
            and report["updater_sha256"] == UPDATER and report["editions"] == ["standard", "google"]
            and report["external_requests"] == 0 and report["javascript_enabled"] is False
            and report["widths"] == [320, 390, 640, 641, 768, 1024, 1366]
            and report["themes"] == ["light", "dark"] and report["bash_syntax_blocks"] == 12
            and report["anchor_links"] == 14 and set(report["images"]) == {"guide-390.png", "guide-1366.png"})
    for name, pin in report["images"].items():
        checked(guide / name, pin)


def source_changes(base):
    inputs = {n: prior.source(base, n, release=release, inputs=INPUTS, bundles=BUNDLES) for n in (1, 2)}
    delta = changed(inputs[1]["installation"], inputs[2]["installation"])
    changes = json.loads(checked(PRESSURE / "changes.json",
                                 "345ad2cb6fe78105969ef5ab3dea4ccfa3d5a7b4dd8b3f6fc5cf9040b904cbf8"))
    require(inputs[1]["build"] == inputs[2]["build"]
            and changes == dict(previous=INPUTS[1], new=INPUTS[2], changed_files=sorted(delta)))
    # The source bundle includes the developer README. The installer substitutes
    # the same operator guide on both releases, so installed README bytes must match.
    modules = {name.removeprefix("src/") for name in delta if name.startswith("src/autograde/")}
    web = {name for name in delta if name.startswith("web/")}
    require(len(modules) == 11 and len(web) == 4 and delta == {"src/" + m for m in modules} | web | {"README.md"})
    return inputs, modules, web


def check_build(base, n):
    build = json.loads(checked(*BUILDS[n]))
    require(build["builds"] == 2 and build["passed"] is True and build["scratch_removed"] is True
            and build["production_approved"] is False)
    for name, pin in build["outputs"].items():
        if not name.endswith(".zip"):
            checked(base / directory(n) / name, pin)
    for edition in CHECKS:
        require(build["outputs"][f"Autograde-Portal-{edition}.zip"] == release.INSTALLERS[edition, n])


def pressure(key, wheel):
    """The earlier Google ZIP is the sole reference run, not a third candidate."""
    original = key == "original"
    edition, n = ("google", 1) if original else (key, 2)
    row = json.loads(checked(PRESSURE / f"pressure-{key}.json", PRESSURE_PINS[key]))
    require(row["edition"] == edition and row["baseline"] is original
            and row["zip_sha256"] == release.INSTALLERS[edition, n] and row["wheel_sha256"] == wheel
            and row["production_approved"] is False and row["seats"] == STUDENTS
            and all(row[f] is True for f in ("synthetic", "passed", "scratch_removed")))
    metrics = row["measurements"]
    require(metrics["normal"]["outcomes"] == {"200 ok": STUDENTS})
    if original:
        require(metrics["slots_full"]["outcomes"] == {"503 invalid_request": 5}
                and metrics["failures_charged"] == 5 and metrics["first_after_release"] == 429
                and metrics["minimum_350ms_per_password"]["outcomes"] == {"200 ok": 32, "503 invalid_request": 8})
    else:
        require(metrics["slots_full"]["outcomes"] == {"503 student_auth_busy": 5}
                and metrics["slots_full"]["retry_after_sent"] == 5
                and metrics["failures_charged"] == 0 and metrics["first_after_release"] == 200
                and metrics["minimum_350ms_per_password"]["outcomes"] == {"200 ok": STUDENTS}
                and metrics["login_counts"] == dict(succeeded=81, rejected=0, limited=0, auth_busy=5,
                                                    service_busy=0, failed=0))


def proof(record, edition):
    prior.round_trip(record, edition, release=release, updater=UPDATER, students=STUDENTS)
    require(record["source_commit"] == release.COMMITS[1] and record["modified"] is False and record["cli_help"] is True
            and record["source_files"] == 459 and record["worker_count"] == 2
            and record["student_source_downloads"] == 3 * STUDENTS
            and record["cross_student_denials"] == STUDENTS
            and record["improved"] == record["regressed"] == STUDENTS // 2
            and record["login_successes"] == [STUDENTS] * 3
            and record["login_panel"] == [False, True, False]
            and record["updated_counts"] == dict(succeeded=STUDENTS, rejected=0, limited=0, auth_busy=0,
                                                  service_busy=0, failed=0))


def media(base):
    check_kit(base)
    inputs, modules, web = source_changes(base)
    wheels = {}
    for n in (1, 2):
        check_build(base, n)
    for edition in CHECKS:
        old, before = prior.installed(base, 1, edition, inputs[1], release=release, modules=modules)
        new, after = prior.installed(base, 2, edition, inputs[2], release=release, modules=modules)
        require(changed(old, new) == {"src/" + m for m in modules} | web | {WHEEL}
                and changed(before, after) == modules | {"school_autograde-0.1.0.dist-info/RECORD"})
        if edition == "google":
            pressure("original", old[WHEEL])
        pressure(edition, new[WHEEL])
        wheels[edition] = (old[WHEEL], new[WHEEL])
    return wheels, modules, web


def verify(base):
    wheels, modules, web = media(base)
    for edition, pin in CHECKS.items():
        record = json.loads(checked(RECORDS / (edition + ".json"), pin))
        require((record["wheel_sha256"], record["target_wheel_sha256"]) == wheels[edition])
        proof(record, edition)
    return dict(verified=True, read_only=True, server_installed=False, server_rebuilt=False, production_approved=False,
                editions=sorted(CHECKS), updated_server_modules=len(modules), updated_web_files=len(web), updated_docs=1,
                students_per_edition=STUDENTS, submissions_per_edition=2 * STUDENTS, login_checks_per_edition=3 * STUDENTS,
                pressure_checked=True, guide_checked=True)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    args = parser.parse_args()
    try:
        print(json.dumps(verify(args.media), sort_keys=True))
    except (OSError, ValueError, KeyError, TypeError, BadZipFile):
        parser.error("두 버전의 설치판과 원본 번들, 로그인 갱신 도구와 시험 기록을 확인하세요.")
