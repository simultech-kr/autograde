"""Resolve the two single-architecture grader images' installed Debian requirements.

Only mandatory relationships in dpkg status are edges. Choose the first
satisfied alternative, not every package which might satisfy a dependency.
Reject unsupported syntax or ambiguous providers rather than guessing.
"""
from __future__ import annotations

from collections import defaultdict
from hashlib import sha256
import re

from scripts.classroom55.debian_evidence import _declarations
from scripts.delivery_signature.verify import _require
from scripts.grading import python_runtime_inventory as oci


_FIELDS = {"Depends", "Pre-Depends", "Provides"}
_LOWER = {k.lower() for k in _FIELDS}
_TERM = re.compile(rf"({oci.PACKAGE.pattern})(?: *\( *(<<|<=|=|>=|>>) *({oci.VERSION.pattern}) *\))?")


def _version(value):
    """Debian epochs, upstream versions and the optional final Debian revision."""
    epoch, colon, rest = value.partition(":")
    if not colon:
        epoch, rest = "0", value
    upstream, dash, revision = rest.rpartition("-")
    if not dash:
        upstream, revision = rest, "0"
    _require(oci.VERSION.fullmatch(value) and epoch.isdigit()
             and re.fullmatch(r"[0-9][A-Za-z0-9.+:~-]*", upstream)
             and re.fullmatch(r"[A-Za-z0-9.+~]+", revision), "dpkg 버전 형식을 확인하세요.")
    return int(epoch), upstream, revision


def _order(text):
    # Within a non-numeric part, tilde sorts before even the end of a
    # string. Letters precede punctuation regardless of ASCII code point.
    if not text or text[0].isdigit():
        return 0
    if text[0] == "~":
        return -1
    return ord(text[0]) + (0 if text[0].isalpha() else 256)


def _part(a, b):
    while a or b:
        while (a and not a[0].isdigit()) or (b and not b[0].isdigit()):
            delta = _order(a) - _order(b)
            if delta:
                return delta
            a, b = a[1:], b[1:]
        left, right = re.match(r"[0-9]*", a)[0], re.match(r"[0-9]*", b)[0]
        delta = int(left or "0") - int(right or "0")
        if delta:
            return delta
        a, b = a[len(left):], b[len(right):]
    return 0


def _matches(version, op, required):
    if op is None:
        return True
    if version is None:
        # An unversioned Provides never inherits the provider's version.
        return False
    e, upstream, revision = _version(version)
    other, u, r = _version(required)
    delta = e - other or _part(upstream, u) or _part(revision, r)
    return {"<<": delta < 0, "<=": delta <= 0, "=": delta == 0, ">=": delta >= 0, ">>": delta > 0}[op]


def _term(expression):
    result = _TERM.fullmatch(expression.strip(" "))
    _require(result, "지원하지 않는 dpkg 의존 관계입니다.")
    if result[3]:
        _version(result[3])
    return result.groups()


def _records(status, cpu, packages):
    _require(cpu in ("amd64", "arm64") and isinstance(status, bytes) and 0 < len(status) <= 2 << 20
             and isinstance(packages, list), "dpkg 자료와 CPU를 확인하세요.")
    known = _declarations(status, cpu)
    pin = sha256(status).hexdigest()
    expected = {}
    for row in packages:
        _require(isinstance(row, dict) and isinstance(row.get("name"), str) and row["name"] in known
                 and row["name"] not in expected and row.get("status_sha256") == pin,
                 "dpkg 목록이나 원본 지문이 다릅니다.")
        expected[row["name"]] = (row.get("version"), row.get("arch"))
    _require(expected.keys() == known.keys(), "dpkg 패키지 목록이 불완전합니다.")
    result = {}
    for block in status.decode().rstrip("\n").split("\n\n"):
        fields = {}
        previous = None
        for line in block.split("\n"):
            if line.startswith((" ", "\t")):
                _require(previous not in _FIELDS, "여러 줄 dpkg 의존 관계는 지원하지 않습니다.")
                continue
            key, _, value = line.partition(":")
            if key.lower() in _LOWER:
                _require(key in _FIELDS and value.startswith(" "), "dpkg 필드 형식을 확인하세요.")
            fields[key] = value.removeprefix(" ")
            previous = key
        name, version = fields["Package"], fields["Version"]
        _version(version)
        _require((version, fields["Architecture"]) == expected[name], "dpkg 버전 또는 CPU가 다릅니다.")
        result[name] = fields
    return result


def resolve(cpu: str, status: bytes, packages: list[dict]) -> dict:
    records = _records(status, cpu, packages)
    providers = defaultdict(dict)
    for name, row in records.items():
        if "Provides" in row:
            for item in row["Provides"].split(","):
                alias, op, version = _term(item)
                _require(op in (None, "=") and name not in providers[alias], "dpkg Provides를 확인하세요.")
                providers[alias][name] = version

    def ref(name):
        return f"{cpu}:debian:{name}"

    counts = dict(packages=len(records), depends=0, pre_depends=0, alternatives=0, virtual=0,
                  provides=sum(map(len, providers.values())))
    edges, excluded = {}, []
    for source, row in sorted(records.items()):
        targets = set()
        for field in ("Depends", "Pre-Depends"):
            if field not in row:
                continue
            for clause in row[field].split(","):
                counts[field.lower().replace("-", "_")] += 1
                choices = [expr.strip(" ") for expr in clause.split("|")]
                counts["alternatives"] += int(len(choices) > 1)
                selected = None
                skipped = []
                for expr in choices:
                    name, op, required = _term(expr)
                    if selected is not None:
                        skipped.append((expr, "alternative-not-selected"))
                        continue
                    if name in records and _matches(records[name]["Version"], op, required):
                        selected = name
                        continue
                    options = providers.get(name, {})
                    candidates = [n for n, v in options.items() if _matches(v, op, required)]
                    _require(len(candidates) <= 1, "dpkg 가상 패키지 제공자가 여러 개입니다.")
                    if candidates:
                        selected = candidates[0]
                        counts["virtual"] += 1
                    else:
                        skipped.append((expr, "version-mismatch" if name in records or options else "not-installed"))
                _require(selected and selected != source, f"dpkg 필수 의존 관계를 확인하세요. {source} · {field}")
                targets.add(ref(selected))
                excluded.extend(dict(source=ref(source), field=field, target=expr,
                                     selected=ref(selected), reason=reason) for expr, reason in skipped)
        edges[ref(source)] = sorted(targets)
    counts["edges"] = sum(map(len, edges.values()))
    return dict(edges=edges, excluded=excluded, counts=counts)
