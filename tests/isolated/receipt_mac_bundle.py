"""One verified local Mac review bundle for an exclusive synthetic receipt test."""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import stat
import sys
import time
from zipfile import ZipFile

from scripts.ide import check_receipt_delivery as delivery
from scripts.ide.package_macos_seat import _digest
from scripts.maintenance import qa_run, verified_builds as builds
from scripts.maintenance.stable_run import _encoded
from scripts.qa_files import _read, _require

_BAD = "검증한 Mac 전용 시험 사본을 확인하세요. 기존 자료는 보존합니다."


def _private(path):
    meta = path.lstat()
    _require(path.resolve(strict=True) == path and stat.S_ISDIR(meta.st_mode)
             and meta.st_uid == os.getuid() and stat.S_IMODE(meta.st_mode) == 0o700, _BAD)
    return qa_run._identity(meta)


def _unpack(source, work):
    script = delivery.ROOT / "scripts/ide/check-python-mac-trial.py"
    return runpy.run_path(str(script))["unpack"](source, delivery.MAC_PIN, work, delivery.RELEASE.version)


def _signature(app):
    from check_mac_pair import _signature as inspect
    return inspect(app)


@contextmanager
def checked_bundle(media: Path, output: Path):
    """The caller owns exclusive_rehearsal and must use disposable workbench profiles."""
    _require(__debug__ and sys.platform == "darwin" and os.getuid() != 0
             and re.fullmatch(r"/private/tmp/aglab\.[A-Za-z0-9]{8}/ide", str(output))
             and media.resolve(strict=True) == media and not output.is_relative_to(media)
             and not media.is_relative_to(output.parent), _BAD)
    _private(output.parent)
    report = delivery.verify(media, "both")
    _require(report["compared"] and report["runtime_files"] == {"mac": 245, "vscode": 245}, _BAD)
    source = media / delivery.MAC / delivery.ZIP
    cdhash = _read(source.parent / "mac-check/ad-hoc-demo.cdhash", 80).decode("ascii").strip()
    _require(re.fullmatch("[a-f0-9]{64}", cdhash), _BAD)
    work = output / "work"
    extracted, archive = work / "extracted", work / "pinned.zip"
    app = extracted / builds.APP
    reused = os.path.lexists(output)
    if not reused:
        output.mkdir(mode=0o700)
        work.mkdir(mode=0o700)
        _require(_unpack(source, work) == app, _BAD)
    parent_id = _private(output)
    entries = {"work", "ready.json"} if reused else {"work"}
    _require(set(os.listdir(output)) == entries, _BAD)
    ids = [_private(p) for p in (work, extracted)]
    _require(set(work.iterdir()) == {extracted, archive} and set(extracted.iterdir()) == {app}, _BAD)
    stamp = builds.regular(archive, 2 << 30, time.time())
    _require(_digest(archive) == delivery.MAC_PIN, _BAD)
    with ZipFile(archive) as original:
        snapshot, size = builds.inspect_tree(app, time.time(), original)
    # Keep paths and individual filenames out of the receipt. Reuse requires the
    # same private directories, pinned archive and identities of all entries.
    binding = [str(output), parent_id, ids, str(media), stamp, snapshot, cdhash]
    ready = {"schema": "mac-receipt-v1", "binding": sha256(json.dumps(binding, sort_keys=True).encode()).hexdigest()}
    marker = output / "ready.json"
    parent = os.open(output, builds.DIRECTORY)
    try:
        if not reused:
            qa_run._record(parent, marker.name, ready)
            entries.add(marker.name)
        ready_stamp = builds.regular(marker, 1024, time.time())

        def unchanged():
            qa_run._available(output, parent)
            _require(_private(output) == parent_id and set(os.listdir(parent)) == entries
                     and [_private(p) for p in (work, extracted)] == ids
                     and set(work.iterdir()) == {extracted, archive} and set(extracted.iterdir()) == {app}
                     and builds.regular(archive, 2 << 30, time.time()) == stamp
                     and builds.regular(marker, 1024, time.time()) == ready_stamp
                     and _read(marker, 1024) == _encoded(ready), _BAD)

        unchanged()
        builds.wait_idle(work)
        builds.check_metadata(app)
        _require(_signature(app) == cdhash, _BAD)
        builds.inspect_tree(app, time.time(), previous=snapshot)
        unchanged()
        yield app

        unchanged()
        _require(delivery.verify(media, "both") == report and _signature(app) == cdhash, _BAD)
        builds.wait_idle(work)
        builds.inspect_tree(app, time.time(), previous=snapshot)
        builds.check_metadata(app)
        unchanged()
        result = dict(passed=True, synthetic=True, production_approved=False, extension=delivery.RELEASE.version,
                      mac_ide_sha256=delivery.MAC_PIN, vsix_sha256=delivery.RELEASE.pin, mac_cdhash=cdhash,
                      matched_runtime_files=245, bytes=size + stamp[3], reused=reused, extractions=1)
        qa_run._record(parent, "verified.json", result)
        entries.add("verified.json")
        unchanged()
        _require(_read(output / "verified.json", 2048) == _encoded(result), _BAD)
        builds.idle(work)
        builds.discard(app, snapshot)
        extracted.rmdir()
        _require(builds.regular(archive, 2 << 30, time.time()) == stamp, _BAD)
        archive.unlink()
        work.rmdir()
        qa_run._available(output, parent)
        qa_run._record(parent, "summary.json", dict(result, scratch_removed=True))
    finally:
        os.close(parent)
