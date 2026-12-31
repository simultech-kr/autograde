"""Exercise the exact rehearsal PYZ and both editions' approved offline dependency payloads."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_deadlines_offline as school, build_portal_rehearsal as kit
from scripts.delivery_signature.verify import _unique
from scripts.maintenance import qa_run
from scripts.portal_update import rehearsal, interruptions_release as release
from scripts.qa_files import _cli_path, _read, _require

ASSETS = ROOT / "docs/testing/assets/grade223"
MISMATCH = "빌드 연습 도구와 보관된 실행·입력 검증 기록을 대조하세요."


def _match(saved, expected):
    # Reject extra fields and JSON boolean/integer substitutions, including nested results.
    _require(json.dumps(saved, sort_keys=True, allow_nan=False)
             == json.dumps(expected, sort_keys=True, allow_nan=False), MISMATCH)


def _timings(rows, edition):
    # Counts are specific to these two pinned deploy scripts. Google checks one additional import.
    expected = {}
    calls = dict(next_build=1, npm_ci=1, venv=1, pip=2, python_check=12 + int(edition == "google"))
    for name, count in calls.items():
        total, longest = rows[name]["total_ms"], rows[name]["longest_ms"]
        _require(type(total) is int and type(longest) is int and 0 < longest <= 900_000
                 and longest <= total <= count * longest, MISMATCH)
        expected[name] = dict(calls=count, total_ms=total, longest_ms=longest)
    return expected


def _expected_profiles(rows, catalog):
    # This archive is from one Mac. The Ubuntu records cover input bytes only,
    # regardless of which host is currently checking the archive.
    profiles = {}
    for target in kit.TARGETS:
        for edition, wheels in kit.WHEELS.items():
            key = edition + "-" + target
            count = len(catalog["packages"][key])
            _require(count == wheels + 68, MISMATCH)
            live = target == "macos-arm64"
            profile = dict(kit_sha256=catalog["kits"][key], packages=count, live=live)
            profiles[key] = profile
            if not live:
                continue
            profile.update(cross_edition_rejected=True, existing_directory_rejected=True)
            for stage, index in (("new", 2), ("previous", 1)):
                pin = release.INSTALLERS[edition, index]
                source = catalog["installers"][pin]
                label = release.COMMITS[index][:12]
                _require(source["edition"] == edition and source["release"] == label, MISMATCH)
                profile[stage] = dict(
                    cache_created=index == 2, command_timeout_seconds=900, edition=edition, installed=False,
                    installer_sha256=pin, ok=True, phase="complete", production_approved=False, release=label,
                    schema="autograde.build-rehearsal.v1", services_started=False, target=target,
                    temporary_removed=True, timed_out=False, verified_packages=count, web_verified=True,
                    timings=_timings(rows[key][stage]["timings"], edition))
    return profiles


def verify(media):
    """Only compare retained bytes and records. No kit extraction, subprocess or host check."""
    def record(name):
        return json.loads(_read(ASSETS / (name + ".json"), 65536), object_pairs_hook=_unique)

    tool = kit.build(media, media / kit.NAME, check=True)
    _match(record("build-tool"), tool)
    catalog = kit.profiles(media)
    _require(set(catalog["installers"]) == set(release.INSTALLERS.values())
             and len(catalog["installers"]) == tool["installers"] == 4
             and catalog["packages"].keys() == catalog["kits"].keys()
             and len(catalog["kits"]) == tool["offline_profiles"] == 6, MISMATCH)
    saved = record("build-tests")
    profiles = _expected_profiles(saved["profiles"], catalog)
    _match(saved, dict(tool, profiles=profiles, passed=True, target="macos-arm64",
                       services_started=False, scratch_removed=True))
    tests = record("probe-tests")
    _match(tests, dict(modules=["rehearsal_tool", "rehearsal_inputs"], tests=53, passed=True,
                       skipped=0, scratch_removed=True, production_approved=False))
    return dict(tool, verified=True, built_now=False, installed=False, services_started=False,
                recorded_builds=sum(2 for p in profiles.values() if p["live"]),
                recorded_target=saved["target"], regression_cases=tests["tests"],
                inputs_only=sorted(key for key, p in profiles.items() if not p["live"]))


def _cache(path, expected):
    seen = set()
    for p in path.rglob("*"):
        assert not p.is_symlink()
        if p.is_file():
            key = p.relative_to(path).as_posix()
            assert p.stat().st_nlink == 1 and sha256(p.read_bytes()).hexdigest() == expected[key]
            seen.add(key)
    assert len(seen) == len(expected)


def _test(tool, catalog, media, stage, edition, target):
    profile = edition + "-" + target
    packages = catalog["packages"][profile]
    output = stage / "Portal-Offline.pyz"
    pins = school.build(media, edition, target, output)
    assert pins["sha256"] == catalog["kits"][profile]
    cache = stage / "autograde cache"
    record = dict(kit_sha256=pins["sha256"], packages=len(packages), live=False)
    if target != rehearsal._target():
        rehearsal._extract(output, pins["sha256"], packages, cache)
        _cache(cache, packages)
        print("Offline bytes only", profile, flush=True)
        return record

    def call(n, *, prepare=False, denied="", other=False):
        ed = ("google" if edition == "standard" else "standard") if other else edition
        source = "Autograde-Portal-Review-" + release.COMMITS[n][:12]
        path = media / source / "candidate/portal" / f"Autograde-Portal-{ed}.zip"
        argv = [sys.executable, "-ISB", tool, "--installer", path, "--cache", cache]
        if prepare:
            argv.extend(("--from-kit", output))
        job = subprocess.run(argv, stdin=subprocess.DEVNULL, cwd=stage, capture_output=True, timeout=3600,
                             env=dict(PATH=os.environ["PATH"], HOME=str(stage), LC_ALL="C", TMPDIR=str(stage)))
        assert not job.stderr and len(job.stdout) < 4096 and str(stage).encode() not in job.stdout
        result = json.loads(job.stdout)
        assert not result["installed"] and not result["services_started"] and not result["production_approved"]
        assert result["temporary_removed"] and result["target"] == target
        assert result["phase"] == (denied or "complete"), result["phase"]
        assert job.returncode == int(bool(denied)) and result["ok"] is (not denied)
        if denied:
            assert not result["cache_created"] and not result["web_verified"]
            return
        assert result["installer_sha256"] == release.INSTALLERS[edition, n]
        assert result["edition"] == edition and result["release"] == release.COMMITS[n][:12]
        assert result["cache_created"] is prepare and result["verified_packages"] == len(packages)
        assert result["command_timeout_seconds"] == 900 and not result["timed_out"] and result["web_verified"]
        assert result["schema"] == "autograde.build-rehearsal.v1"
        assert set(result["timings"]) == {"next_build", "npm_ci", "pip", "python_check", "venv"}
        _cache(cache, packages)
        return result

    call(2, prepare=True, other=True, denied="kit")
    assert not os.path.lexists(cache)
    print("Prepared inputs", profile, flush=True)
    record["new"] = call(2, prepare=True)
    call(2, prepare=True, denied="destination")
    record["previous"] = call(1)
    record.update(live=True, cross_edition_rejected=True, existing_directory_rejected=True)
    print("Built both releases and checked the cache", profile, flush=True)
    return record


def run(media, output):
    tool = media / kit.NAME
    before = kit.build(media, tool, check=True)
    inputs = kit.profiles(media)
    with qa_run.attempt(output, media) as (folder, details):
        profiles = {}
        for target in (rehearsal._target(), *sorted(set(rehearsal.runtime.CPUS) - {rehearsal._target()})):
            for ed in ("standard", "google"):
                with TemporaryDirectory(dir=folder) as tmp:
                    profiles[ed + "-" + target] = _test(tool, inputs, media, Path(tmp), ed, target)
        assert not list(folder.iterdir()) and kit.build(media, tool, check=True) == before
        details.update(before, profiles=profiles, passed=True, target=rehearsal._target(), services_started=False)
    result = json.loads((output / "summary.json").read_bytes())
    assert result["scratch_removed"] and not os.path.lexists(folder)


def _parse(argv=None):
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    mode = cli.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=_cli_path, help="Run live rehearsals in a fresh path under build")
    mode.add_argument("--verify", action="store_true", help="Compare saved results without running a build")
    return cli, cli.parse_args(argv)


if __name__ == "__main__":
    cli, args = _parse()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12)):
        cli.error("Use python3.12 -ISB")
    if args.verify:
        try:
            print(json.dumps(verify(args.media), sort_keys=True))
        except (OSError, TypeError, KeyError, ValueError, RuntimeError, IndexError, OverflowError):
            cli.error(MISMATCH)
    else:
        if not args.output.is_relative_to(ROOT / "build") or ".." in args.output.parts:
            cli.error("Use a fresh path under build")
        os.umask(0o077)
        run(args.media, args.output)
