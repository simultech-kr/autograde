"""Read all three school releases from the original SQLite ledger. Issue only the current one."""
from scripts.build_gradebook_delivery import _private
from scripts.service_school import distribution, report
from scripts.school_ledger import main as legacy

PREVIOUS = "이전 판의 발급 기록입니다. 초안은 취소 후 새 번호로 등록하고 유효한 발급 건은 새 번호로 교체하세요."
RELEASES = (legacy.receipt.VERSION, distribution.PREVIOUS, distribution.VERSION)
store = _private(legacy.store, "6dd5b2596a766a339e4b7ccbcf63ae2cae704cb6cc0d3c5a42d749e375736493")
store.receipt = distribution.receipt
store.require(RELEASES == ("3405e7cc80d5", "3d1ca87cd4ba", "81c570880dc0")
              and store.receipt.VERSION == distribution.VERSION, "database")
_AUDIT, _TRANSITION = store._audit, store.transition


class _Orders:
    """Project releases only for the v1 event reader. Never update or recreate customer rows."""
    def __init__(self, con):
        self.con = con
        self.versions = {}

    def execute(self, query):
        cursor = self.con.execute(query)
        if query != "SELECT * FROM orders":
            return cursor
        return self._project(cursor)

    def _project(self, cursor):
        for raw in cursor:
            row = dict(raw)
            store.require(row.get("release") in RELEASES and "order_id" in row, "database")
            number = row["order_id"]
            store.require(number not in self.versions, "database")
            self.versions[number] = row["release"]
            yield dict(row, release=distribution.VERSION)


def audit(con):
    reader = _Orders(con)
    rows, pending, last = _AUDIT(reader)
    store.require(rows.keys() == reader.versions.keys(), "database")
    for number, row in rows.items():
        version = reader.versions[number]
        row["release"] = version
        if row["replaces"] is not None:
            prior = reader.versions[row["replaces"]]
            # Compare the release sequence, not the (unordered) Git hashes.
            store.require(RELEASES.index(prior) <= RELEASES.index(version), "database")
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
