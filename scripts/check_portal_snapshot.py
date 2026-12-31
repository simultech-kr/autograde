"""Audit a pinned portal Git bundle without a checkout or the working tree."""
from argparse import ArgumentParser
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_portal_candidate as candidate
from scripts.delivery_signature.verify import _unique
from scripts.qa_files import _read, _require
from scripts.ubuntu_release import FIRST_CLASS, resolve

source = candidate.source
history = source.history
git = history._git
ERROR = "검토판의 소스 번들, 설치판 및 입력 목록을 대조하세요."


@dataclass(frozen=True)
class Snapshot:
    revision: str
    candidate: str
    installation_files: int
    inputs_sha256: str | None = None


# A source review does not register a release for Ubuntu deployment.
REVIEW = Snapshot(
    revision="6927bcf50145497f8bf3361589fae29e3a448e67",
    candidate="523a7b0bf24ef63969effabb28772fc2a3ce2db4e0eb5cf1de5649638f994fa1",
    installation_files=482,
    inputs_sha256="95856d59f59b61140ed71174967a259d618c63d7599534ff247ed288144ff0b1",
)
RELEASES = (FIRST_CLASS, REVIEW.revision[:12])


def _snapshot(release):
    _require(type(release) is str and release in RELEASES, ERROR)
    if release == FIRST_CLASS:
        previous = resolve(FIRST_CLASS)
        return Snapshot(previous.revision, previous.candidate, 477)
    return REVIEW


def _pinned(root, folder, names, pin):
    # Verify the *actual bytes* passed to Git, even if the media changes
    # between candidate.verify and opening the archive.
    listing = _read(root / folder / "SHA256SUMS", 8192)
    _require(sha256(listing).hexdigest() == pin, ERROR)
    lines = set(listing.splitlines())
    files = {}
    for name, limit in names.items():
        data = _read(root / folder / name, limit)
        _require(f"{sha256(data).hexdigest()}  {name}".encode() in lines, ERROR)
        files[name] = data
    return files


def _tree(repo, revision, expected):
    """Check all tree entries, including modes, empty subtrees and unlisted blobs."""
    folders = {str(p) for name in expected for p in Path(name).parents if p != Path(".")}
    pending = expected.copy()
    records = git(repo, "ls-tree", "-rtzl", revision).split(b"\0")
    _require(records.pop() == b"", ERROR)
    blobs, total = [], 0
    for entry in records:
        meta, path = entry.decode("ascii").split("\t")
        mode, kind, oid, size = meta.split()
        _require(re.fullmatch("[0-9a-f]{40}", oid), ERROR)
        if kind == "tree":
            _require(mode == "040000" and size == "-" and path in folders, ERROR)
            folders.remove(path)
            continue
        _require(kind == "blob" and path in pending and size.isdigit()
                 and mode == ("100755" if path.endswith(".sh") else "100644"), ERROR)
        total += int(size)
        _require(total <= 64 << 20, ERROR)
        blobs.append((oid, int(size), pending.pop(path)))
    _require(not pending and not folders, ERROR)
    # Batch only the known blob IDs. Never run a filter, textconv or archive command.
    query = "".join(oid + "\n" for oid, _, _ in blobs).encode()
    stream = BytesIO(git(repo, "cat-file", "--batch", data=query))
    for oid, size, pin in blobs:
        _require(stream.readline() == f"{oid} blob {size}\n".encode()
                 and sha256(stream.read(size)).hexdigest() == pin and stream.read(1) == b"\n", ERROR)
    _require(not stream.read(1), ERROR)
    return total


def _inspect(bundle, revision, pin, expected):
    with TemporaryDirectory(prefix="ag-snapshot-") as temp:
        root = Path(temp).resolve(strict=True)
        repo = history._init(root, bare=True)
        archive = root / "server.bundle"
        candidate._write(archive, bundle)
        git(repo, "bundle", "verify", str(archive))
        refs = git(repo, "bundle", "unbundle", str(archive)).decode().splitlines()
        _require(sorted(refs) == [f"{revision} HEAD", f"{revision} {source._BRANCH}"], ERROR)
        git(repo, "update-ref", source._BRANCH, revision)
        _require(git(repo, "rev-list", "--all").decode().splitlines() == [revision]
                 and not git(repo, "fsck", "--strict", "--full", "--no-progress", "--unreachable"), ERROR)
        tree = git(repo, "rev-parse", "--verify", "HEAD^{tree}").decode().strip()
        commit = (f"tree {tree}\nauthor {source._COMMITTER}\ncommitter {source._COMMITTER}\n\n"
                  f"Portal build inputs {pin}\n").encode()
        _require(git(repo, "cat-file", "commit", revision) == commit, ERROR)
        return _tree(repo, revision, expected)


def check(root, release=FIRST_CLASS):
    profile = _snapshot(release)
    pins = candidate.verify(root, profile.candidate)
    files = _pinned(root, "source", {"source.json": 8192, "inputs.json": 2 << 20,
                                    "server.bundle": 80 << 20}, pins["source"])
    portal = _pinned(root, "portal", {"release.json": 8192}, pins["portal"])
    metadata = json.loads(portal["release.json"], object_pairs_hook=_unique)
    _require(metadata["source_commit"] == profile.revision and metadata["production_approved"] is False
             and metadata["trial"] is True and metadata["modified"] is False, ERROR)
    inputs = json.loads(files["inputs.json"], object_pairs_hook=_unique)["inputs"]
    sizes = {"installation": profile.installation_files, "build": 19}
    _require(type(inputs) is dict and inputs.keys() == sizes.keys(), ERROR)
    expected = {}
    for group, count in sizes.items():
        batch = inputs[group]
        _require(type(batch) is dict and len(batch) == count and expected.keys().isdisjoint(batch), ERROR)
        for name in batch:
            history._validate_name(name)
        expected.update(batch)
    pin = sha256(json.dumps(inputs, sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    _require(profile.inputs_sha256 is None or pin == profile.inputs_sha256, ERROR)
    counts = {k + "_files": n for k, n in sizes.items()}
    record = dict(counts, inputs_sha256=pin, source_commit=profile.revision, synthetic_snapshot=True,
                  production_approved=False, bundle_sha256=sha256(files["server.bundle"]).hexdigest())
    _require(candidate._json(dict(counts, inputs_sha256=pin, inputs=inputs)) == files["inputs.json"]
             and candidate._json(record) == files["source.json"], ERROR)
    total = _inspect(files["server.bundle"], profile.revision, pin, expected)
    _require(candidate.verify(root, profile.candidate) == pins, ERROR)
    return dict(record, source_bytes=total, passed=True)


def main():
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--candidate", required=True, action="append", type=Path)
    parser.add_argument("--release", action="append", choices=RELEASES, help=f"기본값 {FIRST_CLASS}")
    args = parser.parse_args()
    paths = args.candidate
    releases = args.release or [FIRST_CLASS]
    if not (len(paths) == len(releases) == 1 and paths[0].is_absolute() and sys.flags.isolated and sys.flags.no_site
            and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)):
        parser.error("python3.12 -ISB scripts/check_portal_snapshot.py --candidate /absolute/path/candidate [--release ID]")
    os.umask(0o077)
    try:
        print(json.dumps(check(paths[0], release=releases[0]), sort_keys=True))
    except (OSError, ValueError, RuntimeError, KeyError, TypeError, AttributeError):
        raise SystemExit(ERROR) from None


if __name__ == "__main__":
    main()
