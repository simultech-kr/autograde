"""Build the self-contained Python installation acceptance runner without Git or network access."""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import re
import stat
import tempfile
import tomllib
import zipfile


ROOT = Path(__file__).resolve().parents[1]
LAUNCHER = "scripts/check_python_institution.py"
QA_FILES = (
    "scripts/demo_python_class.py",
    "tests/isolated/conftest.py",
    "tests/isolated/test_python_institution_install.py",
    "tests/isolated/test_institution_semester_upgrade.py",
    "tests/isolated/python_web_classroom.py",
    "tests/isolated/classroom_https.py",
    "tests/isolated/recovered_python_class.py",
    "tests/isolated/test_python_https_classroom.py",
    "tests/isolated/python_class_load.py",
    "tests/isolated/institution_handover.py",
    "tests/isolated/institution_case_review.py",
    "tests/isolated/institution_capacity.py",
    "tests/isolated/institution_web_capacity.py",
    "tests/isolated/institution_capacity_export.py",
)
QA_PACKAGES = ("iniconfig", "packaging", "pluggy", "pygments", "pytest")


def _source(root: Path, name: str) -> bytes:
    path = root / name
    if path.is_symlink() or path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(f"Expected a regular acceptance source without symbolic links: {name}")
    contents = path.read_bytes()
    if name.endswith(".py"):
        if not contents.strip():
            raise ValueError(f"Empty acceptance source: {name}")
        compile(contents, name, "exec", dont_inherit=True)
    return contents


def _requirements(lock: bytes) -> bytes:
    """Python 3.12 on Ubuntu/macOS needs only the five universal wheels."""
    entries = tomllib.loads(lock.decode("utf-8")).get("package", [])
    lines = []
    for name in QA_PACKAGES:
        candidates = [p for p in entries if p.get("name") == name]
        if len(candidates) != 1:
            raise ValueError(f"Expected one locked version of {name}")
        package = candidates[0]
        version = package.get("version", "")
        if (not re.fullmatch(r"\d+(?:\.\d+)+", version, re.ASCII)
                or (name == "pytest" and not version.startswith("8."))):
            raise ValueError(f"Unsupported version of {name} in uv.lock")
        wheels = [w for w in package.get("wheels", [])
                  if w.get("url", "").endswith(f"/{name}-{version}-py3-none-any.whl")]
        if len(wheels) != 1 or not re.fullmatch(r"sha256:[0-9a-f]{64}", wheels[0].get("hash", "")):
            raise ValueError(f"Expected one hash-pinned universal wheel for {name}")
        lines.append(f"{name}=={version} --hash={wheels[0]['hash']}\n")
    return "".join(lines).encode("ascii")


def _archive(files):
    # A fixed date, Unix mode, member order and no compression make the bytes
    # independent of file times, checkout location and host zlib version.
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_STORED) as archive:
        for name, contents in sorted(files.items()):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o600) << 16
            archive.writestr(info, contents)
    return buffer.getvalue()


def _literal(source, name):
    # Read reviewed constants without executing anything from the input tree.
    found = [node.value for node in ast.parse(source).body if isinstance(node, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == name for t in node.targets)]
    if len(found) != 1:
        raise ValueError(f"Expected a single {name} assignment")
    return ast.literal_eval(found[0])


_REVIEWED = "7ae078c38662417cde3c5da5fc9e14a40b7ee51e12814c59b046236c4443fb10"
_QA_4920 = "e09d49a1be340be882b8d545511508dbb435dbd553bbbb0d3f275713c90e3ca2"
_WEB_4920 = "829504ad962cd64acb64fa23ce77a667990816d3521c180251cc2860684d4076"


def _issued_browser_test(data):
    """Keep the issued CLI's unused Chrome branch byte-identical to QA3.

    The standalone CLI exercises HTTP clients and never opts in to desktop
    Chrome. Installed browser tests run the updated warning check from source.
    """
    if hashlib.sha256(data).hexdigest() != "2acf2b1d7f63fde3ac0ffd7745c92848c8fad4991de32a013781f9fe77491de8":
        return data
    original = data.replace(
        r'editor.get_by_role("alert").filter(has_text=re.compile(r"로그인 종료 시 (?:미제출 코드는|코드가) 사라집니다\."))'.encode(),
        'editor.get_by_text("로그인 종료 시 코드가 사라집니다.", exact=False)'.encode(),
    )
    if hashlib.sha256(original).hexdigest() != "f2e77ad844bc88a240ffeb179183c2f31202f729fbad323c1cc386cff842e3a6":
        raise ValueError("Failed to reproduce the issued QA3 browser helper")
    return original


def _issued_install_test(data):
    """Reproduce QA3's installer check without reverting the live startup diagnostics.

    This recipe belongs only to the signed-off runner. Leave other inputs alone
    so the enclosing archive checks still reject any unreviewed revision.
    """
    if hashlib.sha256(data).hexdigest() == "aac5abcd3bc92e993cd92efaed9f3cf3f39217846d55362b99e7014bd5fb1b04":
        # Issued QA3 opened both synthetic sections before the review field existed.
        data = data[:data.index(b"def _start_course(")] + data[data.index(b"def _results_form("):]
        data = data.replace(b"    _start_course(teacher, base, csrf)\n",
                            b'    teacher.request(base + "/status", expected=(303,), '
                            b'form=dict(csrf=csrf, confirm="yes", status="active"))\n')
        if hashlib.sha256(data).hexdigest() != "4194ecc903612c2879eee31d12ce5d05acf2a2106191df8d64c8066d917200db":
            raise ValueError("Failed to reproduce the pre-review course opening checks")
    if hashlib.sha256(data).hexdigest() == "4194ecc903612c2879eee31d12ce5d05acf2a2106191df8d64c8066d917200db":
        # Only issued QA3 used this inline checker. The new .38 runner ships
        # the complete test_python_lesson_export helper and uses live sources.
        data = data.replace(b"from test_python_lesson_export import _expected_course_shell\n", b"")
        data = data.replace(b'''    source = provider.read_bytes() if provider.is_file() else b""
    if b"_COURSE_NOTICES_SHA256" in source:
        assert shell.digest() == _expected_course_shell(source)
''', b'''    if provider.is_file() and b"_COURSE_NOTICES_SHA256" in provider.read_bytes():
        expected = ("b8ced914b07efc8f7672533703ab2596c6dbc6c4380f0822bf3fd9cb5ae6c2e0"
                    if b"_LEARNER_SAVE" in provider.read_bytes()
                    else "604cec930bd1f655054854e5257c59e5aa322160353200713f845f1bb7c006ef"
                    if b"_DRAFT_SAFEGUARDS" in provider.read_bytes()
                    else "4f9f70e9b2f552100b1aa7a7216110a61dcbe95cebb84a00f8ccb5f5a6c6fb26"
                    if b"_INDEPENDENT_EXAMPLES" in provider.read_bytes()
                    else "560c076de7dad22c810c649193175e8ae9eee8f521db68dbd55c9094868f8b3c")
        assert shell.hexdigest() == expected
''')
        if hashlib.sha256(data).hexdigest() != "968435678ffef28027b5ca6cf4bf0061c4a0508c552eb1f4929702f4b65b13b7":
            raise ValueError("Failed to recover the issued QA3 lab helper")
    if hashlib.sha256(data).hexdigest() != "968435678ffef28027b5ca6cf4bf0061c4a0508c552eb1f4929702f4b65b13b7":
        return data
    # One-based half-open ranges in descending order, as in _issued_runner.
    start = b'        try:\n            assert all(run("start")["checks"].values())\n'
    stop = b'        finally:\n            assert not run("stop")["running"]\n'
    edits = (
        (2361, 2361, stop), (2359, 2360, start),
        (2343, 2343, stop), (2276, 2277, start),
        (2240, 2241, b'''            reply = json.loads(out.decode().strip().splitlines()[-1])["result"]
            if cmd == "stop" and (source / "src/autograde/workshops/faculty/author_draft.js").is_file():
                # The supervisor can reap a stuck process after grace expires.
                # A released lock alone does not establish a clean shutdown.
                elapsed = time.monotonic() - started
                grace = runpy.run_path(str(source / "scripts/deploy/deployment_config.py"))["ASGI_PORTAL_GRACE"]
                print(f"Portal stop completed in {elapsed:.3f}s (guard deadline {grace}s)", flush=True)
                assert elapsed < grace, "Portal stop reached forced termination window; inspect before accepting"
                if b"supports_stop_report" in (source / "scripts/deploy/supervisor.py").read_bytes():
                    assert reply.get("portal_shutdown") == "clean"
                    print("Portal process acknowledged a clean exit", flush=True)
            return reply
'''),
        (2239, 2239, b"            started = time.monotonic()\n"),
        (2161, 2188, b""),
    )
    lines = data.splitlines(keepends=True)
    for first, end, replacement in edits:
        lines[first - 1:end - 1] = [replacement]
    original = b"".join(lines)
    if hashlib.sha256(original).hexdigest() != "0c8fabafc660d7b3482383e81bc7b566b0b3084c42b2291968d022fd67d06048":
        raise ValueError("Failed to reproduce the issued QA3 installation helper")
    return original


def _issued_runner(files, current):
    """Rebuild the exact issued .20 runner for archived kits and feedback tools.

    Like the .15–.19 feedback recipe, ranges are one-based and half-open.
    Check both complete archives. Never apply the recipe to unfamiliar inputs.
    """
    if hashlib.sha256(current).hexdigest() != _REVIEWED:
        raise ValueError("Unrecognized acceptance runner for the .20 archive")
    edits = {
        "__main__.py": [(89, 96, "")],
        "scripts/demo_python_class.py": [
            (149, 151, "        # HTTPS rehearsals use the count read back from the disposable installer's CSV.\n"
                       "        workers = proxy.configured_workers if proxy is not None else 2\n"
                       "        worker = SharedCourseWorker(state, services, worker_count=workers, recovery_interval_seconds=.2)\n"),
            (126, 136, ""),
            (114, 114, "        assignments = AssignmentAdminService(state, paths, course_status=courses.get_course,\n"
                       '                                             grading_runtime=runtime, runner_image=image, languages=("python",))\n'),
            (31, 32, ""),
        ],
        "tests/isolated/institution_web_capacity.py": [
            (455, 461, ""), (428, 429, ""),
            (180, 189, "        results = [job.result() for job in jobs]\n"),
            (141, 142, '    raise TimeoutError("Portal grade did not become visible within 360 seconds")\n'),
            (129, 131, ""), (108, 116, ""), (59, 80, ""),
        ],
    }
    previous = dict(files)
    for name, changes in edits.items():
        lines = files[name].splitlines(keepends=True)
        for start, end, old in changes:
            lines[start - 1:end - 1] = [old.encode()]
        previous[name] = b"".join(lines)
    data = _archive(previous)
    if hashlib.sha256(data).hexdigest() != _QA_4920:
        raise ValueError("The archived .20 runner does not match its release")
    return data


def issued_files(root):
    files = {name: _source(root, name) for name in QA_FILES}
    # The field recovery rehearsal added two interpreter options and a
    # callback. QA3 predates them. Restore only these exact reviewed revisions
    # when producing the archived tool, leaving live recovery tests untouched.
    options = "tests/isolated/conftest.py"
    recovery = "tests/isolated/recovered_python_class.py"
    if hashlib.sha256(files[options]).hexdigest() == "566ca3cbecfc139cec29d243e250c3aef90ee6431a1546ff45ea2d6749528eb6":
        original = b"".join(line for line in files[options].splitlines(keepends=True)
                            if not line.startswith(b'    parser.addoption("--recovery-'))
        if hashlib.sha256(original).hexdigest() != "e985a9f1c89695b9697e4dca567fbd48f4ac9831725c1cfea29505bce40009f2":
            raise ValueError("Failed to reproduce the issued QA3 test options")
        files[options] = original
    if hashlib.sha256(files[recovery]).hexdigest() == "ca2ddd7dd1639449458b888d477dbcef9e235af99aaa00fa372e2dba27b91887":
        original = (files[recovery].replace(b", *, inspect_admin=None", b"")
                    .replace(b"    if inspect_admin is not None:\n        inspect_admin(teacher, csrf)\n", b"")
                    .removesuffix(b"    return current\n"))
        if hashlib.sha256(original).hexdigest() != "92a6b6a354ef17b8a7add9118a0fe37fae2a98823898eaef1247bd9ac12a07a4":
            raise ValueError("Failed to reproduce the issued QA3 recovery helper")
        files[recovery] = original
    install = "tests/isolated/test_python_institution_install.py"
    files[install] = _issued_install_test(files[install])
    browser = "tests/isolated/python_web_classroom.py"
    files[browser] = _issued_browser_test(files[browser])
    files["__main__.py"] = _source(root, LAUNCHER)
    files["qa-requirements.txt"] = _requirements(_source(root, "uv.lock"))
    return files


def build(output: Path, *, root: Path = ROOT, capacity_study=False, web_rehearsal=False, issued_4920=False) -> dict:
    if web_rehearsal and capacity_study:
        raise ValueError("Choose one classroom workflow")
    output = output.absolute()
    if output.suffix != ".pyz" or os.path.lexists(output):
        raise ValueError("Specify a new .pyz file")
    if output.parent.resolve() != output.parent or root.resolve(strict=True) != root:
        raise ValueError("Use original source and output folders without symbolic links")
    files = issued_files(root)
    data = _archive(files)
    if issued_4920:
        if capacity_study:
            raise ValueError("Use the current runner for capacity studies")
        data = _issued_runner(files, data)
    requirements = hashlib.sha256(files["qa-requirements.txt"]).hexdigest()
    details = {}
    if capacity_study:
        # Embed the unmodified single-run tool so all JSON records can also
        # be reproduced independently of the comparison UI.
        details["runner_sha256"] = hashlib.sha256(data).hexdigest()
        files = {"check-python-capacity.pyz": data,
                 "__main__.py": _source(root, "scripts/python_capacity_study.py"),
                 "python_capacity_review.py": _source(root, "scripts/python_capacity_review.py")}
        for module in ("classroom_trial", "python_web_rehearsal", "ubuntu_rehearsal_report"):
            files[module + ".py"] = _source(root, "scripts/" + module + ".py")
        if _literal(files["python_web_rehearsal.py"], "CHECKER") != details["runner_sha256"]:
            raise ValueError("Verify the new institutional checker before building a comparison")
        data = _archive(files)
    if web_rehearsal:
        # This entry point executes a single, pinned 20-seat web class. Keep the
        # underlying runner byte-identical to the standalone acceptance tool.
        details["runner_sha256"] = hashlib.sha256(data).hexdigest()
        entry = _source(root, "scripts/python_web_rehearsal.py")
        if issued_4920:
            entry = entry.replace(_REVIEWED.encode(), _QA_4920.encode())
        if _literal(entry, "CHECKER") != details["runner_sha256"]:
            raise ValueError("Verify the web class with this checker before updating its pin")
        files = {"check-python-institution.pyz": data, "__main__.py": entry}
        for name in ("classroom_trial.py", "python_capacity_review.py",
                     "ubuntu_rehearsal_report.py", "ubuntu_rehearsal_report.html"):
            files[name] = _source(root, "scripts/" + name)
        data = _archive(files)
        if issued_4920 and hashlib.sha256(data).hexdigest() != _WEB_4920:
            raise ValueError("The archived .20 web wrapper does not match its release")
    output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as tmp:
        staged = Path(tmp) / "runner.pyz"
        staged.write_bytes(data)
        staged.chmod(0o600)
        os.link(staged, output)  # Never replace a concurrent builder's output.
    return {
        "archive": str(output),
        "sha256": hashlib.sha256(data).hexdigest(),
        "files": len(files),
        "requirements_sha256": requirements, **details,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="New .pyz file")
    workflows = parser.add_mutually_exclusive_group()
    workflows.add_argument("--web-rehearsal", action="store_true",
                          help="Run a 20-seat web rehearsal and create an offline faculty report")
    workflows.add_argument("--capacity-study", action="store_true",
                        help="Bundle paired classroom runs and the offline teaching-time report")
    args = parser.parse_args()
    try:
        result = build(args.output, capacity_study=args.capacity_study, web_rehearsal=args.web_rehearsal)
    except (OSError, ValueError, SyntaxError, RuntimeError, zipfile.LargeZipFile) as exc:
        parser.error(str(exc))
    print(json.dumps(result, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
