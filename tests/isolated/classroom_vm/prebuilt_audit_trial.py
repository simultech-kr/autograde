"""Exercise a read-only audit on disposable release files. No installed code or server runs."""
from contextlib import contextmanager, nullcontext
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import platform
import stat
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]
import prebuilt_guest as guest
from scripts import build_prebuilt_portal as builder, first_class_receiving as intake
from scripts.institution_receiving.receive import _write
from scripts.portal_installer import installed_check as installed, prebuilt_files as web
from scripts.qa_files import _read, _require

ERROR = "검토판 원본과 설치 파일 대조 결과를 확인하세요."


def _payload(media, edition):
    _require(edition in guest.TOOLS and media.resolve(strict=True) == media, ERROR)
    folder = media / ("Autograde-Ubuntu-Web-Review-" + guest.RELEASE) / edition
    _require(folder.resolve(strict=True) == folder, ERROR)
    data = _read(folder / guest.NAME, 65 << 20)
    _require(sha256(data).hexdigest() == guest.TOOLS[edition], ERROR)
    with ZipFile(BytesIO(data)) as archive:
        _require(archive.namelist().count("portal.bin") == 1, ERROR)
        payload = archive.read("portal.bin")
    _require(sha256(payload).hexdigest() == guest.PAYLOADS[edition], ERROR)
    meta, _ = builder.inputs(media, edition)
    return payload, meta


def _populate(root, media, edition):
    archive = builder.portal.reviewed(media, release=guest.RELEASE)[edition]
    _require(sha256(archive).hexdigest() == intake.PROFILE.archives[edition], ERROR)
    files = builder.prepare.verified_server(BytesIO(archive), edition, intake.PROFILE.servers[edition])
    key = "source/.autograde-source-manifest.json"
    manifest = json.loads(files[key])
    digest = sha256(json.dumps(manifest, sort_keys=True).encode()).hexdigest()
    _require(digest == intake.PROFILE.manifests[edition], ERROR)
    wheel_name, = [name for name in manifest if installed._WHEEL.fullmatch(name)]
    wheel = files["source/" + wheel_name]
    _require(sha256(wheel).hexdigest() == intake.WHEEL == manifest[wheel_name], ERROR)
    package = installed._package_files(wheel, manifest)

    root.mkdir(mode=0o700)
    (root / "run").mkdir(mode=0o700)

    def put(name, body):
        dest = root / name
        _require(dest.is_relative_to(root) and ".." not in dest.parts, ERROR)
        dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        _write(dest, body)

    for name, expected in manifest.items():
        body = files["source/" + name]
        _require(sha256(body).hexdigest() == expected, ERROR)
        put("source/" + name, body)
    put(key, files[key])
    state = dict(status="installed", release_id="classroom-" + digest[:16], source_manifest=manifest)
    put("installation.json", json.dumps(state, sort_keys=True).encode())

    # Only transfer the reviewed Python package entries. Do not create a
    # runnable interpreter, install dependencies or import files from this tree.
    with ZipFile(BytesIO(wheel)) as package_zip:
        for member, pin in package.items():
            content = package_zip.read("autograde/" + member)
            _require(sha256(content).hexdigest() == pin, ERROR)
            put(installed._PACKAGE + "/" + member, content)


@contextmanager
def _trial(media, edition):
    _require(__debug__ and sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode
             and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0, ERROR)
    payload, meta = _payload(media, edition)
    tmp = "/private/tmp" if sys.platform == "darwin" else "/tmp"
    with TemporaryDirectory(prefix="ag-file-audit-", dir=tmp) as name:
        root = Path(name).resolve(strict=True) / "installation"
        _require(not root.is_relative_to(media), ERROR)
        _populate(root, media, edition)
        web.unpack(payload, meta, root / "source/web")
        yield root, payload, meta
    _require(not os.path.lexists(name), ERROR)


@contextmanager
def fixture(media, edition):
    """Yield a private fixture directory for a CLI probe, without mocking host information."""
    with _trial(media, edition) as (root, _, _):
        yield root


def _snapshot(root):
    result = {}
    for path in (root, *root.rglob("*")):
        info = path.lstat()
        _require(stat.S_ISDIR(info.st_mode) or stat.S_ISREG(info.st_mode), ERROR)
        result[path.relative_to(root)] = (installed.identity._stamp(info), info.st_mode, info.st_nlink)
    return result


def _probe(root, edition, profiles, *, deny=None):
    from scripts.portal_installer.prebuilt_audit import Issue, verify

    before = _snapshot(root)
    try:
        result = verify(root, edition, profiles)
    except Issue as error:
        if not deny or error.stage != deny:
            raise
    else:
        _require(not deny and result["ok"] is True, ERROR)
        return result
    finally:
        _require(_snapshot(root) == before, ERROR)


def _edition(media, edition, profiles):
    with _trial(media, edition) as (root, payload, meta):
        expected = intake.profiles()[edition + "-amd64"]["installed"]
        before = _snapshot(root)
        _require(installed.check(root, arch="amd64", manifest_digest=expected["manifest_sha256"]) == expected
                 and before == _snapshot(root), ERROR)
        count = len(web.inspect(payload, meta))
        first = _probe(root, edition, profiles)
        _require(first == dict(ok=True, status="files-match", edition=edition, release=guest.RELEASE,
                               source_files=expected["source_files"], python_files=expected["python_files"],
                               web_files=count, web_payload_sha256=guest.PAYLOADS[edition],
                               runtime_verified=False, production_approved=False), ERROR)
        other = "standard" if edition == "google" else "google"
        _probe(root, other, profiles, deny="source")

        # Use a second genuine unpack to rotate all four keys consistently.
        # Keep a distinct original tree and restore that exact tree afterwards.
        source = root / "source/web"
        active = source / ".next"
        original = root.parent / "original"
        active.rename(original)
        web.unpack(payload, meta, source)
        for path in (web._ACTIONS, web._PRERENDER, web._PREVIEW):
            _require((original / path).read_bytes() != (active / path).read_bytes(), ERROR)
        _require(web.pack(source, meta) == payload and _probe(root, edition, profiles) == first, ERROR)
        second = root.parent / "second"
        active.rename(second)
        original.rename(active)
        _require(web.pack(source, meta) == payload and _probe(root, edition, profiles) == first, ERROR)

        cache = active / "cache"
        cache.mkdir(mode=0o700)
        _write(cache / "volatile", b"cache only")
        _require(_probe(root, edition, profiles) == first, ERROR)
        chunk = next(path for path in sorted((active / "static").rglob("*.js")) if path.is_file())
        defects = {
            "changed_static_js": ("web", chunk, None),
            "changed_server_js": ("web", active / "server/app/student/page.js", None),
            "inconsistent_preview_keys": ("web", active / web._PREVIEW, (second / web._PREVIEW).read_bytes()),
            "changed_source": ("source", source / "package.json", None),
            "changed_python": ("source", root / installed._PACKAGE / "__init__.py", None),
            "wrong_manifest": ("source", root / "source" / installed.identity._MANIFEST, b"{}"),
        }
        for stage, path, replacement in defects.values():
            old = path.read_bytes()
            try:
                path.write_bytes(old + b" " if replacement is None else replacement)
                _probe(root, edition, profiles, deny=stage)
            finally:
                path.write_bytes(old)
        _require(_probe(root, edition, profiles) == first, ERROR)
        return dict(edition=edition, installed=expected, web_files=count, web_sha256=guest.PAYLOADS[edition],
                    rejected=["wrong_edition", *defects], fresh_keys_verified=True, original_keys_rechecked=True,
                    audit_read_only=True, cache_change_allowed=True)


def run(media, profiles=None):
    """File-only test in an isolated process. The host CPU substitution never applies to a live server."""
    if profiles is None:
        from scripts.build_prebuilt_audit import profiles as catalog
        profiles = catalog(media)
    host = platform.machine()
    mocked = sys.platform == "darwin" and host != "x86_64"
    environment = patch.object(platform, "machine", return_value="x86_64") if mocked else nullcontext()
    with environment:
        editions = {edition: _edition(media, edition, profiles) for edition in ("standard", "google")}
    _require(platform.machine() == host, ERROR)
    return dict(passed=True, release=guest.RELEASE, synthetic=True, file_only=True, host_cpu=host,
                machine_mocked=mocked, editions=editions, temporary_removed=True,
                installed_code_executed=False, production_approved=False, service_started=False,
                physical_server_verified=False, grading_verified=False)
