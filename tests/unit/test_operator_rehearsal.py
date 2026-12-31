"""Exercise the offline operator checker without an installation, Docker or network access."""
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from hashlib import sha256, sha512
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
try:
    from scripts.portal_installer import arm_cache, rehearsal as app, rehearsal_report
finally:
    sys.path.pop(0)


KIT = sha256(b"synthetic checker").hexdigest()


def result(edition="standard"):
    # Reuse historical timing samples in a synthetic record for this build.
    trial = json.loads((ROOT / "docs/testing/assets/seat106" / (edition + ".json")).read_bytes())
    assert trial["platform"] == "macos"
    trial.update(platform="ubuntu", archive_sha256=app.PINS[edition], source_commit=rehearsal_report._SOURCE,
                 release_id=rehearsal_report._RELEASES[edition], wheel_sha256=rehearsal_report._WHEEL)
    return dict(edition=edition, trial=trial, passed=True, production_approved=False, scratch_removed=True,
                temporary_file_bytes=trial["temporary_file_bytes"] + 1, kit_sha256=KIT,
                archive_sha256=trial["archive_sha256"])


def canonical(record):
    return (json.dumps(record, ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def zipped(files):
    stream = BytesIO()
    with ZipFile(stream, "w") as archive:
        for name, raw in files.items():
            archive.writestr(name, raw)
    return stream.getvalue()


@unittest.skipUnless(os.name == "posix", "POSIX rehearsal")
class OperatorRehearsal(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory())).resolve()
        self.out = self.root / "report"
        self.enterContext(patch.object(app.subprocess, "Popen", side_effect=AssertionError("unexpected process")))

    def _report(self, edition="standard"):
        data = result(edition)
        with app.qa_run.attempt(self.out, self.root / "media") as (_, report):
            report.update({k: v for k, v in data.items() if k != "scratch_removed"})
        html = rehearsal_report.render(data)
        (self.out / "RESULT.html").write_bytes(html)
        return html.decode()

    def test_operator_editions_are_bound_to_their_own_archive_and_checker(self):
        for edition, label, other in (("standard", "표준형", "google"), ("google", "Google 연동형", "standard")):
            with self.subTest(edition=edition):
                self.out = self.root / edition
                html = self._report(edition)
                app.verify_report(self.out, edition, KIT)
                for text in (label, "Ubuntu", "80 / 80건", "60점 · 100점", "81건", "운영 승인 전"):
                    self.assertIn(text, html)
                self.assertEqual("Google 계정 로그인" in html, edition == "google")
                self.assertNotIn("<script", html)
                with self.assertRaises(app.Stop):
                    app.verify_report(self.out, other, KIT)
                with self.assertRaises(app.Stop):
                    app.verify_report(self.out, edition, "0" * 64)

    def test_marker_pair_requires_distinct_phases_exact_types_and_canonical_bytes(self):
        self._report()
        path = self.out / "verified.json"
        before = json.loads(path.read_bytes())
        cases = (canonical(dict(before, passed=1)), canonical(dict(before, scratch_removed=True)),
                 canonical(dict(before, trial=dict(before["trial"], students=40.0))),
                 canonical(before).replace(b'{\n', b'{\n  "passed": false,\n', 1),
                 json.dumps(before).encode())
        for index, content in enumerate(cases):
            with self.subTest(index=index):
                path.write_bytes(content)
                with self.assertRaises((app.Stop, ValueError)):
                    app.verify_report(self.out, "standard", KIT)

    def test_matching_markers_cannot_replace_evidence_or_change_outcome(self):
        for path, value in (
            (("passed",), 1), (("production_approved",), True), (("scratch_removed",), False),
            (("temporary_file_bytes",), 1), (("trial", "temporary_file_bytes"), True),
            (("trial", "temporary_file_bytes"), 0), (("trial", "temporary_file_bytes"), -1),
            (("trial", "temporary_file_bytes"), 1.5),
            (("trial", "platform"), "macos"), (("trial", "published"), 79),
            (("trial", "routes", 1, "https", "student_portal"), False),
            (("trial", "second", "max_remaining_seconds"), 26),
            (("trial", "timing", "receipt_to_publication_seconds", "p95"), -1),
            (("trial", "replacement", "previous_best"), 60),
            (("trial", "replacement", "blocked_bad_digest"), False),
            (("trial", "replacement", "foreign_source_denials"), 39),
            (("trial", "replacement", "separate_physical_host"), True),
            (("trial", "replacement", "original", "sha256"), "not a hash"),
        ):
            with self.subTest(path=path, value=value):
                record = target = result()
                for part in path[:-1]:
                    target = target[part]
                target[path[-1]] = value
                with self.assertRaises((app.Stop, ValueError)):
                    app.validate(record, "standard", KIT)

    def test_result_screen_must_be_unchanged_and_not_a_link(self):
        self._report()
        page = self.out / "RESULT.html"
        original = page.read_bytes()
        page.write_bytes(original + b"<!-- changed -->")
        with self.assertRaises(app.Stop):
            app.verify_report(self.out, "standard", KIT)
        page.write_bytes(original)
        external = page.rename(self.root / "original")
        page.symlink_to(external)
        with self.assertRaises((ValueError, app.Stop)):
            app.verify_report(self.out, "standard", KIT)
        self.assertEqual(external.read_bytes(), original)

    def test_verify_report_does_not_require_ubuntu_or_touch_results(self):
        self._report("google")
        archive, kit = self.root / "input.zip", self.root / "tool.pyz"
        archive.write_bytes(b"archive")
        kit.write_bytes(b"synthetic checker")
        before = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.out.iterdir()}
        fake = SimpleNamespace(argv=[str(kit), "--archive", str(archive), "--verify-report", str(self.out)],
                               flags=SimpleNamespace(isolated=True, no_site=True), version_info=(3, 12))
        with (patch.object(sys, "argv", fake.argv), patch.object(app, "sys", fake),
              patch.object(app.os, "umask"), patch.object(app, "operator", return_value=("google", {})),
              patch.object(app, "payload", return_value=({}, b"", {})),
              patch.object(app, "environment", side_effect=AssertionError("unexpected host check")),
              redirect_stdout(StringIO())):
            app.main()
        self.assertEqual({p: (p.stat().st_mtime_ns, p.read_bytes()) for p in self.out.iterdir()}, before)

    def _refuse(self, *options, usage=False, remote=None):
        # Simulate the packaged entry point. No lock, Docker check, temporary
        # folder, version probe or image installation may precede rejection.
        forbidden = AssertionError("unexpected side effect")
        guard = SimpleNamespace(GuardError=RuntimeError, exclusive_rehearsal=lambda: self.fail("lock"))
        fake = SimpleNamespace(argv=["tool.pyz", "--archive", "input.zip", *options], platform="linux",
                               flags=SimpleNamespace(isolated=True, no_site=True), version_info=(3, 12))
        with ExitStack() as stack, redirect_stderr(StringIO()), redirect_stdout(StringIO()):
            stack.enter_context(patch.object(sys, "argv", fake.argv))
            stack.enter_context(patch.object(app, "sys", fake))
            stack.enter_context(patch.dict(sys.modules, institution_guard=guard))
            stack.enter_context(patch.object(app.os, "umask"))
            stack.enter_context(patch.object(app, "_read", side_effect=forbidden if usage else None,
                                             return_value=b"synthetic checker"))
            stack.enter_context(patch.object(app, "operator", return_value=("standard", {})))
            stack.enter_context(patch.object(app, "payload", return_value=({}, b"", {})))
            for name in ("TemporaryDirectory", "_write", "mkdtemp", "check_tools", "prepare"):
                stack.enter_context(patch.object(app, name, side_effect=forbidden))
            stack.enter_context(patch.object(app.os, "mkdir", side_effect=forbidden))
            if remote is None:
                stack.enter_context(patch.object(app, "environment", side_effect=forbidden))
            else:
                stack.enter_context(patch.dict(os.environ, remote, clear=True))
                stack.enter_context(patch.object(app.os, "getuid", return_value=1000))
                stack.enter_context(patch.object(app.platform, "machine", return_value="aarch64"))
                stack.enter_context(patch.object(app.platform, "freedesktop_os_release",
                                                  return_value={"ID": "ubuntu", "VERSION_ID": "24.04"}))
                stack.enter_context(patch.object(Path, "is_socket", return_value=True))
                stack.enter_context(patch.object(app.shutil, "which", return_value="/local/tool"))
            with self.assertRaises(SystemExit if usage else app.Stop) as caught:
                app.main()
            if usage:
                self.assertEqual(caught.exception.code, 2)

    def test_flag_errors_precede_even_reading_inputs(self):
        for options in (("--verify-only", "--install-grader"), ("--check", "--install-grader"),
                        ("--verify-report", "record", "--install-grader"), ("--run",),
                        ("--check", "--output", "new"), ("--verify-only", "--output", "new"),
                        ("--check", "--run", "--output", "new"), ("--check", "--install")):
            with self.subTest(options=options):
                self._refuse(*options, usage=True)

    def test_output_refusal_precedes_host_checks_and_writes(self):
        protected = self.root / "existing"
        protected.mkdir()
        (protected / "keep").write_bytes(b"preserve")
        link = self.root / "alias"
        link.symlink_to(protected)
        dangling = self.root / "dangling"
        dangling.symlink_to(self.out)
        for path in (protected, protected / "keep", link / "new", dangling, protected / ".." / "new",
                     self.root / "missing" / "new"):
            with self.subTest(output=str(path)):
                self._refuse("--run", "--install-grader", "--output", str(path))
        self.assertEqual((protected / "keep").read_bytes(), b"preserve")
        self.assertFalse((protected / "new").exists())
        self.assertFalse(self.out.exists())

    def test_wrong_operator_grader_or_cache_pin_is_rejected_before_use(self):
        with self.assertRaises(app.Stop):
            app.operator(zipped({"standard.tar.gz": b"not an operator ZIP"}))
        driver = {name: b"dummy" for name in app.DRIVER}
        cache = {"packages.zip": b"cache"}
        grader = b"grader"
        files = {**driver, **cache, app.GRADER: grader}
        with (patch.object(arm_cache, "PINS", {"packages.zip": sha256(b"cache").hexdigest()}),
              patch.dict(app.GRADERS, arm64=sha256(grader).hexdigest())):
            self.assertEqual(app.payload(zipped(files)), (cache, grader, driver))
            for name in ("packages.zip", app.GRADER):
                with self.subTest(name=name), self.assertRaises((ValueError, app.Stop)):
                    app.payload(zipped({**files, name: b"other"}))
        self.assertEqual(list(self.root.iterdir()), [])

    def test_remote_docker_refused_without_probes(self):
        for remote in ({"DOCKER_HOST": "tcp://remote.invalid:2376"}, {"DOCKER_CONTEXT": "remote"},
                       {"DOCKER_HOST": "ssh://remote.invalid", "DOCKER_CONTEXT": "default"}):
            with self.subTest(remote=remote):
                self._refuse("--run", "--install-grader", "--output", str(self.out), remote=remote)
        self.assertFalse(self.out.exists())

    def test_offline_cache_inventory_and_path_must_be_verified_before_extraction(self):
        packages = zipped({"wheels/sample.whl": b"wheel", "npm/package.tgz": b"npm"})
        files = {"packages.zip": packages, "qa/test.whl": b"qa"}
        pins = {name: sha256(body).hexdigest() for name, body in files.items()}
        alias = self.root / "alias"
        alias.symlink_to(self.root)
        with patch.object(arm_cache, "PINS", pins):
            for bad in ({}, dict(files, extra=b""), dict(files, **{"qa/test.whl": b"changed"})):
                with self.assertRaises(ValueError):
                    arm_cache.extract(bad, self.out)
                self.assertFalse(self.out.exists())
            with self.assertRaises(ValueError):
                arm_cache.extract(files, alias / "report")
            self.assertFalse(self.out.exists())
            arm_cache.extract(files, self.out)
            with self.assertRaises((FileExistsError, ValueError)):
                arm_cache.extract(files, self.out)
        self.assertEqual((self.out / "wheels/sample.whl").read_bytes(), b"wheel")
        self.assertEqual((self.out / "wheels/test.whl").read_bytes(), b"qa")
        digest = sha512(b"npm").hexdigest()
        cache = self.out / "npm/_cacache/content-v2/sha512" / digest[:2] / digest[2:4] / digest[4:]
        self.assertEqual(cache.read_bytes(), b"npm")
