"""Validate de-identified synthetic clock samples and compute independent nearest ranks."""
from math import ceil
import json

from scripts.qa_files import _require

ERROR = "수업 인원, 실행 경로, 마감과 접수·채점·공개 기록을 다시 확인하세요."
EDITION = ("standard", "google")
ROUTES = ("all", "web", "ide")
PUBLIC = ("receipt", "published", "visible")
PHASES = PUBLIC + ("wait", "grade", "release", "read")
SERVER = dict(wait="receipt_to_running_seconds", grade="running_to_graded_seconds",
              release="graded_to_publication_seconds", published="receipt_to_publication_seconds")


def match(actual, expected):
    def canonical(data):
        return json.dumps(data, sort_keys=True, allow_nan=False, separators=(",", ":"))
    _require(canonical(actual) == canonical(expected), ERROR)


def _rank(rows, phase, *, ceiling=True):
    # Only compare whole milliseconds. Never round a wait down to the operator's target.
    def seconds(value):
        return (value + 999) // 1000 / 1000 if ceiling else round(value / 1_000_000, 3)

    values = sorted(row[phase] for row in rows)
    return dict(p95=seconds(values[ceil(.95 * len(rows)) - 1]), max=seconds(values[-1]))


def summarize(wave, *, second):
    """Return only approved fixed keys and durations. Never copy the source object to the HTML."""
    _require(type(wave) is dict and set(wave) == {"samples", "server"}, ERROR)
    rows = wave["samples"]
    _require(type(rows) is list and len(rows) == 40, ERROR)
    for row in rows:
        _require(type(row) is dict and set(row) == {*PHASES, "margin", "route", "replay", "slow"}
                 and row["route"] in ("ide", "web")
                 and type(row["replay"]) is bool and type(row["slow"]) is bool, ERROR)
        for key in ("margin", *PHASES):
            _require(type(row[key]) is int and 0 <= row[key] <= 600_000_000, ERROR)
        _require(0 < row["receipt"] <= row["visible"] and row["grade"] > 0
                 and row["published"] == row["wait"] + row["grade"] + row["release"]
                 and row["published"] + row["read"] <= row["visible"] + 1_000
                 and 0 < row["margin"] <= (25_100_000 if second else 100_000_000), ERROR)
    match(rows, sorted(rows, key=lambda row: (row["route"], row["visible"], row["receipt"])))
    # Compare the independently sampled client ledger with the server query.
    expected = {key: _rank(rows, phase, ceiling=False) for phase, key in SERVER.items()}
    match(wave["server"], dict(expected, submissions=40))
    groups = {}
    for route in ROUTES:
        group = [row for row in rows if route == "all" or row["route"] == route]
        count = 40 if route == "all" else 20
        _require(len(group) == count and sum(row["slow"] for row in group) == count // 4
                 and sum(row["replay"] for row in group) == (0 if second else count // 5), ERROR)
        groups[route] = {phase: _rank(group, phase) for phase in PHASES}
    groups["finish"] = dict(min_margin_us=min(r["margin"] for r in rows),
                            max_margin_us=max(r["margin"] for r in rows),
                            visible_after_deadline=sum(r["published"] + r["read"] > r["margin"] for r in rows),
                            published_after_deadline=sum(r["published"] > r["margin"] for r in rows))
    return groups


def public_rows(reports):
    return {edition: {wave: {route: {phase: reports[edition][wave][route][phase] for phase in PUBLIC}
                             for route in ROUTES} for wave in ("first", "second")} for edition in EDITION}
