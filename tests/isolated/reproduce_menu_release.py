"""Rebuild .52 through .55 servers from issued source under independent package pins."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import posixpath
import re
import shutil
import sys
import tarfile
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts import build_python_institution as kit
from scripts.build_cohort_receiving import _read
from scripts.portal_update import access_release, account_release, fit_release, menu_release, ops_release

OLD_SUMS = "24ae6ac9a880dfd654c075d8d49da0d75d95f6a3e6fd3f5fd2eb7e9c66fe400e"
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"
DOCUMENTS = {"README.md", "web/README.md"}
MENU = {"src/autograde/instructor_browser.py", "src/autograde/instructor_design.py",
        "src/autograde/web_tokens.css", "web/src/components/InstructorUI.tsx",
        "web/src/components/instructor-ui.module.css", "web/tests/instructor-dashboard.test.ts"}
ACCESS = {"web/src/components/InstructorUI.tsx", "web/src/components/instructor-ui.module.css",
          "web/src/components/portal-location.module.css"}
ADDED = {"web/tests/navigation-shell.test.ts"}
FIT = {"src/autograde/instructor_browser.py", "src/autograde/web_tokens.css",
       "web/src/components/InstructorUI.tsx", "web/src/components/PortalLocation.tsx",
       "web/src/components/portal-location.module.css", "web/src/features/student/StudentPortal.tsx",
       "web/tests/student-course-login.test.ts"}
ACCOUNT = {"scripts/deploy/deploy.py", "src/autograde/instructor_account_web.py",
           "src/autograde/instructor_navigation.py", "src/autograde/instructor_sessions.py",
           "src/autograde/operations_portal.py", "src/autograde/platform_http.py"}
RELEASES = {52: (ops_release, OLD_SUMS, menu_release),
            53: (menu_release, menu_release.SUMS_PIN, access_release),
            54: (access_release, access_release.SUMS_PIN, fit_release),
            55: (fit_release, fit_release.SUMS_PIN, account_release)}
CHANGES = {52: MENU, 53: ACCESS, 54: FIT, 55: ACCOUNT}
ADDITIONS = {53: ADDED, 55: {"src/autograde/instructor_account_history.py"}}
SIZES = {51: 432, 52: 432, 53: 433, 54: 433, 55: 434}


def pinned(folder, edition, metadata, expected, media=None):
    name = f"Autograde-Compact-{edition}-macos-arm64.zip"
    if media is not None:
        from issued_compact import issued
        body = issued(media, int(metadata.VERSION.split(".")[-1]), name)
        return server_bytes(body, metadata, edition)
    data = _read(folder / "SHA256SUMS", 4096)
    assert sha256(data).hexdigest() == expected
    pins = dict(reversed(row.split("  ")) for row in data.decode().splitlines())
    body = _read(folder / name, 160 << 20)
    assert sha256(body).hexdigest() == pins[name]
    return server_bytes(body, metadata, edition)


def server_bytes(body, metadata, edition):
    with ZipFile(BytesIO(body)) as z:
        data = z.read("server.tar.gz")
    assert sha256(data).hexdigest() == metadata.ARCHIVES[edition]
    return data


def inspect(tar):
    """Compare each member to the receipt, including documents outside the source list."""
    ns = kit.NAME + "/"
    names = set(tar.getnames())
    assert len(names) == len(tar.getnames())
    assert all(f.isfile() and f.name.startswith(ns) for f in tar)
    # Read compressed members in archive order to avoid repeatedly seeking
    # back to the beginning of the gzip stream.
    files = {entry.name[len(ns):]: sha256(tar.extractfile(entry).read()).hexdigest()
             for entry in tar if entry.name != ns + "SHA256SUMS"}
    sums = "".join(f"{files[n]}  {n}\n" for n in sorted(files))
    assert sums == tar.extractfile(ns + "SHA256SUMS").read().decode()
    manifest = json.load(tar.extractfile(ns + "source/" + kit.deploy.EXPORT_MANIFEST))
    assert all(files["source/" + n] == pin for n, pin in manifest.items())
    return files, manifest


def reproduce(args, edition, work):
    prior, prior_sum, release = RELEASES[args.release]
    media = getattr(args, "media", None)
    with tarfile.open(fileobj=BytesIO(pinned(args.previous, edition, prior, prior_sum, media)), mode="r:gz") as old:
        old_files, previous = inspect(old)
    data = pinned(args.kits, edition, release, release.SUMS_PIN, media)
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as t:
        files, expected = inspect(t)
        names = set(t.getnames())
        count = 0
        for name in sorted(names):
            if name.endswith(".md"):
                doc = t.extractfile(name).read().decode()
                for link in re.findall(r"\]\(([^ #)]+)", doc):
                    if link.startswith(("https:", "http:", "mailto:")):
                        continue
                    assert posixpath.normpath(posixpath.join(posixpath.dirname(name), link)) in names, (name, link)
                    count += 1
        t.extractall(work, filter="data")
    package = work / kit.NAME
    source = package / "source"
    manifest = kit.deploy.source_files(source)
    assert manifest == expected
    added = ADDITIONS.get(args.release, set())
    changed = CHANGES[args.release] | {52: DOCUMENTS | {WHEEL}, 53: set(), 54: {WHEEL}, 55: {WHEEL}}[args.release]
    assert len(previous) == SIZES[args.release-1] and len(manifest) == SIZES[args.release]
    assert set(manifest) == set(previous) | added
    assert manifest.keys() - previous.keys() == added
    assert {k for k in previous if manifest[k] != previous[k]} == changed
    metadata = {"RELEASE.json", "source/" + kit.deploy.EXPORT_MANIFEST}
    if args.release == 52:
        metadata.add("source/docs/operations/institution-operations.md")
    if args.release == 55:
        metadata.update({"START-HERE.md", "source/docs/operations/instructor-personal-auth.md"})
        guide = (source / "docs/operations/instructor-personal-auth.md").read_text()
        assert "## 계정 변경 이력 확인" in guide and "pilot/" not in guide and "../testing/" not in guide
        assert "교수자 계정 관리" in (package / "START-HERE.md").read_text()
    assert set(files) == set(old_files) | {"source/" + k for k in added}
    assert {k for k in old_files if old_files[k] != files[k]} == metadata | {"source/" + k for k in changed}
    assert sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest() == release.MANIFESTS[edition]
    fingerprint = sha256(json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    assert release.RELEASES[fingerprint] == (edition, args.release)
    assert manifest[WHEEL] == release.WHEEL
    inputs = {n: h for n, h in manifest.items() if not n.startswith("release/")}
    assert len(inputs) == SIZES[args.release]-3
    if args.checkout:
        current, _, _ = kit.snapshot(ROOT, trial=True)
        assert current.keys() == inputs.keys()
        # Account for the two rewritten installation READMEs without
        # silently excluding them from the checkout comparison.
        checkout = work / "checkout"
        for name in DOCUMENTS:
            (checkout / name).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, checkout / name)
        assert kit.installation_readmes(checkout, current) == inputs
    build = work / "source"
    for name in inputs:
        (build / name).parent.mkdir(exist_ok=True, parents=True)
        shutil.copyfile(source / name, build / name)
    kit.build_server(build, inputs, work, source / kit.deploy.PYTHON_LAB, with_google=edition == "google")
    assert inputs == manifest
    for name in inputs:
        shutil.copyfile(build / name, source / name)
    kit.deploy.write_json(source / kit.deploy.EXPORT_MANIFEST, inputs)
    (package / "SHA256SUMS").unlink()
    result = work / "rebuilt.tar.gz"
    kit.archive(package, result)
    assert result.read_bytes() == data
    return dict(server_sha256=kit.sha(result), wheel_sha256=inputs[WHEEL], source_files=len(inputs),
                verified_local_links=count, identical_archive=True, previous_sha256=prior.ARCHIVES[edition])


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    cli = ArgumentParser(allow_abbrev=False)
    cli.add_argument("--release", type=int, choices=tuple(RELEASES), default=52)
    cli.add_argument("--previous", type=Path)
    cli.add_argument("--kits", type=Path)
    cli.add_argument("--media", type=Path, help="Use the two adjacent issued Server directories (.54 or later)")
    cli.add_argument("--checkout", action="store_true")
    args = cli.parse_args()
    if args.media:
        if args.previous or args.kits or args.release < 54:
            cli.error("Use --media alone for issued .54 and later archives")
    elif not (args.previous and args.kits):
        cli.error("Supply --previous and --kits together")
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        cli.error("Use python3.12 -ISB")
    os.umask(0o077)
    with TemporaryDirectory() as temp:
        results = {e: reproduce(args, e, Path(temp).resolve() / e) for e in ("standard", "google")}
    report = dict(release=RELEASES[args.release][2].VERSION, results=results, checkout_checked=args.checkout,
                  changed=sorted(CHANGES[args.release]), local_documents=sorted(DOCUMENTS),
                  reused_metadata=True, reused_lab=True, production_approved=False)
    if args.release >= 53:
        report.update(added=sorted(ADDITIONS.get(args.release, set())), unchanged_wheel=args.release == 53,
                      prior_release=RELEASES[args.release][0].VERSION,
                      verified_checkout_files=SIZES[args.release]-3 if args.checkout else 0)
    if args.release == 55:
        report.update(reused_metadata=False, updated_guides=["START-HERE.md", "source/docs/operations/instructor-personal-auth.md"])
    print(json.dumps(report, sort_keys=True, indent=2))
