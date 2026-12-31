"""Run the post-update lab suite and historical installer checks with their own input policies."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_deadlines_inspect as old
from scripts.maintenance import qa_run
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _cli_path, _read

CURRENT = ("service_lab service_lab_tools classroom_accept_package classroom_accept_server "
           "classroom_accept_seat deadlines_lab inspection_cli inspection_routes school_service_kit "
           "readiness_diagnostics").split()
ARCHIVED = "tests/unit/test_deadlines_inspect.py"
ENGINE = "scripts/build_portal_inspect.py"
POLICY = "scripts/deploy/deploy.py"


def archived_inputs(media, stage):
    # Only the checked-in builder is imported. Its historical deploy helpers are
    # parsed from text and checked against the pins in both installer generations.
    for edition in ("standard", "google"):
        folder = media / ("Autograde-Portal-Review-" + old.VERSION) / "candidate/portal"
        raw = _read(folder / f"Autograde-Portal-{edition}.zip", 34 << 20)
        assert sha256(raw).hexdigest() == old.release.INSTALLERS[edition, 2]
        data = verified_server(BytesIO(raw), edition, old.release.ARCHIVES[edition])["source/" + POLICY]
        assert sha256(data).hexdigest() == old.DEPLOY_PIN
    for name in (ENGINE, *old.prior.original.PINS, "scripts/portal_installer/install_diagnosis.py",
                 "scripts/portal_installer/portal_failure.py", "scripts/portal_installer/portal_inspect.py",
                 "docs/operations/portal-install-help.md"):
        dest = stage / name
        dest.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
        with dest.open("xb") as handle:
            handle.write(data if name == POLICY else _read(ROOT / name, 256 << 10))
    assert sha256(_read(stage / ENGINE, 64 << 10)).hexdigest() == old.prior.ENGINE_PIN


def archived_tests(media, stage):
    archived_inputs(media, stage)
    xml = stage / "archive.xml"
    code = """import sys
from pathlib import Path
sys.path[:0] = sys.argv[1:4]
from scripts import build_portal_inspect
assert build_portal_inspect.ROOT == Path(sys.argv[1])
import pytest
raise SystemExit(pytest.main(sys.argv[4:]))"""
    env = {k: v for k, v in os.environ.items() if not k.startswith(("PYTEST_", "PYTHON"))}
    env.update(PYTEST_DISABLE_PLUGIN_AUTOLOAD="1", AUTOGRADE_SOURCE_TEST_KITS=str(media))
    with (stage / "archive.log").open("xb") as out:
        subprocess.run([sys.executable, "-IB", "-c", code, stage, ROOT, ROOT / "src",
                        "-p", "no:cacheprovider", "-q", "--tb=short",
                        "--junitxml", xml, ARCHIVED], cwd=ROOT, env=env,
                       check=True, stdout=out, stderr=subprocess.STDOUT)
    return qa_run.verified_cases(xml, [ARCHIVED])


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", required=True, type=_cli_path)
    parser.add_argument("--output", required=True, type=_cli_path)
    options = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        parser.error("Use Python 3.12 -IB")
    os.umask(0o077)
    os.environ["AUTOGRADE_ASSISTED_MEDIA"] = str(options.media)
    with qa_run.attempt(options.output, options.media) as (stage, summary):
        prior = archived_tests(options.media, stage)
        # Include the three parameterized pin rejection cases that had
        # already passed when the other seven lacked the archived inputs.
        assert prior == 10
        print("Historical installer checks", prior, flush=True)
        current = qa_run.run_tests(ROOT, options.media, stage, CURRENT)
        assert current >= 274 and current + prior >= 284
        summary.update(modules=CURRENT, prior_module=ARCHIVED, archived_policy=old.DEPLOY_PIN,
                       archived_tests=prior, current_tests=current, tests=current+prior,
                       passed=True, skipped=0, production_approved=False)
    print(_read(options.output / "summary.json", 8192).decode().strip())
