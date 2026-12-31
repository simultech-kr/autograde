"""Rehearse both Mac installers with a fresh and reused school cache. Check Ubuntu package bytes only."""
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_attachment_rehearsal as kit
from scripts.delivery_signature.verify import _unique
from scripts.maintenance import qa_run
from scripts.portal_update import attachment_release as release
from scripts.qa_files import _read, _require
from tests.isolated import check_build_rehearsal as prior

ASSETS = ROOT / "docs/testing/assets/grade226/rehearsal"
MAC = "macos-arm64"
STEPS = {"new": 2, "reused": 2, "previous": 1}
PROBES = ["rehearsal_tool", "rehearsal_inputs", "attachment_rehearsal"]
PROBE_COUNT = 81


def expected(profile, catalog, saved):
    ed, target = profile.split("-", 1)
    count = len(catalog["packages"][profile])
    _require(count == 68 + kit.base.WHEELS[ed] and target in kit.base.TARGETS, prior.MISMATCH)
    result = dict(kit_sha256=catalog["kits"][profile], packages=count, live=target == MAC)
    if target == MAC:
        result.update(cross_edition_rejected=True, existing_directory_rejected=True, prior_review_rejected=True)
        for name, step in STEPS.items():
            pin = release.INSTALLERS[ed, step]
            result[name] = dict(
                cache_created=name == "new", command_timeout_seconds=900, edition=ed, installed=False,
                installer_sha256=pin, ok=True, phase="complete", production_approved=False,
                release=release.COMMITS[step][:12], schema="autograde.build-rehearsal.v1",
                services_started=False, target=target, temporary_removed=True, timed_out=False,
                verified_packages=count, web_verified=True, timings=prior._timings(saved[name]["timings"], ed))
    return result


def _test(media, tool, catalog, stage, ed, target):
    key = ed + "-" + target
    if target != MAC:
        # The original bytes-only exercise checks the provider kit without running its contents.
        assert prior.rehearsal._target() == MAC
        return prior._test(tool, catalog, media, stage, ed, target)
    source = stage / "Portal-Offline.pyz"
    result = prior.school.build(media, ed, target, source)
    prior._match(result["sha256"], catalog["kits"][key])
    cache = stage / "verified cache"
    packages = catalog["packages"][key]

    def call(label, edition, *, create=False, denied=None):
        base = media / ("Autograde-Portal-Review-" + label) / "candidate/portal"
        args = [sys.executable, "-ISB", tool, "--installer", base / f"Autograde-Portal-{edition}.zip", "--cache", cache]
        if create:
            args.extend(("--from-kit", source))
        proc = subprocess.run(args, stdin=subprocess.DEVNULL, cwd=stage, capture_output=True, timeout=3600,
                              env=dict(PATH=os.environ["PATH"], HOME=str(stage), LC_ALL="C", TMPDIR=str(stage)))
        assert not proc.stderr and len(proc.stdout) < 4096 and os.fsencode(stage) not in proc.stdout
        data = json.loads(proc.stdout, object_pairs_hook=_unique)
        assert proc.returncode == int(bool(denied)) and data["ok"] is (not denied), data["phase"]
        assert data["phase"] == (denied or "complete") and data["temporary_removed"]
        assert data["installed"] is data["services_started"] is data["production_approved"] is False
        if denied:
            assert not data["cache_created"] and not data["web_verified"] and data["timings"] == {}
        if cache.exists():
            prior._cache(cache, packages)
        return data

    current = release.COMMITS[2][:12]
    call(current, "google" if ed == "standard" else "standard", create=True, denied="kit")
    call(kit.inputs.release.COMMITS[2][:12], ed, create=True, denied="installer")
    assert not os.path.lexists(cache)
    outcome = dict(kit_sha256=result["sha256"], packages=len(packages), live=True,
                   cross_edition_rejected=True, existing_directory_rejected=True, prior_review_rejected=True)
    for name, step in STEPS.items():
        outcome[name] = call(release.COMMITS[step][:12], ed, create=name == "new")
        assert cache.is_dir()
        if name == "new":
            call(current, ed, create=True, denied="destination")
        print(ed, name, "verified", flush=True)
    return outcome


def run(media, output):
    assert prior.rehearsal._target() == MAC
    tool = media / kit.NAME
    before = kit.build(media, tool, check=True)
    catalog = kit.profiles(media)
    with qa_run.attempt(output, media, preserve_busy=True) as (work, info):
        profiles = {}
        for target in kit.base.TARGETS:
            for ed in kit.base.WHEELS:
                key = ed + "-" + target
                with qa_run.attempt(work / key, media, preserve_busy=True) as (stage, record):
                    row = _test(media, tool, catalog, stage, ed, target)
                    prior._match(row, expected(key, catalog, row))
                    files = [p for p in stage.rglob("*") if p.is_file()]
                    assert files and all(not p.is_symlink() and p.stat().st_nlink == 1 for p in files)
                    size = sum(p.stat().st_size for p in files)
                    record.update(passed=True, production_approved=False, profile=row, bytes=size)
                receipt = json.loads(_read(work / key / "summary.json", 1 << 15))
                assert receipt["scratch_removed"] and not os.path.lexists(stage)
                profiles[key] = dict(row, bytes=size)
        prior._match(kit.build(media, tool, check=True), before)
        info.update(before, profiles=profiles, passed=True, target=MAC, services_started=False)
    assert json.loads(_read(output / "summary.json", 1 << 16))["scratch_removed"] and not os.path.lexists(work)


def verify_builds(media):
    def record(name):
        return json.loads(_read(ASSETS / (name + ".json"), 65536), object_pairs_hook=_unique)

    tool = kit.build(media, media / kit.NAME, check=True)
    prior._match(record("build-tool"), tool)
    catalog = kit.profiles(media)
    saved = record("build-tests")
    profiles = {}
    for key in catalog["packages"]:
        row = saved["profiles"][key]
        _require(type(row["bytes"]) is int and 0 < row["bytes"] < 1 << 30, prior.MISMATCH)
        profiles[key] = dict(expected(key, catalog, row), bytes=row["bytes"])
    prior._match(saved, dict(tool, profiles=profiles, passed=True, target=MAC,
                             services_started=False, scratch_removed=True))
    return dict(tool, recorded_target=MAC, recorded_builds=2 * len(STEPS),
                verified=True, built_now=False, installed=False, services_started=False,
                recorded_bytes=sum(profile["bytes"] for profile in profiles.values()),
                inputs_only=sorted(key for key in profiles if not profiles[key]["live"]))


def verify(media):
    result = verify_builds(media)
    tests = json.loads(_read(ASSETS / "probe-tests.json", 8192), object_pairs_hook=_unique)
    prior._match(tests, dict(modules=PROBES, tests=PROBE_COUNT, passed=True, skipped=0,
                             scratch_removed=True, production_approved=False))
    return dict(result, regression_cases=tests["tests"])


if __name__ == "__main__":
    cli, args = prior._parse()
    if not (__debug__ and sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12)):
        cli.error("Use python3.12 -ISB")
    if args.verify:
        try:
            print(json.dumps(verify(args.media), sort_keys=True))
        except (OSError, TypeError, KeyError, ValueError, RuntimeError, IndexError, OverflowError):
            cli.error(prior.MISMATCH)
    else:
        if not args.output.is_relative_to(ROOT / "build") or ".." in args.output.parts:
            cli.error("Use a fresh path under build")
        os.umask(0o077)
        run(args.media, args.output)
