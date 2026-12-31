"""Use the existing SQLite register for current and previous institutions, without migration."""
from scripts.build_gradebook_delivery import _private
from scripts.deadlines_school import distribution, report
from scripts.school_ledger import main as legacy


store = _private(legacy.store, "6dd5b2596a766a339e4b7ccbcf63ae2cae704cb6cc0d3c5a42d749e375736493")
store.receipt = distribution.receipt
_AUDIT, _TRANSITION = store._audit, store.transition
_ALLOWED = frozenset((distribution.PREVIOUS, distribution.VERSION))
PREVIOUS = "이전 판의 발급 기록입니다. 신규 발급 번호로 교체하거나 이전 판 전용 자료를 확인하세요."


class _PriorOrders:
    """Supply the v1 event reader with one version of its expected order schema.

    Check both supported releases first, keep actual releases apart from the
    event projection, then restore them to the audited rows. No writes, schema
    changes, metadata replacement or loosening of old event checks in SQLite.
    """
    def __init__(self, connection):
        self.connection = connection
        self.versions = {}

    def execute(self, query):
        cursor = self.connection.execute(query)
        if query != "SELECT * FROM orders":
            return cursor
        normalized = []
        for row in cursor:
            data = dict(row)
            store.require(data.get("release") in _ALLOWED and "order_id" in data, "database")
            self.versions[data["order_id"]] = data["release"]
            normalized.append(dict(data, release=distribution.VERSION))
        return normalized


def audit(con):
    reader = _PriorOrders(con)
    rows, pending, last = _AUDIT(reader)
    store.require(reader.versions.keys() == rows.keys(), "database")
    for number, row in rows.items():
        row["release"] = reader.versions[number]
    # The new issuer can replace earlier shipments. A historical successor
    # may never take the place of an already-issued current shipment.
    for row in rows.values():
        if row["replaces"] and row["release"] == distribution.PREVIOUS:
            store.require(rows[row["replaces"]]["release"] == distribution.PREVIOUS, "database")
    return rows, pending, last


def transition(db, *, event, verify=None, **args):
    def current(row):
        distribution.receipt.need(row["release"] == distribution.VERSION, PREVIOUS)
        return verify(row)
    return _TRANSITION(db, event=event, verify=current if callable(verify) else None, **args)


store._audit = audit
store.transition = transition
issuer = _private(legacy, "8d7ccb758d2d247b16a06879c981e0ccc3368176466a306dda115b3761137969")
issuer.report = report
issuer.store, issuer.receipt = store, distribution.receipt
issuer.kit, issuer.bundle = distribution.kit, distribution
issuer.ADVICE = dict(issuer.ADVICE, source=distribution.ERROR, previous=PREVIOUS)
operate = issuer.operate
ADVICE = issuer.ADVICE
