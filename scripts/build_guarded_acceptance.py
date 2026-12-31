"""Build an exclusive, diagnostic classroom check alongside the issued QA3 tool.

The historical acceptance tool is also an input to published Mac and Ubuntu
kits. Reproduce it unchanged, verify its digest, then instrument only the
reviewed startup boundaries for a separate rehearsal executable.
"""
import argparse
from hashlib import sha256
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from scripts import build_python_acceptance as qa
from scripts.rehearsal_diagnostics import COMPLETE, PREFIX, STARTUP

SUITE = "tests/isolated/test_python_institution_install.py"
GUARD = "tests/isolated/institution_guard.py"
DIAGNOSTICS = "scripts/rehearsal_diagnostics.py"


def _once(text, marker, replacement):
    if text.count(marker) != 1:
        raise ValueError("기준 시험 도구와 실행 단계가 다릅니다.")
    return text.replace(marker, replacement)


def _suite(text):
    steps = [
        '        probe = json.loads(subprocess.check_output([root / ".venv/bin/python", "-I", "-m",',
        '        password = secrets.token_urlsafe(28)',
        '        # Restrict the proxy to the ephemeral loopback ports even on a shared test host.',
        '        conf.write_text(text)\n        try:\n            assert all(run("start")["checks"].values())',
        '            # Simulate a common partial deployment, with both HTML pages still',
        '            # Both Python listeners serve /readyz. Sending the API origin to',
        '            with _proxy(root, conf, env, web):\n                checks = run("check")\n                assert all(all(checks[k].values())',
        '                print("8 internal and 8 external checks including IDE API, JS and CSS verified on loopback HTTPS", flush=True)',
    ]
    for marker, stage in zip(steps, [*STARTUP, COMPLETE], strict=True):
        indent = marker[:len(marker) - len(marker.lstrip())]
        if stage == "service_start":
            # Fail before entering the start/stop block. Never stop a process
            # belonging to a different installation or to an earlier operator.
            replacement = marker.replace('        try:', f'''        from institution_guard import check_ports, GuardError
        print("{PREFIX}{stage}", flush=True)
        try:
            check_ports()
        except GuardError as exc:
            print("{PREFIX}" + exc.code, flush=True)
            raise
        try:''')
        else:
            step = f'{indent}print("{PREFIX}{stage}", flush=True)'
            replacement = marker + "\n" + step if stage == COMPLETE else step + "\n" + marker
        text = _once(text, marker, replacement)
    return text


def _launcher(text):
    # Two extra top-level modules belong only to the CLI. The test runner
    # gets the same guard code in its own isolated source folder.
    text = _once(text, '            if name == "__main__.py":',
                 '            if name in {"__main__.py", "institution_guard.py", "rehearsal_diagnostics.py"}:')
    text = _once(text, 'class Failure(Exception):', '''from institution_guard import GuardError, exclusive_rehearsal
from rehearsal_diagnostics import STARTUP, startup_failure

HELP.update(STARTUP)


class Failure(Exception):''')
    marker = '        execute(args, Path(sys.argv[0]).resolve(), result)'
    text = _once(text, marker, '''        try:
            with exclusive_rehearsal():
                execute(args, Path(sys.argv[0]).resolve(), result)
        except GuardError as exc:
            result.update(passed=False, failed_stage=exc.code, guidance=str(exc))''')
    anchor = '    if continuity or budget or case_review:\n        # Require each exact milestone once, in order, within this run only.'
    text = _once(text, anchor, '''    if not args.role and not previous:
        reason = startup_failure(lines, failed=bool(output.returncode))
        if reason:
            if reason in ("ports", "guard_unavailable"):
                HELP[reason] = str(GuardError(reason))
            raise Failure(reason)
''' + anchor)
    # A hung check has no exit status. Preserve only an unambiguous last step.
    anchor = '            stage = _installation_timeout(lines)\n            if not stage and class_size is not None:'
    text = _once(text, anchor, '''            stage = _installation_timeout(lines)
            if not stage and not previous:
                stage = startup_failure(lines, failed=True)
                if stage in ("ports", "guard_unavailable"):
                    HELP[stage] = str(GuardError(stage))
            if not stage and class_size is not None:''')
    return text


def payload(root=qa.ROOT):
    files = qa.issued_files(root)
    if sha256(qa._archive(files)).hexdigest() != qa._REVIEWED:
        raise ValueError("기준 설치 시험 도구의 지문이 다릅니다.")
    files[GUARD] = files["institution_guard.py"] = qa._source(root, GUARD)
    files["rehearsal_diagnostics.py"] = qa._source(root, DIAGNOSTICS)
    for name, patch in (("__main__.py", _launcher), (SUITE, _suite)):
        files[name] = patch(files[name].decode()).encode()
        compile(files[name], name, "exec", dont_inherit=True)
    return qa._archive(files)


def build(output, *, check=False):
    output = Path(output).absolute()
    if output.suffix != ".pyz" or output.parent.resolve(strict=True) != output.parent:
        raise ValueError("실제 폴더와 새 .pyz 경로를 사용하세요.")
    data = payload()
    if check:
        if (output.is_symlink() or not output.is_file() or output.stat().st_nlink != 1
                or output.stat().st_size != len(data) or output.read_bytes() != data):
            raise ValueError("점검 도구가 빌드 결과와 다릅니다.")
    else:
        with output.open("xb") as stream:
            stream.write(data)
    return sha256(data).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    print(build(args.output, check=args.check))
