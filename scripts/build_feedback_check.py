"""Build an independent, release-bound feedback rehearsal without changing Web-Class."""
import argparse
import ast
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import tempfile
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
RUNNER = "check-python-institution.pyz"
TEST = "tests/isolated/test_python_batch_capacity.py"
HELPERS = "tests/isolated/test_institution_outage.py"
RELEASES = {"R10.49.15": "BATCH", "R10.49.16": "FOLLOWUP", "R10.49.17": "GUIDED",
            "R10.49.18": "MAINTENANCE", "R10.49.19": "WEB_VENDOR", "R10.49.20": "LEARNER"}
LEGACY_CHECKER = "c97066f81ae0094448a50e3f83422975672d6b8bd0222d0af0de73f52e5e8ed2"
SAVE_CHECKER = "e09d49a1be340be882b8d545511508dbb435dbd553bbbb0d3f275713c90e3ca2"
INSTALL_STAGES = {
    "install": "새 설치가 완료되지 않았습니다. 설치 도구와 Python·웹 패키지, 임시 공간을 확인하세요.",
    "install_timeout": "새 설치가 900초를 넘겼습니다. 시험 장비의 빌드 자원과 임시 공간을 확인하세요.",
    "repeat_install": "반복 설치에서 기존 설치를 확인하지 못했습니다. 원본 파일과 설치 설정을 확인하세요.",
    "repeat_install_timeout": "반복 설치가 120초를 넘겼습니다. 기존 설치 확인 단계의 지연을 점검하세요.",
    "startup": "설치와 반복 확인을 마쳤습니다. 임시 수업 서버와 프록시의 시작 상태를 확인하세요.",
}


def _feedback_install(suite, run, stage):
    """Bundled into the maintenance trial. No paths or subprocess output enter stage markers."""
    import subprocess

    def checked(action, seconds):
        step = {900: "install", 120: "repeat_install"}[seconds]
        stage(step)
        try:
            return run(action, seconds)
        except subprocess.TimeoutExpired:
            stage(step + "_timeout")
            raise

    suite._verify_install_pair(checked)
    stage("startup")


def _install_checks(entry, test, read):
    """Derive the opt-in .20 maintenance tool from the exact previously issued sources."""
    if (sha256(entry).hexdigest() != "f20517918f74693a03f402b4a8098cd3d8ae49b61c876798e4dd9f78ffc3b926"
            or sha256(test).hexdigest() != "0fae0f71ca29f276c65215389b9423e19547a740195f67e6ce760871fe2f48ef"):
        raise ValueError("Unreviewed feedback checker sources")
    module = read("scripts/build_feedback_check.py").decode()
    probe, = (ast.get_source_segment(module, node) for node in ast.parse(module).body
              if isinstance(node, ast.FunctionDef) and node.name == "_feedback_install")
    marker = b"    HELP.update(STAGES)"
    entry = entry.replace(marker, b"    STAGES.update(" + repr(INSTALL_STAGES).encode() + b")\n" + marker)
    # Keep the timeouts for start, probe and stop unchanged. Only the pinned
    # installation suite sets the limits and checks both installation replies.
    test = (test.replace(b"def run(action):", b"def run(action, timeout=550):")
            .replace(b"env=env, timeout=550)", b"env=env, timeout=timeout)")
            .replace(b'assert run("install")["status"] == "installed"', b"_feedback_install(suite, run, _stage)"))
    test += b"\n\n" + probe.encode() + b"\n"
    compile(test, TEST, "exec", dont_inherit=True)
    return entry, test


def _legacy_runner(path, pack):
    """Reconstruct the exact .15–.19 checker without shipping a second copy.

    These are half-open, one-based line ranges in the pinned .20 QA sources.
    Both input and result are checked, including every unaffected ZIP member.
    """
    if sha256(path.read_bytes()).hexdigest() != SAVE_CHECKER:
        raise ValueError("Unknown source for the historical feedback checker")
    with ZipFile(path) as archive:
        files = {name: archive.read(name) for name in archive.namelist()}
    edits = {
        "__main__.py": [
            (858, 862, ""),
            (847, 852, '        if class_size is not None and exc.stdout:\n'
                       '            stage = _active_class_stage(exc.stdout.decode(errors="replace").splitlines(), web=web)\n'),
            (153, 165, ""),
            (108, 110, ""),
        ],
        "tests/isolated/test_python_institution_install.py": [
            (2240, 2241, '        assert run("install", 450)["status"] == "installed"\n'
                         '        assert run("install")["status"] == "already-installed"\n'),
            (2149, 2161, ""),
            (680, 683, '        expected = ("604cec930bd1f655054854e5257c59e5aa322160353200713f845f1bb7c006ef"\n'),
        ],
    }
    for name, changes in edits.items():
        lines = files[name].splitlines(keepends=True)
        for start, end, old in changes:
            lines[start-1:end-1] = [old.encode()]
        files[name] = b"".join(lines)
    previous = pack(files)
    if sha256(previous).hexdigest() != LEGACY_CHECKER:
        raise ValueError("Historical feedback checker does not match its release")
    path.write_bytes(previous)
    return LEGACY_CHECKER


def _entry(source, release):
    if release == "R10.49.20":
        source = source.replace(LEGACY_CHECKER.encode(), SAVE_CHECKER.encode())
    # Previously issued tools have the old selector in their byte receipts.
    # Keep that text only for those exact builds. All newer kits require
    # retry, score-comparison and private-access evidence by default.
    if release in {"R10.49.15", "R10.49.16", "R10.49.17"}:
        source = source.replace(b'FOLLOWUP = RELEASE != "R10.49.15"',
                                b'FOLLOWUP = RELEASE in {"R10.49.16", "R10.49.17"}')
    return source


def build(output, *, release="R10.49.15", install_checks=False):
    if release not in RELEASES:
        raise ValueError("Unsupported feedback release")
    if install_checks and release != "R10.49.20":
        raise ValueError("The installation checks require R10.49.20")
    qa = runpy.run_path(str(ROOT / "scripts/build_python_acceptance.py"))
    read = lambda name: qa["_source"](ROOT, name)
    output = Path(output).absolute()
    if output.suffix != ".pyz" or os.path.lexists(output) or output.parent.resolve() != output.parent:
        raise ValueError("Use a new .pyz file in a regular folder")
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        stage = Path(scratch)
        checker = qa["build"](stage / RUNNER, issued_4920=True)["sha256"]
        if release != "R10.49.20":
            checker = _legacy_runner(stage / RUNNER, qa["_archive"])
        entry, test = read("scripts/feedback_check.py"), read(TEST)
        if install_checks:
            entry, test = _install_checks(entry, test, read)
        entry = _entry(entry, release)
        if checker != qa["_literal"](entry, "QA_CHECKER"):
            raise ValueError("The independent acceptance runner has changed")
        # The installed trial imports two pure helpers. Do not ship outage
        # scenarios or interruption code in the faculty feedback checker.
        module = read(HELPERS).decode()
        helpers = [ast.get_source_segment(module, node) for node in ast.parse(module).body
                   if isinstance(node, ast.FunctionDef) and node.name in ("_loopback", "_check")]
        if len(helpers) != 2:
            raise ValueError("Check the disposable proxy and readiness helpers")
        # Use the very same local-only path validation inside the disposable
        # installation, including when pip receives an encoded file URI.
        module = entry.decode()
        wheelhouse, = (ast.get_source_segment(module, node) for node in ast.parse(module).body
                       if isinstance(node, ast.FunctionDef) and node.name == "_wheelhouse")
        offline = "import os\nfrom pathlib import Path\nfrom urllib.parse import unquote, urlsplit\n\n"
        files = {RUNNER: (stage / RUNNER).read_bytes(), TEST: test,
                 "scripts/feedback_check.py": (offline + wheelhouse + "\n").encode(),
                 HELPERS: ("import re\n\n" + "\n\n".join(helpers) + "\n").encode()}
        kits = qa["_literal"](read("scripts/prepare_python_feedback_update.py"), RELEASES[release])
        if (set(kits) != {"standard", "google"} or len(set(kits.values())) != 2 or
                not all(re.fullmatch(r"[0-9a-f]{64}", pin) for pin in kits.values())):
            raise ValueError("Expected two reviewed institutional archives for " + release)
        pins = dict(release=release, kits=kits,
                    images=qa["_literal"](read("scripts/classroom_trial.py"), "IMAGES"),
                    members={key: sha256(data).hexdigest() for key, data in files.items()})
        if entry.count(b"PINS = {}") != 1:
            raise ValueError("Check feedback entry point")
        files["__main__.py"] = entry.replace(b"PINS = {}", b"PINS = " + json.dumps(pins, sort_keys=True).encode())
        compile(files["__main__.py"], "__main__.py", "exec")
        data = qa["_archive"](files)
        tmp = stage / "feedback.pyz"
        tmp.write_bytes(data)
        tmp.chmod(0o600)
        policy = runpy.run_path(str(tmp))
        if policy["RELEASE"] != release or policy["FOLLOWUP"] is not (release != "R10.49.15"):
            raise ValueError("Incorrect feedback checker release")
        os.link(tmp, output)
    return dict(archive=str(output), sha256=sha256(data).hexdigest(), runner_sha256=checker,
                release=release, schema=policy["SCHEMA"], metrics=policy["COUNTS"], help=policy["HELP"],
                test_sha256=pins["members"][TEST], kits=pins["kits"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--release", choices=RELEASES, default="R10.49.15")
    parser.add_argument("--install-checks", action="store_true",
                        help="R10.49.20 전용 신규 설치와 반복 설치 점검을 추가합니다.")
    args = parser.parse_args()
    if args.install_checks and args.release != "R10.49.20":
        parser.error("--install-checks requires --release R10.49.20")
    print(json.dumps(build(args.output, release=args.release, install_checks=args.install_checks),
                     sort_keys=True, ensure_ascii=False))
