"""Provide an in-memory installed receipt from a disposable standard ARM64 order.

The caller owns the private stable_run attempt. Its scratch holds the delivery
and synthetic installation. No signer or usable signature reaches the browser.
"""
from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import platform
import subprocess
import sys
from tempfile import mkdtemp

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_guided_delivery import KEY, SIGNATURE, installed_fixture, prepared_files, test_signer as _signer
from scripts import build_guided_delivery as guided
from scripts.institution_receiving.receive import _write
from scripts.qa_files import _read, _require


ERROR = "일반판 ARM64 합성 수령 시험과 설치 원본을 확인하세요."
RELEASE = guided.BOARD
EDITION, ARCH = "standard", "arm64"


def _receipt(media, catalog, work, *, release=RELEASE):
    _require(release in (guided.BOARD, guided.SEAT)
             and sys.version_info[:2] == (3, 12) and platform.machine() in ("arm64", "aarch64")
             and os.getuid() == os.geteuid() != 0 and work.resolve(strict=True) == work
             and work.is_dir() and work.stat().st_uid == os.getuid() and not work.stat().st_mode & 0o077
             and not work.is_relative_to(media.resolve(strict=True))
             and not work.is_relative_to(catalog.resolve(strict=True)), ERROR)
    raw = _read(catalog / "delivery.json", 65536)
    receiver = _read(catalog / "Receive.pyz", 4 << 20)
    manifest = sha256(raw).hexdigest()
    _require(guided.catalog(media, catalog, check=True, release=release) == manifest
             and _read(catalog / "Receive.pyz", 4 << 20) == receiver, ERROR)
    base = Path(mkdtemp(prefix="receipt-", dir=work))
    tool, delivery, prepared = base / "Receive.pyz", base / "delivery", base / "prepared"
    _write(tool, receiver)
    names = (guided.classroom.filename(EDITION, ARCH, release=release), guided._tool_name(release))
    artifacts = {key: guided.classroom.trust._select(raw, key, "institution")["sha256"] for key in names}
    result = None
    rejected = []

    with _signer(raw, release=release) as (credentials, _):
        fingerprint = credentials["fingerprint"]

        def run(action, *options, reject=None, expected=None):
            nonlocal result
            command = [sys.executable, "-ISB", tool, action, "--delivery", delivery,
                       "--fingerprint", fingerprint, "--expect", "standard-arm64", "--json", *options]
            proc = subprocess.run(command, stdin=subprocess.DEVNULL, cwd=base, capture_output=True,
                                  timeout=90, env={"HOME": str(base), "TMPDIR": str(base),
                                                   "LC_ALL": "C", "PATH": "/usr/bin:/bin"})
            _require(proc.returncode == (1 if reject else 0) and 0 < len(proc.stdout) < 8192
                     and os.fsencode(work) not in proc.stdout and b"Traceback" not in proc.stdout + proc.stderr, ERROR)
            doc = json.loads(proc.stdout)
            _require(doc["production_approved"] is False, ERROR)
            if reject:
                _require(doc["ok"] is False and doc["message"] and not doc.get("signature_verified"), ERROR)
                result = None  # Only the final successful comparison can become a sample.
                rejected.append(reject)
                return
            _require(doc == dict(schema="autograde.guided-receipt.v1", ok=True, action=action, release=release,
                                 edition=EDITION, arch=ARCH, signature_verified=True, receipt_signed=False,
                                 publisher_fingerprint=fingerprint, artifacts=artifacts, installed=expected,
                                 manifest_sha256=manifest, verified_at_utc=doc["verified_at_utc"],
                                 production_approved=False), ERROR)
            if action == "installed":
                result = proc.stdout

        try:
            issued = guided.issue(media, catalog, delivery, EDITION, ARCH, release=release, **credentials)
            _require(issued == guided.classroom.trust._select(raw, names[0], "institution"), ERROR)
            run("prepare", "--output", prepared)
            prepared_files(prepared, EDITION, ARCH, release=release)
            checked = installed_fixture(base, prepared, EDITION, ARCH, run, release=release)
            _require(rejected == ["changed_source", "changed_installed_python"]
                     and result is not None and json.loads(result)["installed"] == checked, ERROR)
        finally:
            for name in (SIGNATURE, KEY):
                (delivery / name).unlink(missing_ok=True)
    return result


@contextmanager
def sample(media, catalog, work, *, release=RELEASE):
    """Yield the original installed --json stdout bytes. Never log command lines or account paths."""
    try:
        raw = _receipt(Path(media), Path(catalog), Path(work), release=release)
    except Exception:
        raise ValueError(ERROR) from None
    yield raw
