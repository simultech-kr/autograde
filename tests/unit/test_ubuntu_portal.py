"""Boundaries of the offline institution portal release rehearsal."""
from io import BytesIO
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tarfile
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/isolated"))
try:
    import check_ubuntu_portal as check
    import ubuntu_portal_sessions as sessions
finally:
    sys.path.pop(0)


def page():
    assets = check.Assets()
    assets.feed('<title>학생 포털 | Autograde</title><script src="/app/_next/static/js/main.js"></script>'
                '<link rel="stylesheet" href="/app/_next/static/css/app.css">')
    return assets


def test_verified_portal_has_role_and_local_css_and_js():
    assets = page()
    assert assets.verified("학생") == {"/app/_next/static/css/app.css", "/app/_next/static/js/main.js"}
    with pytest.raises(ValueError, match="title"):
        assets.verified("교수자")


@pytest.mark.parametrize("bad", ["https://untrusted.invalid/a.js", "//cdn.invalid/a.css",
                                  "/app/_next/static/../a.css", "/app/_next/static/%2e%2e/main.js",
                                  "/app/_next/static/a.js#target", "/login"])
def test_dont_fetch_unknown_assets(bad):
    assets = page()
    assets.feed(f'<script src="{bad}"></script>')
    with pytest.raises(ValueError, match="asset URL"):
        assets.verified("학생")


@pytest.mark.parametrize("omitted", [".css", ".js"])
def test_missing_resources_fail(omitted):
    assets = page()
    assets.urls = {url for url in assets.urls if not url.endswith(omitted)}
    with pytest.raises(ValueError, match="missing"):
        assets.verified("학생")


def test_no_docker_or_execution_for_mixed_inputs(monkeypatch, tmp_path):
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("no Docker access"))
    kit = tmp_path / "archive"
    kit.write_bytes(b"incorrect")
    options = SimpleNamespace(setup=kit, edition="google", offline=kit, node=kit, runtime=kit,
                              ubuntu_image="ubuntu:latest")
    with pytest.raises(ValueError, match="image ID"):
        check.run(options)
    options.ubuntu_image = "sha256:" + "a" * 64
    with pytest.raises(ValueError, match="Incorrect setup.zip"):
        check.run(options)


def test_reject_http_redirect_and_never_visit_assets_without_health(monkeypatch):
    urls = []

    class Page(BytesIO):
        def geturl(self):
            return "https://example.invalid/redirect"

    def visit(url, **kwargs):
        urls.append(url)
        return Page(b"{}")

    monkeypatch.setattr(check, "build_opener", lambda *args: SimpleNamespace(open=visit))
    with pytest.raises(ValueError, match="Unexpected HTTP"):
        check.probe(SimpleNamespace(poll=lambda: None))
    assert urls == ["http://127.0.0.1:18082/app/healthz"]


def test_redirects_stop_before_following_an_external_url():
    with pytest.raises(ValueError, match="redirect"):
        check.NoRedirect().redirect_request(None, None, 302, "", {}, "https://example.invalid")


def test_derivative_build_uses_the_shared_design_files_and_two_independent_checks(tmp_path, monkeypatch):
    trial = tmp_path / "trial"
    source = trial / "source"
    web = source / "web"
    web.mkdir(parents=True)
    tokens = source / "src/autograde/web_tokens.css"
    tokens.parent.mkdir(parents=True)
    tokens.write_text(":root{}")
    order = []

    def run(command, *, cwd, env):
        assert cwd == web
        assert (cwd / "../src/autograde/web_tokens.css").samefile(tokens)
        order.append(command[1])

    def receipt(command, timeout):
        assert str(web) in [str(arg) for arg in command]
        order.append(command[3])
        return b'{"ok":true,"production_approved":false,"replacement":{"component":"semver@7.8.6"},"provenance_sha256":"abc"}'

    monkeypatch.setattr(check.subprocess, "check_output", receipt)
    monkeypatch.setattr(check, "portal", lambda *args: {"assets": 16})
    deploy = SimpleNamespace(web_environment=lambda *a, **kw: {}, web_runtime_digest=lambda _: "hash",
                             execute=run)
    result = check.derived_web({"node": "node", "npm": "npm"}, trial, deploy)
    assert order == ["ci", "apply", "run", "verify"]
    assert result["assets"] == 16 and not result["production_approved"]


def test_packaged_portal_uses_registered_same_edition_archives(tmp_path):
    standard = check.release_inputs(tmp_path, "standard")
    google = check.release_inputs(tmp_path, "google")
    kit = "Autograde-Institution-Python.tar.gz"
    assert standard["server/standard/" + kit][0] == tmp_path / kit
    assert google["server/google/" + kit][1] != standard["server/standard/" + kit][1]
    assert standard["server/standard/Web-Class.pyz"] == google["server/google/Web-Class.pyz"]
    assert standard["server/prepare_offline_classroom.py"][0] == ROOT / "scripts/prepare_offline_classroom.py"
    assert "setup.zip" not in standard


@pytest.mark.parametrize(("version", "compare"), [("R10.49.23", True), ("R10.49.24", False),
                                                   ("R10.49.25", True), ("R10.49.27", False),
                                                   ("R10.49.28", True), ("R10.49.29", True),
                                                   ("R10.49.30", False)])
def test_restore_exercise_requires_current_delivery_and_comparison(tmp_path, monkeypatch, version, compare):
    monkeypatch.setattr(check, "delivery_inputs", lambda *args: ({}, {}, version))
    args = SimpleNamespace(ubuntu_image="sha256:" + "4" * 64, delivery=tmp_path, setup=None, candidate=None,
                           compare=tmp_path if compare else None, restore_check=tmp_path, edition="standard")
    with pytest.raises(ValueError, match="--restore-check"):
        check.run(args)


def test_restore_probe_only_accepts_reviewed_file_before_starting_docker(tmp_path, monkeypatch):
    approved = ROOT / "scripts/check_cohort_restore.py"
    assert hashlib.sha256(approved.read_bytes()).hexdigest() == check.COHORT_RESTORE
    wrong = tmp_path / "wrong.py"
    wrong.write_bytes(b"not the reviewed tool")
    monkeypatch.setattr(check, "delivery_inputs", lambda *args: ({}, {}, "R10.49.24"))
    monkeypatch.setattr(check.subprocess, "Popen", lambda *args, **kwargs: pytest.fail("started Docker"))
    args = SimpleNamespace(ubuntu_image="sha256:" + "4" * 64, delivery=tmp_path, setup=None, candidate=None,
                           compare=tmp_path, restore_check=wrong, edition="google", offline=wrong, node=wrong,
                           runtime=wrong)
    with pytest.raises(ValueError, match="Incorrect check_cohort_restore.py"):
        check.run(args)


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("release", ["R10.49.23", "R10.49.24", "R10.49.25", "R10.49.27", "R10.49.28",
                                    "R10.49.29", "R10.49.30"])
def test_delivery_uses_only_matching_release_and_edition(tmp_path, monkeypatch, edition, release):
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts import build_opening_inventory as opening
    from scripts.classroom_maintenance import FEEDBACK, PORTAL, RECEIPT
    from scripts.prepare_python_readiness_update import BULK, COHORT, DELIVERY

    kit = tmp_path.resolve() / "Autograde-Institution-Python.tar.gz"
    tool = kit.parent / "Autograde-Compare.pyz"
    kit.write_bytes(b"standard kit fixture")
    tool.write_bytes(b"recognized comparison tool")
    other = "standard" if edition == "google" else "google"
    versions = {"R10.49.23": (DELIVERY, "COMPARE"), "R10.49.24": (COHORT, "COHORT_COMPARE"),
                "R10.49.25": (BULK, "BULK_COMPARE"), "R10.49.27": (check.POINTS, "POINTS_COMPARE"),
                "R10.49.28": (RECEIPT, "RECEIPT_COMPARE"), "R10.49.29": (PORTAL, "PORTAL_COMPARE"),
                "R10.49.30": (FEEDBACK, "FEEDBACK_COMPARE")}
    registry, pin = versions[release]
    monkeypatch.setitem(registry, edition, hashlib.sha256(kit.read_bytes()).hexdigest())
    monkeypatch.setattr(check, pin, hashlib.sha256(tool.read_bytes()).hexdigest())
    monkeypatch.setattr(opening, "_locks", lambda raw, key: {key: raw})
    files, locks, version = check.delivery_inputs(kit, edition, tool)
    assert version == release and locks == {edition: kit.read_bytes()}
    assert files[tool.name] == (tool, getattr(check, pin))
    assert files[f"server/{edition}/{kit.name}"] == (kit, registry[edition])
    with pytest.raises(ValueError, match="selected"):
        check.delivery_inputs(kit, other, tool)
    for other_release, (_, other_pin) in versions.items():
        if release == other_release:
            continue
        tool.write_bytes(other_release.encode())
        monkeypatch.setattr(check, other_pin, hashlib.sha256(tool.read_bytes()).hexdigest())
        with pytest.raises(ValueError, match="comparison tool"):
            check.delivery_inputs(kit, edition, tool)

    mislabeled = kit.rename(kit.parent / (other + ".tar.gz"))
    with pytest.raises(ValueError, match="selected"):
        check.delivery_inputs(mislabeled, edition, None)
    candidate = mislabeled.rename(kit.parent / (edition + ".tar.gz"))
    if release in ("R10.49.25", "R10.49.27", "R10.49.28", "R10.49.29", "R10.49.30"):
        inputs, _, chosen = check.delivery_inputs(candidate, edition, None)
        assert chosen == release and tool.name not in inputs
        assert inputs[f"server/{edition}/{kit.name}"] == (candidate, registry[edition])
    else:
        with pytest.raises(ValueError, match="selected"):
            check.delivery_inputs(candidate, edition, None)


@pytest.mark.parametrize("release,pin,index,other", [
    ("R10.49.27", "POINTS_COMPARE", check.POINTS_INDEX, "R10.49.28"),
    ("R10.49.28", "RECEIPT_COMPARE", check.RECEIPT_INDEX, "R10.49.27"),
    ("R10.49.29", "PORTAL_COMPARE", check.PORTAL_INDEX, "R10.49.30"),
    ("R10.49.30", "FEEDBACK_COMPARE", check.FEEDBACK_INDEX, "R10.49.29"),
])
def test_guest_validates_tool_before_execution_and_selects_release_index(
        tmp_path, monkeypatch, release, pin, index, other):
    tool = tmp_path / "Autograde-Compare.pyz"
    tool.write_bytes(release.encode())
    monkeypatch.setattr(check, pin, hashlib.sha256(tool.read_bytes()).hexdigest())
    assert len({check.POINTS_INDEX, check.RECEIPT_INDEX, check.PORTAL_INDEX, check.FEEDBACK_INDEX}) == 4
    assert check.reviewed_index(release, tool) == index
    with pytest.raises(ValueError, match="comparison tool"):
        check.reviewed_index(other, tool)
    tool.write_bytes(b"changed on the way to the guest")
    with pytest.raises(ValueError, match="comparison tool"):
        check.reviewed_index(release, tool)


@pytest.mark.parametrize("edition,other", [("google", "standard"), ("standard", "google")])
def test_points_release_rejects_previous_tools_and_wrong_file(tmp_path, monkeypatch, edition, other):
    monkeypatch.syspath_prepend(str(ROOT))
    from scripts import build_opening_inventory as opening

    kit = tmp_path.resolve() / (edition + ".tar.gz")
    kit.write_bytes(b"points edition " + edition.encode())
    digest = hashlib.sha256(kit.read_bytes()).hexdigest()
    monkeypatch.setitem(check.POINTS, edition, digest)
    monkeypatch.setattr(opening, "_locks", lambda raw, key: {key: raw})
    tool = kit.parent / "Autograde-Compare.pyz"
    tool.write_bytes(b"approved previous tool")
    monkeypatch.setattr(check, "BULK_COMPARE", hashlib.sha256(tool.read_bytes()).hexdigest())
    with pytest.raises(ValueError, match="reviewed comparison tool for R10.49.27"):
        check.delivery_inputs(kit, edition, tool)
    files, locks, version = check.delivery_inputs(kit, edition, None)
    assert version == "R10.49.27" and locks == {edition: kit.read_bytes()}
    assert tool.name not in files
    assert files[f"server/{edition}/{opening.offline.KIT}"] == (kit, digest)
    moved = kit.rename(kit.parent / (other + ".tar.gz"))
    for selected in (edition, other):
        with pytest.raises(ValueError, match="selected"):
            check.delivery_inputs(moved, selected, None)
    moved = moved.rename(kit.parent / opening.offline.KIT)
    with pytest.raises(ValueError, match="selected"):
        check.delivery_inputs(moved, other, None)
    moved.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="selected"):
        check.delivery_inputs(moved, edition, None)


@pytest.mark.parametrize(("version", "digest", "size"), [
    ("R10.49.25", check.BULK_STUDIO, 18_495_891),
    ("R10.49.27", check.POINTS_STUDIO, 18_498_224),
    ("R10.49.28", check.POINTS_STUDIO, 18_498_224),
    ("R10.49.29", check.POINTS_STUDIO, 18_498_224),
    ("R10.49.30", check.FEEDBACK_STUDIO, 18_507_640),
])
@pytest.mark.parametrize("change", [{}, {"dialog": False}, {"bytes": 18_477_456}, {"sha256": "e" * 64}])
def test_installed_bulk_editor_uses_guest_wheel_and_exact_bytes(monkeypatch, tmp_path, version, digest, size, change):
    expected = dict(sha256=digest, bytes=size, dialog=True)

    def inspect(command, *, cwd, timeout):
        assert command[:3] == [tmp_path / ".venv/bin/python", "-IB", "-c"]
        assert cwd == tmp_path and 0 < timeout <= 60
        compile(command[-1], "installed-probe", "exec")
        return json.dumps(expected | change)

    monkeypatch.setattr(check.subprocess, "check_output", inspect)
    if change:
        with pytest.raises(ValueError, match="installed Python instructor studio"):
            check.installed_studio(tmp_path, version)
    else:
        assert check.installed_studio(tmp_path, version) == expected
        other = "R10.49.27" if version == "R10.49.25" else "R10.49.25"
        with pytest.raises(ValueError, match="installed Python instructor studio"):
            check.installed_studio(tmp_path, other)


@pytest.mark.parametrize("cpus", [0, 4, "2", True])
def test_guest_resource_limits_fail_before_docker(monkeypatch, cpus):
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("no Docker access"))
    with pytest.raises(ValueError, match="CPUs"):
        check.run(SimpleNamespace(cpus=cpus, ubuntu_image="sha256:" + "1" * 64))


def test_reject_manual_derivative_or_mixed_kit_before_docker(tmp_path, monkeypatch):
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("no Docker access"))
    args = SimpleNamespace(setup=None, edition="google", release=tmp_path, offline=tmp_path, node=tmp_path,
                           runtime=tmp_path, ubuntu_image="sha256:" + "1" * 64, candidate=tmp_path)
    with pytest.raises(ValueError, match="own vendor"):
        check.run(args)
    args.candidate = None
    (tmp_path / "Autograde-Institution-Python.tar.gz").write_bytes(b"wrong release")
    with pytest.raises(ValueError, match="Incorrect server/google"):
        check.run(args)


@pytest.mark.parametrize("cpus", [None, 2])
def test_packaged_guest_keeps_the_host_isolated_and_never_stages_candidate_files(tmp_path, monkeypatch, cpus):
    blob = tmp_path / "fixture"
    blob.write_bytes(b"local")
    digest = hashlib.sha256(blob.read_bytes()).hexdigest()
    monkeypatch.setattr(check, "PINS", dict(node=digest, runtime=digest, standard=digest))
    monkeypatch.setattr(check, "release_inputs", lambda *args: {"server/test.tar.gz": (blob, digest)})
    sent = {}

    class Capture(BytesIO):
        def close(self):
            sent["tar"] = self.getvalue()
            super().close()

    class Docker:
        def __init__(self, command, *, stdin):
            assert stdin == subprocess.PIPE
            sent["argv"] = command
            self.stdin = Capture()

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def wait(self):
            return 0

    monkeypatch.setattr(subprocess, "Popen", Docker)
    options = SimpleNamespace(setup=None, edition="standard", release=tmp_path, offline=blob, node=blob,
                              runtime=blob, ubuntu_image="sha256:" + "2" * 64, candidate=None)
    if cpus is not None:
        options.cpus = cpus
    check.run(options)
    switches = sent["argv"][2:sent["argv"].index(options.ubuntu_image)]
    assert {"--network=none", "--read-only", "--user=1000:1000", "--cap-drop=ALL",
            "--security-opt=no-new-privileges", "--pull=never", f"--cpus={cpus or 3}"} <= set(switches)
    assert sent["argv"][-2:] == ["standard", "R10.49.19"]
    assert not any(arg.startswith(("-p", "-v", "--publish", "--volume", "--mount", "--privileged"))
                   for arg in switches)
    with tarfile.open(fileobj=BytesIO(sent["tar"])) as archive:
        assert set(archive.getnames()) == {"server/test.tar.gz", "offline/standard/ubuntu-amd64.zip",
                                           "runtime.tar", "node.tgz", "inputs", "check.py",
                                           "ubuntu_portal_sessions.py"}


@pytest.mark.parametrize("mismatch", [None, "candidate", "action", "component", "resolution", "runtime"])
def test_packaged_verification_never_repairs_the_installer(tmp_path, monkeypatch, mismatch):
    root = tmp_path / "installed"
    web = root / "source/web"
    node = "/local/node"
    evidence = []

    def verify(path, state):
        assert path == root and state == dict(web_runtime_sha256="build", source_manifest={"pin": "release"})
        evidence.append("runtime")
        if mismatch == "runtime":
            raise ValueError("unverified")

    def command(argv, **kwargs):
        if argv[0] == node:
            assert kwargs["cwd"] == web
            evidence.append("resolution")
            return "wrong" if mismatch == "resolution" else str(web / "node_modules/next/dist/compiled/semver/index.js")
        assert argv[3] == "verify" and "apply" not in argv
        evidence.append("verify")
        return json.dumps(dict(ok=True, action="apply" if mismatch == "action" else "verify", status="verified",
                               replacement=dict(component="old" if mismatch == "component" else "semver@7.8.6",
                                                files_sha256={}),
                               provenance_sha256="tampered" if mismatch == "candidate" else check.VENDOR_PROOF))

    deploy = SimpleNamespace(verify_installed_web=verify, web_environment=lambda _: {})
    monkeypatch.setattr(check.subprocess, "check_output", command)
    if mismatch:
        with pytest.raises(ValueError):
            check.installed_vendor(root, deploy, {"pin": "release"}, "build", node)
    else:
        result = check.installed_vendor(root, deploy, {"pin": "release"}, "build", node)
        assert result["automatic"] and result["node_loaded"]
        assert evidence == ["runtime", "verify", "resolution"]


def test_detailed_error_only_required_for_current_release():
    error = {"error": "RunnerImageAvailabilityError"}
    old = SimpleNamespace(returncode=1, stdout=json.dumps(error))
    assert sessions.grader_failure(old, False) is None
    with pytest.raises(ValueError):
        sessions.grader_failure(old, True)
    error.update(code="runner_image_runtime_unavailable", message="Docker 또는 Podman 실행 상태를 확인하세요.")
    current = SimpleNamespace(returncode=1, stdout=json.dumps(error))
    assert sessions.grader_failure(current, True) == error["code"]
    current.returncode = 0
    with pytest.raises(ValueError):
        sessions.grader_failure(current, True)


def _portal_evidence(edition, version="R10.49.29"):
    tool, index = {
        "R10.49.29": (check.PORTAL_COMPARE, check.PORTAL_INDEX),
        "R10.49.30": (check.FEEDBACK_COMPARE, check.FEEDBACK_INDEX),
    }[version]
    kit = "1" * 64
    report = dict(kit_sha256=kit, release=version, scope=edition + "/ubuntu-amd64",
                  transfer_sha256=check.PINS[edition], report_sha256=index, review=list(range(32)),
                  passed=True, license_review_complete=False, production_approved=False)
    raw = (json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()
    record = dict(comparison=report, comparison_report_sha256=hashlib.sha256(raw).hexdigest(),
                  comparison_tool_sha256=tool, edition=edition, kit_sha256=kit,
                  release=version, transfer={"sha256": check.PINS[edition]}, os="Ubuntu 24.04.5 LTS",
                  architecture="x86_64", physical_host=False, external_network=False,
                  docker_grading=False, google_external_auth_tested=False, production_approved=False)
    return record, raw


@pytest.mark.parametrize("edition", ["standard", "google"])
@pytest.mark.parametrize("version", ["R10.49.29", "R10.49.30"])
def test_ubuntu_reports_preserve_only_original_result_and_guest_comparison(tmp_path, edition, version):
    output = tmp_path / "evidence"
    record, raw = _portal_evidence(edition, version)
    result = json.dumps(record).encode() + b"\n"
    log = BytesIO(b"irrelevant installation output\n" * 20000 + result)
    check.save_inspection(log, output, edition, record["kit_sha256"], version)
    assert (output / "result.json").read_bytes() == result
    assert (output / "report.json").read_bytes() == raw
    assert len(list(output.iterdir())) == 2
    with pytest.raises(FileExistsError):
        check.save_inspection(log, output, edition, record["kit_sha256"], version)


@pytest.mark.parametrize("change", ["tool", "index", "sha", "kit", "edition", "report", "network", "version", "empty"])
@pytest.mark.parametrize("version", ["R10.49.29", "R10.49.30"])
def test_ubuntu_never_records_unverified_or_mixed_results(tmp_path, change, version):
    output = tmp_path / "evidence"
    record, _ = _portal_evidence("standard", version)
    if change == "tool":
        record["comparison_tool_sha256"] = check.PORTAL_COMPARE if version == "R10.49.30" else check.FEEDBACK_COMPARE
    elif change == "index":
        report = record["comparison"]
        report["report_sha256"] = check.PORTAL_INDEX if version == "R10.49.30" else check.FEEDBACK_INDEX
        # Even a consistent guest log and report must use the selected release's review index.
        raw = (json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()
        record["comparison_report_sha256"] = hashlib.sha256(raw).hexdigest()
    elif change == "sha":
        record["comparison_report_sha256"] = "0" * 64
    elif change == "kit":
        record["kit_sha256"] = "9" * 64
    elif change == "edition":
        record["edition"] = "google"
    elif change == "report":
        record["comparison"]["passed"] = False
    elif change == "network":
        record["external_network"] = True
    elif change == "version":
        record["release"] = "R10.49.28"
    log = BytesIO(b"" if change == "empty" else json.dumps(record).encode() + b"\n")
    with pytest.raises(ValueError):
        check.save_inspection(log, output, "standard", "1" * 64, version)
    assert not output.exists()


@pytest.mark.parametrize("version,compare", [("R10.49.28", True), ("R10.49.29", False), ("R10.49.30", False)])
def test_ubuntu_output_requires_portal_pair_before_starting_docker(monkeypatch, tmp_path, version, compare):
    monkeypatch.setattr(check, "delivery_inputs", lambda *a: ({}, {}, version))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: pytest.fail("started Docker"))
    args = SimpleNamespace(ubuntu_image="sha256:" + "1" * 64, delivery=tmp_path, setup=None, candidate=None,
                           compare=tmp_path if compare else None, edition="standard", output=tmp_path / "new")
    with pytest.raises(ValueError, match="--output requires"):
        check.run(args)
    assert not args.output.exists()


@pytest.mark.parametrize("new_path", ["existing", "symlink", "missing"])
def test_ubuntu_output_rejects_ambiguous_destination_before_docker(tmp_path, monkeypatch, new_path):
    current = tmp_path.resolve()
    output = current / "evidence"
    if new_path == "existing":
        output.mkdir()
    elif new_path == "symlink":
        alias = current / "alias"
        try:
            alias.symlink_to(current, target_is_directory=True)
        except PermissionError:
            if sys.platform == "win32":
                pytest.skip("This account cannot create symbolic links on Windows")
            raise
        output = alias / "evidence"
    else:
        output = output / "missing"
    monkeypatch.setattr(check, "delivery_inputs", lambda *a: ({}, {}, "R10.49.29"))
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("started Docker"))
    args = SimpleNamespace(ubuntu_image="sha256:" + "1" * 64, delivery=current, setup=None, candidate=None,
                           compare=current, edition="standard", output=output)
    with pytest.raises((ValueError, FileNotFoundError)):
        check.run(args)


@pytest.mark.parametrize("exit_code", [0, 1])
@pytest.mark.parametrize("version", ["R10.49.29", "R10.49.30"])
def test_host_capture_only_after_successful_guest_exit(tmp_path, monkeypatch, exit_code, version):
    root = tmp_path.resolve()
    blob = root / "input"
    blob.write_bytes(b"local fixture")
    digest = hashlib.sha256(blob.read_bytes()).hexdigest()
    monkeypatch.setattr(check, "PINS", dict(node=digest, runtime=digest, standard=digest))
    monkeypatch.setattr(check, "delivery_inputs", lambda *a: (
        {"server/standard/Autograde-Institution-Python.tar.gz": (blob, digest)}, {}, version))
    record, _ = _portal_evidence("standard", version)
    report = record["comparison"]
    report["kit_sha256"] = record["kit_sha256"] = digest
    raw = (json.dumps(report, sort_keys=True, ensure_ascii=False, indent=2) + "\n").encode()
    record["comparison_report_sha256"] = hashlib.sha256(raw).hexdigest()

    class Docker:
        def __init__(self, command, *, stdin, stdout):
            assert "--network=none" in command and "--read-only" in command
            assert command[-2:] == ["standard", version]
            self.stdin = BytesIO()
            self.stdout = stdout

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def wait(self):
            self.stdout.write(b"portal build\n" + json.dumps(record).encode() + b"\n")
            return exit_code

    monkeypatch.setattr(subprocess, "Popen", Docker)
    args = SimpleNamespace(ubuntu_image="sha256:" + "1" * 64, delivery=blob, setup=None, candidate=None,
                           compare=root, edition="standard", output=root / "recorded", offline=blob,
                           node=blob, runtime=blob)
    if exit_code:
        with pytest.raises(ValueError, match="verification failed"):
            check.run(args)
        assert not args.output.exists()
    else:
        check.run(args)
        assert (args.output / "report.json").read_bytes() == raw
        assert json.loads((args.output / "result.json").read_bytes()) == record
