"""Replay the shipped Mac commands with disposable signatures. Never start a server or use a live profile."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from check_gradebook_handoff import harness
from scripts import build_deadlines_delivery as supplier, build_deadlines_desk as kit
from scripts.deploy.installation_profile import render_installation, validate_profile
from scripts.portal_desk.commands import commands
from scripts.qa_files import _cli_path, _read


def _snapshot(folder):
    result = {}
    for path in folder.rglob("*"):
        assert not path.is_symlink()
        info = path.stat()
        result[path.relative_to(folder)] = (info.st_ino, info.st_mode, info.st_mtime_ns,
                                             sha256(path.read_bytes()).hexdigest() if path.is_file() else None)
    return result


def _interrupted(folder, source, edition):
    # Create just an interrupted first-install fixture, using only this synthetic
    # copy of the reviewed source. Do not run the original installation program.
    root = folder / "server"
    root.mkdir(mode=0o700)
    for name in ("run", "data"):
        (root / name).mkdir(mode=0o700)
    shutil.copytree(source, root / "source")
    profile = folder / "original profile.json"
    request = json.loads((source / "config/deployment/institution-macos.example.json").read_bytes())
    request.update(install_dir=str(root), google_client_enabled=False, web_url="https://local-trial.invalid",
                   runner_image="registry.example.edu/grader/python@sha256:" + "a" * 64)
    profile.write_text(json.dumps(request))
    normal = validate_profile(request)
    (root / "deployment.json").write_text(json.dumps(normal))
    for name, body in render_installation(normal, root / "source", root).items():
        path = root / name
        path.parent.mkdir(mode=0o700, exist_ok=True)
        path.write_text(body)
    marker = ".autograde-source-manifest.json"
    manifest = json.loads((source / marker).read_bytes())
    digest = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    assert digest == kit.MANIFESTS[kit.VERSION][edition]
    (root / "source" / marker).write_text(json.dumps(manifest, sort_keys=True, indent=2) + "\n")
    record = dict(status="failed", binaries={}, source_manifest=manifest,
                  release_id=normal["installation_id"] + "-" + digest[:16])
    (root / "installation.json").write_text(json.dumps(record))
    return root, profile


def _bash(command, cwd, temp, answers, *, code=0):
    env = dict(PATH=str(Path(sys.executable).parent) + ":/usr/bin:/bin", HOME=str(temp),
               TMPDIR=str(temp), LC_ALL="C", PYTHONUTF8="1", SSH_ASKPASS_REQUIRE="never")
    run = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", command], cwd=cwd, env=env,
                         input="".join(str(a) + "\n" for a in answers).encode(), capture_output=True, timeout=80)
    assert run.returncode == code
    assert not run.stderr
    assert os.fsencode(temp) not in run.stdout and b"local-trial.invalid" not in run.stdout
    return run.stdout.decode()


def _exercise(desk, work, script, sums, edition):
    other = "google" if edition == "standard" else "standard"
    order = work / ("incoming " + edition)
    pin = _read(work / "test.pin", 160).decode("ascii")
    assert re.fullmatch(r"SHA256:[a-zA-Z0-9+/]{43}", pin)
    start = _snapshot(order)
    label = "표준판" if edition == "standard" else "Google 연동판"
    intake = supplier.intake
    folder = work / edition
    folder.mkdir(mode=0o700)

    def command(mode, *answers, choice=edition, rc=0):
        text = _bash(script[f"{mode}-{choice}-mac"], desk, work, [sums, *answers], code=rc)
        assert pin not in text and "Start.py: OK" in text
        if mode != "site":
            assert kit.VERSION in text
        return text

    blocked = folder / "rejected"
    bad = pin[:7] + ("B" if pin[7] == "A" else "A") + pin[8:]
    assert intake.ADVICE["publisher"] in command("new", order, bad, blocked, rc=1)
    assert intake.ADVICE["delivery"] in command("upgrade", order, pin, blocked, choice=other, rc=1)
    assert not os.path.lexists(blocked)

    fresh = folder / "initial files"
    counts = intake.COUNTS[edition]
    line = command("new", order, pin, fresh)
    assert f"신규 설치 자료 {counts}개" in line and line.count(label + " · 발행자 서명과 두 ZIP 확인 완료") == 2
    assert sum(p.is_file() for p in fresh.rglob("*")) == counts
    package = fresh / intake.installer_reader.ROOT
    meta = json.loads((package / "RELEASE.json").read_bytes())
    assert meta["source_commit"] == supplier.kit.release.COMMITS[2]
    assert meta.get("google_client_available", False) is (edition == "google")
    source = package / "source"
    assert all((source / "src/autograde" / name).is_file()
               for name in ("student_deadlines.py", "instructor_student_deadlines.py"))
    upgrade = folder / "upgrade files"
    line = command("upgrade", order, pin, upgrade)
    assert "파일 5개를 준비했습니다" in line and line.count(label + " · 발행자 서명과 두 ZIP 확인 완료") == 2
    assert sum(p.is_file() for p in upgrade.rglob("*")) == 5
    server = upgrade / intake.PORTAL / intake.server(edition)
    assert sha256(_read(server, 16 << 20)).hexdigest() == supplier.INSTALLERS[edition, 2]
    supplier.kit.build(upgrade / intake.MAINTENANCE, check=True)
    root, profile = _interrupted(folder, source, edition)
    before = _snapshot(folder)
    assert intake.ADVICE["location"] in command("upgrade", order, pin, upgrade, rc=1)
    assert "점검 코드 · check_prerequisites" in command("help", source, profile)
    assert "점검 코드 · record_mismatch" in command("help", source, profile, choice=other, rc=1)
    assert "점검 도구가 일치합니다" in command("site")
    # The site tab verifies the checksums first. Its local command must then
    # reject this failed install before any live route check can run.
    tool = 'python3.12 -ISB ./check_deadlines_site.pyz --root "$root" --expect '
    page = _read(desk / "site/START.html", 128 << 10).decode()
    assert page.count("const tool = '" + tool + "' + edition;") == 1
    local = "IFS= read -r root || exit 1\n" + tool + edition
    row = json.loads(_bash(local, desk / "site", work, [root], code=1))
    assert row == dict(ok=False, release=kit.VERSION, edition=edition, installation="state",
                       routes="not_checked", internal=None, https=None, production_approved=False)
    assert _snapshot(folder) == before and _snapshot(order) == start
    return dict(new_files=counts, upgrade_files=5, wrong_publisher_rejected=True,
                wrong_edition_rejected=True, overwrite_rejected=True, signed_checks=2,
                interrupted="check_prerequisites", mismatched_help="record_mismatch",
                site_rejected_incomplete=True, originals_unchanged=True)


def check(media, desk):
    supplier.intake.environment()
    assert sys.platform == "darwin" and os.uname().machine == "arm64"
    proof = kit.build(media, desk, check=True)
    assert proof["verified"] and proof["release"] == supplier.kit.LABEL and not proof["installed"]
    sums = proof["sums_sha256"]
    start = _read(desk / "START.html", 128 << 10).decode()
    embedded, = re.findall(r"^  const commands = (.+);$", start, re.M)
    script = json.loads(embedded)
    assert script == commands()
    trial = harness("check_assisted_handoff")
    trial.publisher, trial.intake, trial.SUMS = supplier, supplier.intake, supplier.SUMS
    with TemporaryDirectory(prefix="ag-desk-", dir=Path("/tmp").resolve()) as tmp:
        work = Path(tmp)
        trial.issue(media, media / supplier.FOLDER, work)
        assert not os.path.lexists(work / "temporary")
        cases = {ed: _exercise(desk, work, script, sums, ed) for ed in supplier.intake.EDITIONS}
    assert not os.path.lexists(tmp) and kit.build(media, desk, check=True) == proof
    return dict(passed=True, synthetic=True, release=kit.VERSION, platform="macos-arm64",
                desk_sha256=proof["zip_sha256"], sums_sha256=sums, editions=cases,
                commands={k: sha256(v.encode()).hexdigest() for k, v in script.items() if k.endswith("-mac")},
                temporary_removed=True, installed=False, routes_checked=False, production_approved=False,
                institutional_approval=False, publisher_verified=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    cli.add_argument("--desk", required=True, type=Path)
    args = cli.parse_args()
    if not args.desk.is_absolute() or not __debug__:
        cli.error("Use Python 3.12 -ISB with an absolute desk path.")
    os.umask(0o077)
    for sig in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(sig, signal.default_int_handler)
    try:
        result = check(args.media, args.desk)
    except (OSError, RuntimeError, ValueError, AssertionError, KeyError, subprocess.SubprocessError):
        cli.error("Review the retained desk, Mac command and isolated test fixture.")
    print(json.dumps(result, sort_keys=True, indent=2))
