"""Check the selected server with an emulated amd64 grader, then restore on Ubuntu amd64.

Non-destructive local QA only. The Docker client and web publishing run on
the host. The isolated grader is the exact linux/amd64 manifest. The Ubuntu
guest starts the restored API on loopback without any Docker daemon access.
This is not a native CPU performance or installation-readiness test.

For --target 48, 49 or 50 supply the matching Ubuntu field ZIP and an independent
--field-sha256. Both editions come from that ZIP. An optional --server
directory must contain byte-identical copies of both portal archives.
"""
from __future__ import annotations

import argparse
from contextlib import contextmanager
from hashlib import file_digest, sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import re
import secrets
import subprocess
import sys
import tarfile
from tempfile import TemporaryDirectory, TemporaryFile
from zipfile import Path as ZipPath, ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
WHEEL = "school_autograde-0.1.0-py3-none-any.whl"
WHEEL_DIGEST = {
    45: "0b8a6b29d68b5f1df46af48b79c07f9620d901f4443e4b5e35de0f74036dcfba",
    46: "1a0dce30e0151f4b76f7b778a5b13640d63b460fe30e908a590e954b1236785f",
    48: "15c3be2ebbc0244b729aac95c95641c85bb238e5f02f00a8b8bb0c44cd157596",
    49: "7aecbbae6bbf926d72d8a2a197ca0c4c1f34d53030c38759aa7163324dc3d231",
    50: "838068dc9a27c7eb5954b81b8163c64a2d951645ae93a75860b90400c1d70765",
}
PORTAL_TARGETS = (48, 49, 50)
MANIFEST = "4427763a1ba36f5aa8f656a03e5d00f3b8d61f5dd950c73df6c14f8c7640f8ab"
TAR = "b66ec3bbadb76b01979091e70db5c977abd24616f6d6733512af3396a44e8567"
ROOM = "7eacb62ef4a36fbbe7f25d399c46b5e850f8ca6eceb429d34905ea865a201c9d"
ORIGINAL = b"docker.io/library/autograde-kit-python-312-4427763a1ba36f5a:offline"


def amd_inputs(field, runtime):
    import check_quiz_vendor_ubuntu as prev
    with field.open("rb") as stream:
        with ZipFile(stream) as z:
            candidate = z.getinfo("Autograde-Ubuntu-Field-R10.49.44/amd64/Autograde-Ubuntu-Field-R10.49.44-amd64.zip")
            assert candidate.file_size == 68462766
            data = z.read(candidate)
    assert sha256(data).hexdigest() == ROOM
    with ZipFile(BytesIO(data)) as z:
        with ZipFile(BytesIO(z.read("grader.pyz"))) as grader:
            image = grader.read("python.tar")
    assert sha256(image).hexdigest() == TAR
    offline = prev.checked(field, prev.PINS["google.zip"])
    files = {"runtime.tar": prev.checked(runtime, prev.PINS["runtime.tar"])}
    with ZipFile(BytesIO(offline)) as z:
        for name in z.namelist():
            if re.fullmatch(r"wheels/[a-zA-Z0-9._+-]+\.whl", name):
                files[name] = z.read(name)
    assert len(files) == 26
    return image, files


def portal_inputs(field, expected, runtime, server=None, *, target=48):
    """Authenticate both portal editions and all guest inputs before contacting Docker."""
    from scripts import build_portal_room as room, ubuntu_prepare_4927 as prep
    from scripts.ubuntu_publication_archive import checked
    import check_quiz_vendor_ubuntu as prev

    if target not in PORTAL_TARGETS:
        raise ValueError("Unexpected portal field release")
    selected, release = room.TARGETS[target]
    if not re.fullmatch("[0-9a-f]{64}", expected or ""):
        raise ValueError(f"Expected an independent SHA-256 for the R10.49.{target} Ubuntu field ZIP")
    if release.VERSION != f"R10.49.{target}" or selected.version != release.VERSION:
        raise ValueError("Unexpected portal field release")
    cpu = selected.kits["amd64"]
    editions = {}
    with prep.offline._input(prep.location(field), 600 << 20) as stream:
        if file_digest(stream, "sha256").hexdigest() != expected:
            raise ValueError("Ubuntu field ZIP SHA-256 mismatch")
        stream.seek(0)
        with ZipFile(stream) as outer:
            root = ZipPath(outer, selected.name + "/")
            payload = checked(root / "amd64" / (selected.name + "-amd64.zip"), cpu, 72 << 20)
            python = prev.checked(runtime, prev.PINS["runtime.tar"])
            with ZipFile(BytesIO(payload)) as inner:
                kit = ZipPath(inner)
                grader = checked(kit / "grader.pyz", prep.grader.GRADERS["amd64"], 64 << 20)
                with ZipFile(BytesIO(grader)) as archive:
                    image = checked(ZipPath(archive, "python.tar"), TAR, 64 << 20)
                runner = checked(kit / "QA3.pyz", room.issued.field.runner_hash(target), 2 << 20)
                for edition, pin in release.ARCHIVES.items():
                    name = edition + ".tar.gz"
                    data = checked(kit / "server" / name, pin, 12 << 20)
                    if server is not None:
                        prep.pinned(server / name, pin, 12 << 20)
                    locks = prep.locks(data, runner, edition)
                    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as tar:
                        prefix = "Autograde-Institution-Python/source/release/"
                        lab = tar.extractfile(prefix + "Autograde-Python-Lab.zip").read()
                        if sha256(tar.extractfile(prefix + WHEEL).read()).hexdigest() != WHEEL_DIGEST[target]:
                            raise ValueError(f"Unexpected {selected.version} wheel")
                    bundle = checked(root / "offline" / edition / "ubuntu-amd64.zip",
                                     prep.BUNDLES[edition], 120 << 20)
                    files = {"runtime.tar": python}
                    with ZipFile(BytesIO(bundle)) as offline:
                        for package in prep.offline.dependencies(locks, "ubuntu-amd64")[0]:
                            if package.member.startswith("wheels/"):
                                wheel = offline.read(package.member)
                                package.verify(wheel)
                                files[package.member] = wheel
                    editions[edition] = data, lab, pin, files
    evidence = dict(field_sha256=expected, amd64_kit_sha256=cpu, offline_sha256=prep.BUNDLES,
                    grader_tar_sha256=TAR, runtime_sha256=prev.PINS["runtime.tar"])
    if target in (49, 50):
        evidence["runner_sha256"] = sha256(runner).hexdigest()
    return image, editions, evidence


def private_tag(archive, name):
    """Only change the import alias. The signed-off manifest, config and all layers stay byte-identical."""
    assert re.fullmatch(r"autograde-smoke-[a-f0-9]{24}", name)
    assert sha256(archive).hexdigest() == TAR
    tag = ("docker.io/library/" + name + ":offline").encode()
    result = BytesIO()
    with tarfile.open(fileobj=BytesIO(archive)) as src, tarfile.open(fileobj=result, mode="w") as dst:
        for info in src:
            if not info.isfile():
                assert info.isdir()
                dst.addfile(info)
                continue
            data = src.extractfile(info).read()
            if info.name in ("index.json", "manifest.json"):
                assert data.count(ORIGINAL) == 1
                data = data.replace(ORIGINAL, tag)
                info.size = len(data)
            dst.addfile(info, BytesIO(data))
    return result.getvalue()


@contextmanager
def grader(docker, archive):
    name = "autograde-smoke-" + secrets.token_hex(12)
    tag = name + ":offline"
    image = "docker.io/library/" + name + "@sha256:" + MANIFEST

    def run(*args, data=None):
        return subprocess.run([*docker, *args], input=data, stdout=subprocess.PIPE,
                              check=True, timeout=120).stdout.decode().strip()

    def present():
        return run("image", "ls", "--all", "--quiet", "--no-trunc", "--filter", "reference=" + tag)

    assert not present()
    try:
        run("image", "load", "--quiet", data=private_tag(archive, name))
        assert present() == "sha256:" + MANIFEST
        assert run("image", "inspect", image, "--format", "{{.Os}}/{{.Architecture}}") == "linux/amd64"
        probe = run("run", "--rm", "--platform=linux/amd64", "--pull=never", "--network=none",
                    "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                    "--user=65534:65534", "--pids-limit=32", "--memory=256m", "--cpus=1",
                    "--log-driver=none", image, "python3", "-ISB", "-c",
                    "import platform;print(platform.machine(),platform.python_version())")
        assert probe == "x86_64 3.12.14", probe
        print("Grader verified", probe, file=sys.stderr, flush=True)
        yield image
    finally:
        if present() == "sha256:" + MANIFEST:
            run("image", "rm", tag)
        assert not present()


def check_review_returns(teacher, base, assignment, answers):
    """Revisit both submissions from the comparison using visible .50 controls."""
    from urllib.parse import parse_qsl, urlencode, urlsplit
    from playwright.sync_api import expect

    compare = teacher.url
    current, separator, previous_id = compare.partition("/compare/")
    assert separator and current.startswith(base + "/submissions/bsub_")
    previous = base + "/submissions/" + previous_id
    suffix = "?" + urlencode({"assignment_id": assignment, "status": "published", "sort": "student"})
    parent = teacher.locator("main [data-parent-link]")
    for label, receipt, role in (("이전 코드와 피드백", previous, "negative"),
                                 ("현재 코드와 피드백", current, "solution")):
        assert teacher.goto(compare + suffix).ok
        teacher.get_by_role("link", name=label, exact=True).click()
        expect(teacher).to_have_url(receipt + suffix)
        teacher.locator("#review-files").get_by_role("link", name="main.py", exact=True).click()
        expect(teacher).to_have_url(receipt + "/files/0" + suffix + "#review-source")
        with teacher.expect_download() as download:
            teacher.locator("#review-source").get_by_role("link", name="원본 다운로드", exact=True).click()
        assert download.value.path().read_bytes() == answers[role].encode()
        parent.click()
        expect(teacher).to_have_url(receipt + suffix)
        expect(parent).to_have_attribute("href", urlsplit(base).path + "/submissions" + suffix)
        parent.click()
        # The server normalizes the listing's query order. Compare the full
        # parameter list, including duplicate and empty values, by meaning.
        returned = urlsplit(teacher.url)
        assert returned._replace(query="").geturl() == base + "/submissions"
        assert sorted(parse_qsl(returned.query, keep_blank_values=True)) == sorted(parse_qsl(suffix[1:]))
    return {"teacher_source_downloads": 2, "teacher_review_returns": 2}


def lesson(site, lab, image, scratch, target):
    sys.path[:0] = [str(site), str(ROOT / "scripts"), str(HERE)]
    import check_score_catalog as quiz
    from check_workbook_portal import open_teacher
    import demo_python_class as demo
    import autograde
    from autograde import python_lab_browser
    from autograde.deployment_backup import create_snapshot
    from autograde.settings import AppPaths
    from playwright.sync_api import sync_playwright

    assert Path(autograde.__file__).resolve().is_relative_to(site)
    paths = AppPaths(scratch / "data").ensure()
    resource = paths.root / "python-lab" / python_lab_browser.PAGE
    resource.parent.mkdir()
    resource.write_bytes(python_lab_browser.read_template(lab, packaged=True))
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as chrome:
        offline, overlap = quiz.offline_zips(chrome, quiz.TEACHING)
        lessons = list(quiz.lessons_from(offline["buffer"]))
        with demo._serve_demo(paths, image, "docker") as session:
            web, api, course, _, pins, admin, _ = session
            teacher, base, errors = open_teacher(session, chrome)
            receipt = quiz.review(teacher, base, session, offline, overlap, lessons, scratch)
            first = quiz.publish_and_submit_first(teacher, session, receipt, lessons[1])
            _, assignment, before, _ = first
            result = quiz.resubmit_and_check(teacher, base, session, lessons[1], scratch, *first)
            if target == 50:
                result.update(check_review_returns(teacher, base, assignment, lessons[1][3]))
            assert not errors
            teacher.context.close()
            with admin.state._connection() as db:
                ids = list(db.execute("SELECT submission_id,runner_image FROM bundle_submission_receipts ORDER BY rowid"))
                assert len(ids) == 2 and ids[0][0] == before and all(row[1] == image for row in ids)
                latest = ids[1][0]
    vault = scratch / "backups"
    vault.mkdir(mode=0o700)
    snapshot = create_snapshot(paths, vault, release_id="quiz-amd64")
    state = dict(image=image, course=course, pins=pins, assignment=assignment, first=before, latest=latest,
                 target=str(paths.root), digest=snapshot["sha256"], starter=lessons[1][2]["main.py"])
    (scratch / "case.json").write_text(json.dumps(state))
    (scratch / "host.json").write_text(json.dumps(result))
    Path(snapshot["archive"]).rename(scratch / "backup.tar.gz")
    print("Host classroom verified", result["submissions"], file=sys.stderr, flush=True)


BOOT = """
set -euo pipefail
umask 077
cd /tmp
tar xf -
sha256sum --quiet -c inputs
mkdir tools home
tar xf runtime.tar -C tools
export HOME=/tmp/home PATH=/tmp/tools/bin:/usr/bin:/bin LANG=C.UTF-8
python3.12 -IB -m pip --isolated --no-cache-dir --disable-pip-version-check install --no-index --no-compile --target site \
    --find-links wheels --require-hashes -r server-requirements.txt >&2
python3.12 -IB -m pip --isolated --no-cache-dir --disable-pip-version-check install --no-index --no-compile --target app \
    --no-deps school_autograde-0.1.0-py3-none-any.whl >&2
exec python3.12 -ISB guest.py --guest
"""


@contextmanager
def student_review(paths, demo):
    """Exercise the two student HTTP adapters only. Never fake a container engine."""
    from contextlib import ExitStack
    from threading import Thread
    from autograde.platform_service import StudentPlatformService

    state = demo.PlatformStateStore(paths.database)
    courses = demo.CourseAdminService(state)
    secret = demo.create_or_load_auth_secret(paths.platform_auth_secret)
    with ExitStack() as stack:
        web, api = [stack.enter_context(demo.create_server(("127.0.0.1", 0), None)) for _ in range(2)]
        def factory(course):
            service = StudentPlatformService(state=state, server_secret=secret, course_key=course,
                                             public_base_url=api.public_base_url,
                                             bundle_store=demo.BundleStore(paths.bundles))
            return service, None

        services = demo.CourseRuntimeRegistry(courses, factory)
        demo.configure_course_deletion(paths, courses, services)
        web.facade = demo.CoursePortal(services, secret, web.public_base_url, api.public_base_url, courses=courses)
        api.facade = demo.CourseAPI(services, secret, courses=courses)
        for server in (web, api):
            thread = Thread(target=server.serve_forever, daemon=True)
            thread.start()
            stack.callback(thread.join, 5)
            stack.callback(server.shutdown)
        yield web, api, courses


def verify_guest():
    # Do not make any Docker calls inside this disposable networkless guest.
    assert platform.machine() == "x86_64" and platform.python_version() == "3.12.14"
    distro = platform.freedesktop_os_release()
    assert distro["ID"] == "ubuntu" and distro["VERSION_ID"] == "24.04"
    assert Path.cwd() == Path("/tmp") and os.getuid() == 1000 and not Path("/var/run/docker.sock").exists()
    site = Path("/tmp/site")
    sys.path[:0] = ["/tmp/app", str(site), "/tmp"]
    import demo_python_class as demo
    from autograde import backup_integrity
    from autograde.deployment_backup import create_snapshot, restore_snapshot, rehearse_restore
    import cryptography.hazmat.bindings._rust as binding

    assert Path(backup_integrity.__file__).resolve().is_relative_to("/tmp/app")
    assert Path(binding.__file__).resolve().is_relative_to(site)
    meta = json.loads(Path("case.json").read_bytes())
    root = Path(meta["target"])
    root.parent.mkdir(mode=0o700, parents=True)
    backup = Path("backup.tar.gz").absolute()
    params = dict(sha256=meta["digest"], compare_data_root=Path("previous").absolute())
    dry_run = rehearse_restore(backup, **params)
    assert dry_run["offline_checks_passed"] and not dry_run["restored"] and not root.exists()
    checks = dry_run["checks"]
    assert checks["assignments"] == 1 and checks["submission_receipts"] == 2
    assert all(checks[k + "_history_compared"] for k in ("submission", "assignment", "identity", "closure", "seat"))
    restored = restore_snapshot(backup, root, **params)
    assert restored["restored"] and restored["checks"] == checks
    paths = demo.AppPaths(root)
    course, pins = meta["course"], meta["pins"]
    # A disconnected host must never silently grade on its own processor.
    try:
        with demo._serve_demo(paths, meta["image"], "docker", restored=(course, pins)):
            raise AssertionError("Full deployment accepted a nonexistent container engine")
    except demo.RunnerImageAvailabilityError as exc:
        assert exc.code == "runner_image_runtime_unavailable"
    with student_review(paths, demo) as (web, api, courses):
        client = demo.connect(web, api, course, "990001", pins["990001"], meta["assignment"],
                              starter_source=meta["starter"].encode())
        old = client.request("/v1/submissions/" + meta["first"] + "/result")["result"]
        fresh = client.request("/v1/submissions/" + meta["latest"] + "/result")["result"]
        assert old["score"] == 60 and fresh["score"] == 100 and fresh["previous_best"]["score"] == 60
        assert fresh["previous_best"]["submission_id"] == meta["first"]
        failed = [case for case in old["rubric"].values() if case["status"] == "failed"]
        assert len(failed) == 2 and all(case["hint"] for case in failed)
        peer = demo.connect(web, api, course, "990002", pins["990002"], meta["assignment"],
                            starter_source=meta["starter"].encode())
        for sid in (meta["latest"], meta["first"]):
            peer.request("/v1/submissions/" + sid + "/result", expected=(403, 404))
        for user in (client, peer):
            user.request("/v1/sessions/current", method="DELETE", expected=(204,))
    preview = courses.privacy_archive_preview(course)
    ids = [meta[name].encode() for name in ("first", "latest")]
    assert all(marker in paths.database.read_bytes() for marker in ids)
    courses.set_status(course, "archived", expected_state=preview["expected_state"])
    assert courses.archive_status(course)["cleanup_status"] == "complete"
    assert not any(marker in paths.database.read_bytes() for marker in ids)
    directory = Path("sanity").absolute()
    directory.mkdir(mode=0o700)
    clean = create_snapshot(paths, directory, release_id="quiz-amd64")
    with tarfile.open(clean["archive"], "r:gz") as package:
        for item in package:
            if item.isfile():
                data = package.extractfile(item).read()
                assert not any(marker in data for marker in ids)
    print(json.dumps(dict(os=distro["PRETTY_NAME"], architecture=platform.machine(), python=platform.python_version(),
                          network="none", host_mounts=0, docker_socket=False, grading_in_guest=False, missing_runtime_refused=True,
                          restored=True, receipt_count=checks["submission_receipts"], redownload=True,
                          scores=[old["score"], fresh["score"]], previous_best=fresh["previous_best"]["score"],
                          failed_cases_with_hints=len(failed), peer_refusals=2, submission_ids_erased=True,
                          post_closure_backup_scanned=True, logout=True)))


def replay(docker, dependencies, archive, scratch, target):
    import check_quiz_vendor_ubuntu as prev
    files = {**dependencies, "guest.py": Path(__file__).read_bytes(),
             "demo_python_class.py": (ROOT / "scripts/demo_python_class.py").read_bytes()}
    with tarfile.open(archive, "r:gz") as release:
        for name in (WHEEL, "server-requirements.txt"):
            files[name] = release.extractfile("Autograde-Institution-Python/source/release/" + name).read()
    assert sha256(files[WHEEL]).hexdigest() == WHEEL_DIGEST[target]
    files["case.json"] = (scratch / "case.json").read_bytes()
    files["backup.tar.gz"] = (scratch / "backup.tar.gz").read_bytes()
    files["inputs"] = "".join(f"{sha256(data).hexdigest()}  {name}\n" for name, data in files.items()).encode()
    command = [*docker, *prev.OPTIONS, "-i", "--log-driver=none", "--memory=2g",
               "--tmpfs=/tmp:rw,nosuid,nodev,exec,size=1g,mode=1777",
               "--tmpfs=/private:rw,nosuid,nodev,noexec,size=128m,mode=1777",
               "--entrypoint=/bin/bash", prev.UBUNTU, "-ec", BOOT]
    with TemporaryFile() as stream:
        with tarfile.open(mode="w|", fileobj=stream) as staged:
            for name, data in files.items():
                info = tarfile.TarInfo(name)
                info.size = len(data)
                info.mode = 0o600
                staged.addfile(info, BytesIO(data))
            staged.add(scratch / "data", arcname="previous")
        stream.seek(0)
        result = subprocess.run(command, stdin=stream, stdout=subprocess.PIPE, timeout=240, check=True)
        return json.loads(result.stdout)


def run(args):
    sys.path[:0] = [str(HERE), str(ROOT / "scripts"), str(ROOT)]
    import check_quiz_vendor_ubuntu as prev
    import build_bicycle_institution as provider
    if args.target in PORTAL_TARGETS:
        archive, editions, evidence = portal_inputs(args.field, args.field_sha256, args.runtime, args.server,
                                                   target=args.target)
    else:
        if args.target == 46:
            import build_fast_classroom as release
        else:
            import build_quiz_recovery_institution as release
        archive, dependencies = amd_inputs(args.field, args.runtime)
        editions = {edition: (*release.read_verified(args.server, edition), dependencies)
                    for edition in release.ARCHIVES}
        evidence = {}

    assert sys.platform == "darwin" and platform.machine() == "arm64"
    docker = prev.engine()
    os.environ.update(DOCKER_HOST=docker[-1], DOCKER_DEFAULT_PLATFORM="linux/amd64")
    results = {}
    with grader(docker, archive) as image:
        for edition, (data, lab, pin, dependencies) in editions.items():
            with TemporaryDirectory(prefix="ag-quiz-amd64-", dir="/private/tmp") as temp:
                work = Path(temp).resolve()
                media = work / (edition + ".tar.gz")
                media.write_bytes(data)
                workbook = work / "lab.zip"
                workbook.write_bytes(lab)
                with provider.installed_site(provider.builder(), media, args.wheelhouse) as (site, _):
                    subprocess.run([sys.executable, "-IB", __file__, "--lesson", str(site), str(workbook),
                                    image, str(work), str(args.target)], cwd=work, check=True, timeout=240)
                result = json.loads((work / "host.json").read_bytes())
                guest = replay(docker, dependencies, media, work, args.target)
                assert guest["scores"] == result["submissions"]
                results[edition] = dict(archive=pin, host=result, ubuntu=guest)
                print(edition, "verified", file=sys.stderr, flush=True)
            assert not work.exists()
    assert all(results["standard"][key] == results["google"][key] for key in ("host", "ubuntu"))
    return dict(release=f"R10.49.{args.target}", synthetic=True, ok=True, production_approved=False, trial=True,
                emulated=True, native_amd64_tested=False, external_google_account_tested=False,
                grading_manifest="sha256:" + MANIFEST, grading_platform="linux/amd64", grader_probe="x86_64 3.12.14",
                browser_host="macOS arm64", ubuntu_image=prev.UBUNTU, installer_wheel_sha256=WHEEL_DIGEST[args.target],
                temporary_grader_tag_removed=True, temporary_classes_removed=True, editions=results, **evidence)


if __name__ == "__main__":
    if sys.version_info[:2] != (3, 12) or not sys.flags.isolated or not __debug__:
        raise RuntimeError("Use CPython 3.12 -IB with assertions enabled")
    os.umask(0o077)
    if sys.argv[1:] == ["--guest"]:
        verify_guest()
    elif sys.argv[1:2] == ["--lesson"]:
        site, lab, image, directory, target = sys.argv[2:]
        lesson(Path(site), Path(lab), image, Path(directory), int(target))
    else:
        parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
        parser.add_argument("--server", type=Path, help="Server directory (optional cross-check for .48 to .50)")
        parser.add_argument("--target", type=int, choices=tuple(WHEEL_DIGEST), default=45)
        parser.add_argument("--wheelhouse", type=Path, required=True, help="macOS arm64 offline wheel directory")
        parser.add_argument("--field", type=Path, required=True, help="Matching .48 to .50 Ubuntu field ZIP, else .44")
        parser.add_argument("--field-sha256", help="Independently verified SHA-256 of the .48 to .50 field ZIP")
        parser.add_argument("--runtime", type=Path, required=True, help="Reviewed x86-64 CPython 3.12.14 tarball")
        args = parser.parse_args()
        if args.target in PORTAL_TARGETS:
            if not re.fullmatch("[0-9a-f]{64}", args.field_sha256 or ""):
                parser.error(f"--target {args.target} requires --field-sha256 with 64 lowercase hex digits")
        elif args.server is None or args.field_sha256 is not None:
            parser.error("For .45 and .46 supply --server and omit --field-sha256")
        print(json.dumps(run(args), indent=2, sort_keys=True, ensure_ascii=False))
