"""Linear report history using canonical Git loose objects in the caller's SQLite transaction.

The host authorizes a report scope and owns its head, revision numbers and
student identity. Export follows only one chosen head, never the whole table.
The runtime needs neither a writable checkout nor an installed Git executable.
"""
from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timedelta
import hashlib
import io
import re
import zipfile
import zlib


SCHEMA = ("""
CREATE TABLE IF NOT EXISTS lab_report_objects (
    scope TEXT NOT NULL,
    oid TEXT NOT NULL,
    compressed BLOB NOT NULL,
    PRIMARY KEY (scope, oid)
);
""",)
_MAX_BYTES = 2 * 1024 * 1024
_MAX_FILES = 256
_MAX_ARCHIVE = 32 * 1024 * 1024
_MAX_OBJECTS = 32768
_IDENTITY = b'Autograde <report@autograde.invalid> '
_HEADER = re.compile(
    rb'tree ([0-9a-f]{40})\n(?:parent ([0-9a-f]{40})\n)?'
    rb'author ' + re.escape(_IDENTITY) + rb'([0-9]{1,12}) \+0000\n'
    rb'committer ' + re.escape(_IDENTITY) + rb'\3 \+0000\n\n([^\x00-\x1f\x7f]{1,512})\n'
)
_NAME = re.compile(rb'[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,126}')
_RESERVED = re.compile(rb'(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])(?:\..*)?')


class ReportGitError(Exception):
    """Invalid input, damaged history or a report size limit."""


def initialize(db):
    # executescript() could commit an existing transaction.
    for sql in SCHEMA:
        db.execute(sql)


def _require(ok):
    if not ok:
        raise ReportGitError('보고서의 파일, 버전 또는 저장 용량을 확인하세요.')


def _name(part):
    _require(_NAME.fullmatch(part) and not part.endswith(b'.') and not _RESERVED.fullmatch(part))


def _oid(raw):
    # SHA-1 is the repository format. Authority comes from the host's scope.
    return hashlib.sha1(raw, usedforsecurity=False).hexdigest()


def _encode(kind, body):
    return kind + b' ' + str(len(body)).encode('ascii') + b'\0' + body


class _Objects:
    def __init__(self, db, scope, archive=None):
        _require(isinstance(scope, str) and re.fullmatch('[0-9a-f]{64}', scope))
        self.db = db
        self.scope = scope
        self.archive = archive
        self.exported = set()
        self.blob_sizes = {}
        self.remaining = _MAX_ARCHIVE

    def store(self, kind, body):
        raw = _encode(kind, body)
        oid = _oid(raw)
        saved = self.db.execute(
            'INSERT INTO lab_report_objects(scope, oid, compressed) VALUES(?, ?, ?) '
            'ON CONFLICT(scope, oid) DO NOTHING', (self.scope, oid, zlib.compress(raw)))
        if not saved.rowcount:
            _require(self.load(kind, oid) == body)
        return oid

    def load(self, kind, oid):
        _require(isinstance(oid, str) and re.fullmatch('[0-9a-f]{40}', oid))
        row = self.db.execute(
            'SELECT compressed FROM lab_report_objects WHERE scope=? AND oid=? '
            "AND typeof(compressed)='blob' AND length(compressed)<=?",
            (self.scope, oid, _MAX_BYTES + 4096)).fetchone()
        _require(row is not None)
        compressed = row[0]
        stream = zlib.decompressobj()
        try:
            raw = stream.decompress(compressed, _MAX_BYTES + 64)
        except zlib.error as exc:
            raise ReportGitError('보고서 버전을 읽을 수 없습니다.') from exc
        _require(stream.eof and not stream.unused_data and _oid(raw) == oid)
        header, sep, body = raw.partition(b'\0')
        _require(sep and len(body) <= _MAX_BYTES and header == kind + b' ' + str(len(body)).encode('ascii'))
        if self.archive is not None and oid not in self.exported:
            self.remaining -= len(compressed) + 256  # Also budget ZIP entry metadata.
            _require(self.remaining >= 0 and len(self.exported) < _MAX_OBJECTS)
            self.archive.writestr(zipfile.ZipInfo(f'report.git/objects/{oid[:2]}/{oid[2:]}'), compressed)
            self.exported.add(oid)
        return body

    def commit(self, oid):
        match = _HEADER.fullmatch(self.load(b'commit', oid))
        _require(match)
        try:
            match[4].decode('utf-8')
        except UnicodeDecodeError as exc:
            raise ReportGitError('보고서 버전 설명을 확인하세요.') from exc
        return match[1].decode('ascii'), match[2].decode('ascii') if match[2] else None

    def write_tree(self, entries):
        chunks = []
        for name, data in entries.items():
            is_dir = isinstance(data, dict)
            oid = self.write_tree(data) if is_dir else self.store(b'blob', data)
            mode = b'40000' if is_dir else b'100644'
            # Git sorts a directory as if its name ended with a slash.
            key = name + (b'/' if is_dir else b'')
            chunks.append((key, mode + b' ' + name + b'\0' + bytes.fromhex(oid)))
        return self.store(b'tree', b''.join(chunk for _, chunk in sorted(chunks)))

    def files(self, tree):
        files = {}
        remaining, count = _MAX_BYTES, 0

        def visit(oid, prefix):
            nonlocal remaining, count
            raw = self.load(b'tree', oid)
            _require(raw)
            names, previous, offset = set(), b'', 0
            while offset < len(raw):
                end = raw.find(b'\0', offset)
                _require(offset < end and end + 21 <= len(raw))
                mode, _, name = raw[offset:end].partition(b' ')
                _name(name)
                _require(mode == b'100644' or (mode == b'40000' and not prefix))
                key = name + (b'/' if mode == b'40000' else b'')
                _require(key > previous and name.lower() not in names and count < _MAX_FILES)
                previous = key
                names.add(name.lower())
                child = raw[end + 1:end + 21].hex()
                offset = end + 21
                path = prefix + name.decode('ascii')
                if mode == b'40000':
                    visit(child, path + '/')
                    continue
                count += 1
                if self.archive is None:
                    files[path] = self.load(b'blob', child)
                    remaining -= len(files[path])
                else:
                    # Unchanged evidence can be shared across many autosaves.
                    # Verify and export it once, but charge every snapshot.
                    if child not in self.blob_sizes:
                        self.blob_sizes[child] = len(self.load(b'blob', child))
                    remaining -= self.blob_sizes[child]
                _require(remaining >= 0)

        visit(tree, '')
        return files


def _entries(files):
    _require(isinstance(files, Mapping) and 0 < len(files) <= _MAX_FILES)
    root, spellings, remaining = {}, {}, _MAX_BYTES
    seen = set()
    for path, data in files.items():
        _require(isinstance(path, str) and path.isascii() and isinstance(data, bytes))
        remaining -= len(data)
        _require(remaining >= 0 and path.count('/') <= 1)
        parts = path.encode('ascii').split(b'/')
        for part in parts:
            _name(part)
        # Reject aliases even when the repository is opened on a case-insensitive PC.
        _require(spellings.setdefault(parts[0].lower(), parts[0]) == parts[0])
        folder = root if len(parts) == 1 else root.setdefault(parts[0], {})
        _require(isinstance(folder, dict) and parts[-1] not in folder and path.lower() not in seen)
        seen.add(path.lower())
        folder[parts[-1]] = data
    return root


def write(db, scope, files, *, parent, timestamp, message):
    """Return the new commit ID, or the parent ID when the files are unchanged."""
    objects = _Objects(db, scope)
    entries = _entries(files)
    _require(isinstance(timestamp, str) and isinstance(message, str) and message.strip())
    try:
        dt = datetime.fromisoformat(timestamp[:-1] + '+00:00' if timestamp.endswith('Z') else timestamp)
        _require(dt.utcoffset() == timedelta(0) and dt.year >= 1970)
        when = str(int(dt.timestamp())).encode('ascii')
        text = message.encode('utf-8')
    except (ValueError, OverflowError) as exc:
        raise ReportGitError('보고서 버전 정보를 확인하세요.') from exc
    _require(len(text) <= 512 and not re.search(rb'[\x00-\x1f\x7f]', text))
    prior = objects.commit(parent)[0] if parent is not None else None
    tree = objects.write_tree(entries)
    if prior == tree:
        return parent
    body = b'tree ' + tree.encode('ascii') + b'\n'
    if parent is not None:
        body += b'parent ' + parent.encode('ascii') + b'\n'
    who = _IDENTITY + when + b' +0000\n'
    return objects.store(b'commit', body + b'author ' + who + b'committer ' + who + b'\n' + text + b'\n')


def read(db, scope, commit):
    """Read a verified snapshot without checking out any files."""
    objects = _Objects(db, scope)
    tree, _ = objects.commit(commit)
    return objects.files(tree)


def fits_budget(db, scope, *, max_bytes):
    """Keep even very fragmented reports exportable after each successful save."""
    count, size = db.execute(
        'SELECT count(*), coalesce(sum(length(compressed)), 0) FROM lab_report_objects WHERE scope=?',
        (scope,)).fetchone()
    return count <= _MAX_OBJECTS and size <= max_bytes and size + 256 * count <= _MAX_ARCHIVE


def export_zip(db, scope, commit):
    """Return a bare report.git ZIP containing the selected revision and its ancestors."""
    _require(isinstance(commit, str))
    target = io.BytesIO()
    with zipfile.ZipFile(target, 'w') as archive:
        objects = _Objects(db, scope, archive)
        current = commit
        while current is not None:
            _require(current not in objects.exported)
            tree, current = objects.commit(current)
            objects.files(tree)
        archive.writestr(zipfile.ZipInfo('report.git/HEAD'), b'ref: refs/heads/main\n')
        archive.writestr(zipfile.ZipInfo('report.git/refs/heads/main'), commit.encode('ascii') + b'\n')
        archive.writestr(zipfile.ZipInfo('report.git/config'),
                         b'[core]\n\trepositoryformatversion = 0\n\tbare = true\n')
    return target.getvalue()
