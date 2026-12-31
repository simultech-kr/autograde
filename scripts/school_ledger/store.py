"""A single supplier's local order register. State is derived from committed events."""
from contextlib import contextmanager
from copy import deepcopy
from datetime import datetime, timezone
from hashlib import file_digest
import os
from pathlib import Path
import re
import sqlite3
import stat
from tempfile import TemporaryDirectory

from scripts.school_dispatch import receipt

ID = 0x41474C31
VERSION = 1
REASONS = ("mistake", "withdrawn", "lost", "changed", "other")
ADVICE = {
    "directory": "대장은 전용 일반 계정의 비공개 폴더에 두세요. 링크와 공동 쓰기 경로는 사용할 수 없습니다.",
    "database": "원본 발급 대장과 백업을 확인하세요. 대장을 새로 만들거나 초기화하지 마세요.",
    "busy": "다른 발급 작업이 끝난 후 같은 대장에서 다시 확인하세요.",
    "new": "이미 있는 파일은 덮어쓰지 않습니다. 새 경로를 지정하세요.",
    "actor": "담당자 코드는 OP- 뒤에 영문 대문자와 숫자 4~24자를 입력하세요.",
    "profile": "기관 코드와 발급 번호, 설치판, 기종, 공급사 공개키 지문을 확인하세요.",
    "duplicate": "이미 사용한 발급 번호 또는 발급 명세입니다. 기존 이력에서 상태를 확인하세요.",
    "replacement": "같은 기관의 유효한 발급 건만 교체할 수 있습니다. 진행 중인 교체 초안도 확인하세요.",
    "missing": "발급 대장에서 일치하는 기관과 발급 건을 찾지 못했습니다.",
    "reason": "취소할 때는 취소 사유를 한 가지 선택하세요.",
    "transition": "현재 상태에서는 이 작업을 진행할 수 없습니다. 발급 이력을 확인하세요.",
    "digest": "등록 당시의 명세와 다릅니다. 원본을 확인하고 변경 건은 새 번호로 발급하세요.",
    "backup": "백업 파일의 지문과 발급 이력을 대조하세요. 원래 대장은 유지됩니다.",
    "clock": "이전 이력보다 시각이 빠릅니다. 발급 PC의 시계를 확인하세요.",
}
SCHEMA = f"""
PRAGMA application_id={ID};
PRAGMA user_version={VERSION};
CREATE TABLE orders(
 order_id TEXT PRIMARY KEY, institution TEXT NOT NULL, edition TEXT NOT NULL, target TEXT NOT NULL,
 release TEXT NOT NULL, fingerprint TEXT NOT NULL, dispatch_sha256 TEXT NOT NULL UNIQUE,
 replaces TEXT REFERENCES orders(order_id)
) WITHOUT ROWID;
CREATE TABLE history(
 seq INTEGER PRIMARY KEY, order_id TEXT NOT NULL REFERENCES orders(order_id),
 event TEXT NOT NULL CHECK (event IN ('draft','activate','release','cancel','replace')),
 at TEXT NOT NULL, actor TEXT NOT NULL, reason TEXT
);
"""


def require(condition, key):
    if not condition:
        raise ValueError(ADVICE[key])


def utc():
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _valid(pattern, value):
    return isinstance(value, str) and re.fullmatch(pattern, value)


def _private(path, new=False):
    root = path.parent
    require(path.is_absolute() and root.resolve(strict=True) == root and root.is_dir()
            and root.stat().st_uid == os.getuid() and not root.stat().st_mode & 0o077, "directory")
    if new:
        require(not os.path.lexists(path), "new")
        require(not any(os.path.lexists(str(path) + ext) for ext in ("-wal", "-shm", "-journal")), "new")
        return
    info = path.lstat()
    require(path.resolve(strict=True) == path and stat.S_ISREG(info.st_mode) and info.st_nlink == 1
            and info.st_uid == os.getuid() and not info.st_mode & 0o077, "directory")
    return info


def init(db):
    _private(db, new=True)
    with TemporaryDirectory(dir=db.parent, prefix=".ledger-") as area:
        trial = Path(area) / "new.sqlite3"
        with receipt.io._file(trial):
            pass
        con = sqlite3.connect(trial)
        try:
            con.executescript(SCHEMA)
        finally:
            con.close()
        require(not listing(trial), "database")
        _private(db, new=True)
        receipt.io._publish(trial, db)


@contextmanager
def _db(db, *, write=False):
    before = _private(db)
    try:
        # Never create an empty register when the operator mistypes the path.
        con = sqlite3.connect(db.as_uri() + ("?mode=rw" if write else "?mode=ro"),
                              uri=True, isolation_level=None, timeout=30)
        try:
            con.row_factory = sqlite3.Row
            con.execute("PRAGMA trusted_schema=OFF")
            con.execute("PRAGMA foreign_keys=ON")
            con.execute("PRAGMA synchronous=FULL")
            con.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            require(con.execute("PRAGMA application_id").fetchone()[0] == ID and
                    con.execute("PRAGMA user_version").fetchone()[0] == VERSION and
                    con.execute("PRAGMA journal_mode").fetchone()[0] == "delete" and
                    con.execute("PRAGMA quick_check").fetchone()[0] == "ok" and
                    con.execute("PRAGMA foreign_key_check").fetchone() is None, "database")
            require(os.path.samestat(before, _private(db)), "database")
            yield con
            require(os.path.samestat(before, _private(db)), "database")
            con.commit()
        finally:
            con.close()
    except sqlite3.Error as exc:
        busy = getattr(exc, "sqlite_errorcode", None) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
        raise ValueError(ADVICE["busy" if busy else "database"]) from exc


def _profile(institution, number, edition, target, fingerprint):
    receipt.identity(institution, number)
    require(edition in receipt.offline.LABELS and target in receipt.offline.TARGETS
            and _valid(r"SHA256:[A-Za-z0-9+/]{43}", fingerprint), "profile")


def _actor(value):
    require(_valid(r"OP-[A-Z0-9]{4,24}", value), "actor")


def _audit(con):
    # Fail closed if the expected tables or columns have changed.
    require({(r[0], r[1]) for r in con.execute(
        "SELECT name,type FROM sqlite_schema WHERE name NOT LIKE 'sqlite_%'"
    )} == {("orders", "table"), ("history", "table")}, "database")
    rows = {}
    for item in con.execute("SELECT * FROM orders"):
        r = dict(item)
        require(set(r) == {"order_id", "institution", "edition", "target", "release", "fingerprint",
                           "dispatch_sha256", "replaces"}, "database")
        _profile(r["institution"], r["order_id"], r["edition"], r["target"], r["fingerprint"])
        require(r["release"] == receipt.VERSION and _valid(r"[0-9a-f]{64}", r["dispatch_sha256"]), "database")
        rows[r["order_id"]] = dict(r, state=None, history=[], replaced_by=None)
    pending = {}
    last, switching = "", None
    for i, event in enumerate(con.execute("SELECT * FROM history ORDER BY seq"), 1):
        e = dict(event)
        require(set(e) == {"seq", "event", "at", "actor", "reason", "order_id"}, "database")
        number, kind = e.pop("order_id"), e["event"]
        require(e.pop("seq") == i and number in rows, "database")
        row = rows[number]
        _actor(e["actor"])
        try:
            moment = datetime.strptime(e["at"], "%Y-%m-%dT%H:%M:%SZ")
        except (ValueError, TypeError):
            raise ValueError(ADVICE["database"]) from None
        require(moment.strftime("%Y-%m-%dT%H:%M:%SZ") == e["at"] and last <= e["at"], "database")
        require(e["reason"] in REASONS if kind == "cancel" else e["reason"] is None, "database")
        old, state = row["replaces"], row["state"]
        if switching:
            require((number, kind, e["at"], e["actor"]) == switching, "database")
        if kind == "draft":
            require(state is None, "database")
            row.update(state="draft", created_at=e["at"])
            if old is not None:
                require(old in rows and old not in pending and rows[old]["state"] == "active"
                        and rows[old]["institution"] == row["institution"], "database")
                pending[old] = number
        elif kind == "replace":
            require(state == "active" and number in pending, "database")
            new = pending.pop(number)
            row.update(state="replaced", replaced_by=new)
            switching = new, "activate", e["at"], e["actor"]
        elif kind == "activate":
            require(state == "draft" and (old is None or switching is not None), "database")
            row["state"], switching = "active", None
        elif kind == "cancel":
            require(state in ("draft", "active"), "database")
            if state == "draft" and old is not None:
                require(pending.pop(old, None) == number, "database")
            row["state"] = "cancelled"
        else:
            require(kind == "release" and state == "active", "database")
        row["history"].append(e)
        last = row["updated_at"] = e["at"]
    require(not switching and all(r["history"] for r in rows.values()), "database")
    return rows, pending, last


def listing(db):
    with _db(db) as con:
        rows, _, _ = _audit(con)
        return sorted(rows.values(), key=lambda x: (x["updated_at"], x["order_id"]), reverse=True)


def _insert(con, number, kind, actor, at, reason=None):
    con.execute("INSERT INTO history(order_id,event,actor,at,reason) VALUES(?,?,?,?,?)",
                (number, kind, actor, at, reason))


def register(db, *, institution, order_id, edition, target, actor, fingerprint, bind, replaces=None):
    _actor(actor)
    _profile(institution, order_id, edition, target, fingerprint)
    with _db(db, write=True) as con:
        rows, pending, last = _audit(con)
        require(order_id not in rows, "duplicate")
        if replaces is not None:
            require(replaces in rows and replaces not in pending and rows[replaces]["state"] == "active"
                    and rows[replaces]["institution"] == institution, "replacement")
        require(utc() >= last, "clock")
        digest = bind()
        require(_valid(r"[0-9a-f]{64}", digest), "digest")
        require(all(r["dispatch_sha256"] != digest for r in rows.values()), "duplicate")
        con.execute("INSERT INTO orders VALUES(?,?,?,?,?,?,?,?)", (order_id, institution, edition, target,
                    receipt.VERSION, fingerprint, digest, replaces))
        at = utc()
        require(at >= last, "clock")
        _insert(con, order_id, "draft", actor, at)
        return _audit(con)[0][order_id]


def transition(db, *, institution, order_id, actor, event, verify=None, reason=None):
    _actor(actor)
    receipt.identity(institution, order_id)
    require(event in ("activate", "release", "cancel"), "transition")
    require(reason in REASONS if event == "cancel" else reason is None, "reason")
    with _db(db, write=True) as con:
        rows, _, last = _audit(con)
        row = rows.get(order_id)
        require(row and row["institution"] == institution, "missing")
        pair = row["replaces"] if event == "activate" else None
        if event == "cancel":
            require(row["state"] in ("active", "draft"), "transition")
        else:
            require(row["state"] == ("draft" if event == "activate" else "active") and callable(verify), "transition")
            if pair is not None:
                require(rows[pair]["state"] == "active", "replacement")
            require(verify(deepcopy(row)) == row["dispatch_sha256"], "digest")
        at = utc()
        require(at >= last, "clock")
        if pair is not None:
            _insert(con, pair, "replace", actor, at)
        _insert(con, order_id, event, actor, at, reason)
        return _audit(con)[0][order_id]


@contextmanager
def status_for(db, digest):
    # Serialize the final reconciliation with cancellation or replacement.
    with _db(db, write=True) as con:
        items = [r for r in _audit(con)[0].values() if r["dispatch_sha256"] == digest]
        require(len(items) == 1, "missing")
        require(items[0]["state"] != "draft", "transition")
        yield items[0]


def snapshot(db, output, *, expected=None):
    """Use the SQLite backup API. A restore always publishes to a different, absent path."""
    _private(output, new=True)
    with TemporaryDirectory(prefix=".ledger-copy-", dir=output.parent) as tmp:
        path = Path(tmp) / "ledger.sqlite3"
        with receipt.io._file(path):
            pass
        with _db(db) as source:
            if expected is not None:
                with receipt.trust._regular(db) as (stream, _):
                    require(file_digest(stream, "sha256").hexdigest() == expected, "backup")
            records = _audit(source)[0]
            dest = sqlite3.connect(path)
            try:
                source.backup(dest)
            finally:
                dest.close()
        require({r["order_id"]: r for r in listing(path)} == records, "backup")
        with receipt.trust._regular(path) as (stream, _):
            digest = file_digest(stream, "sha256").hexdigest()
        _private(output, new=True)
        receipt.io._publish(path, output)
    return dict(records=len(records), sha256=digest)
