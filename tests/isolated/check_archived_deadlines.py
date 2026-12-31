"""Verify seven sets of evidence for the archived deadline release without running the delivery."""
from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.delivery_signature.verify import _regular, _unique
from scripts.portal_installer.prepare import verified_server
from scripts.portal_update import deadlines_release as release
from scripts.qa_files import _cli_path, _read, _require


VERSION = "3d1ca87cd4ba"
SOURCE = "src/autograde/operations_readiness.py"
PROOFS = ROOT / "docs/testing/assets"
RECORDS = {
    "grade209": "6f43323e25e66cc43787194fbf90a1a637a5f15168fcd4165ab83935bf416269",
    "grade210": "ba3a148ea04184aa3d63b2f1ded9c166b863b3015799752c446ad1e0a11d8a7f",
    "grade211": "e08d5fa091474bff231a72ab33d4998020875a0651b67002e8b626e8e6d4b80b",
    "grade212": "35fdf6d80e6d24d6fa1114af41181ba2395765249043813495cc11d9786e4fe4",
    "grade213": "84c499f57415f9512a4907567186cd91db8dcbe7b946c250d29ae1076e5963e0",
    "grade214": "cbc7b7fa171f40577a2240a89e79688e6cfea270e2f2e3b6215f453873e59f8b",
    "grade215": "461fb73ebd2c376a7db43d7a0da23cf8b8d6ad258ecc029e0bb17b22bd155bf7",
}
ERROR = "학생별 마감판 3d1ca87cd4ba의 검증 기록과 보관 매체를 확인하세요."


def _pinned(path, pin, limit):
    raw = _read(path, limit)
    _require(sha256(raw).hexdigest() == pin, path.name + " — 보관 원본과 다릅니다.")
    return raw


def _inventory(media):
    """Read each pinned index exactly once, and require agreement on repeated entries."""
    expected, counts, checked = {}, {}, set()

    def collect(base, path, pin):
        raw = _pinned(path, pin, 64 << 10)
        checked.add(path)
        seen = set()
        for line in raw.decode().splitlines():
            digest, name = line.split("  ", 1)
            entry = Path(name)
            _require(re.fullmatch("[a-f0-9]{64}", digest) and entry.parts and not entry.is_absolute()
                     and entry.as_posix() == name and ".." not in entry.parts and name not in seen, ERROR)
            seen.add(name)
            _require(expected.setdefault(base / entry, digest) == digest, ERROR)
        return len(seen)

    for grade, pin in RECORDS.items():
        folder = PROOFS / grade
        outer = folder / "SHA256SUMS"
        _require(expected.setdefault(outer, pin) == pin, ERROR)
        counts[grade] = dict(records=collect(folder, outer, pin))
        for kind, base in (("source", ROOT), ("media", media)):
            path = folder / (kind + ".sha256")
            _require(path in expected, ERROR)
            counts[grade][kind] = collect(base, path, expected[path])
    return expected, counts, checked


def _archived(media, expected, checked):
    """The original readiness module is data only, from both reviewed installer ZIPs."""
    baseline = None
    folder = media / ("Autograde-Portal-Review-" + VERSION) / "candidate/portal"
    for edition in ("standard", "google"):
        path = folder / f"Autograde-Portal-{edition}.zip"
        _require(expected[path] == release.INSTALLERS[edition, 2], ERROR)
        raw = _pinned(path, expected[path], 16 << 20)
        files = verified_server(BytesIO(raw), edition, release.ARCHIVES[edition])
        info = json.loads(files["RELEASE.json"], object_pairs_hook=_unique)
        manifest = files["source/.autograde-source-manifest.json"]
        data = files["source/" + SOURCE]
        pin = expected[ROOT / SOURCE]
        _require(info["source_commit"] == release.COMMITS[2] and info["modified"] is False
                 and sha256(manifest).hexdigest() == info["manifest_sha256"]
                 and json.loads(manifest, object_pairs_hook=_unique)[SOURCE] == pin == sha256(data).hexdigest()
                 and (baseline is None or data == baseline), ERROR)
        baseline = data
        checked.add(path)
    checked.add(ROOT / SOURCE)


def check(media):
    _require(media.is_absolute() and media.resolve(strict=True) == media and media.is_dir()
             and release.COMMITS[2][:12] == VERSION, ERROR)
    expected, counts, checked = _inventory(media)
    _archived(media, expected, checked)
    for path, pin in expected.items():
        if path not in checked:
            with _regular(path) as (stream, size):
                _require(size <= 160 << 20 and file_digest(stream, "sha256").hexdigest() == pin,
                         path.name + " — 보관 기록과 지문이 다릅니다.")
    return dict(release=VERSION, records_verified=True, checksums=counts,
                entries=sum(sum(item.values()) for item in counts.values()),
                unique_media=sum(path.is_relative_to(media) for path in expected),
                archived_source={SOURCE: expected[ROOT / SOURCE]}, editions=["standard", "google"],
                live_test=False, production_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", required=True, type=_cli_path)
    if not (sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        cli.error("Use Python 3.12 -ISB.")
    print(json.dumps(check(cli.parse_args().media), sort_keys=True, indent=2))
