"""Match installer, Python service, browser and grader evidence on CPython 3.12.

The caller authenticates the kit, inspection, prior report and grader bytes
against independent pins. No prior first-party wheel or approval is carried
over. The grader is a separate delivery, not a file shipped inside the kit.
"""
from __future__ import annotations

from collections import Counter
from hashlib import sha256
import io
import json
from pathlib import Path
import tarfile
from zipfile import ZipFile, BadZipFile
import zlib

if __package__:
    from . import delivery_wheels as wheels_api
    from .delivery_signature.verify import _regular
    from .installation_review import kit as reference, python_env
else:
    import delivery_wheels as wheels_api
    from delivery_signature.verify import _regular
    from installation_review import kit as reference, python_env


_PRIOR = "Autograde-Python-Kit-Notices-R10.28/"
_PIP = "2cd581cf58ab7fcfca4ce8efa6dcacd0de5bf8d0a3eb9ec927e07405f4d9e2a2"
_REQ = "release/server-requirements.txt"
_GROUPS = {"학생 실습실": 9, "격리 채점기": 124, "pip 내장": 18, "서버 내장 명세": 41}
_require = wheels_api._require


def _hash(raw):
    return sha256(raw).hexdigest()


def _prior(data):
    with ZipFile(io.BytesIO(data)) as archive:
        members = wheels_api._members(archive)
        report = reference._json(wheels_api._read(archive, members[_PRIOR + "review.json"], 2 << 20))
        _require(report["release"] == "R10.28" and len(report["notices"]) == 228,
                 "Wrong reference notice inventory")
        files = {}
        for path, digest in report["notices"].items():
            _require(path.startswith("notices/") and path.endswith(".txt"), "Unexpected reference notice")
            raw = wheels_api._read(archive, members[_PRIOR + path], 2 << 20)
            _require(_hash(raw) == digest, "Reference notice mismatch")
            files[path] = raw
    return report, files


def _pins(kit, inventory, report):
    _require(inventory["schema"] == "autograde.installation-review.v1" and inventory["passed"] is True
             and inventory["changed_sources"] == [] and inventory["kit_sha256"] == _hash(kit),
             "Installation report does not match this kit")
    with tarfile.open(fileobj=io.BytesIO(kit), mode="r:gz") as archive:
        def source(name):
            entry = archive.getmember("Autograde-Institution-Python/source/" + name)
            _require(entry.isfile() and 0 < entry.size <= 8 << 20, "Unexpected source entry")
            return archive.extractfile(entry).read()

        locks = report["installation_locks"]
        _require(set(locks) == {"uv.lock", _REQ, "web/package.json", "web/package-lock.json"}
                 and all(_hash(source(k)) == v for k, v in locks.items()), "Dependency locks changed")
        lab = source(reference.LAB)
        reference._check_lab(lab)
        observed = inventory["practice_lab"]
        _require(observed["matched"] is True and _hash(lab) == observed["expected_sha256"] == report["input_sha256"]["lab"]
                 and observed["expected_page_sha256"] == report["browser_lab_sha256"] == reference.PAGE_SHA256,
                 "Browser runtime mismatch")
        return source(_REQ)


def _grader(grader, report, files):
    with ZipFile(io.BytesIO(grader)) as archive:
        members = wheels_api._members(archive)
        facts = reference._json(wheels_api._read(archive, members["inventory.json"], 2 << 20))
        facts.pop("upstream", None)
        _require(facts == report["image"] and facts["arch"] == "arm64" and not facts["missing_notices"],
                 "Grading image inventory mismatch")
        _require(_hash(wheels_api._read(archive, members["python.tar"], 64 << 20)) == facts["archive_sha256"],
                 "Grading image changed")
        for key, digest in facts["notices"].items():
            raw = wheels_api._read(archive, members[key], 2 << 20)
            _require(raw == files[report["image_notice_root"] + key] and _hash(raw) == digest,
                     "Grader notices changed")
        return facts["archive_sha256"]


def _requirements(pins):
    # Match the applicable CPython markers first, then bind hashes to the
    # specific distribution and version, never to the requirements file as a whole.
    versions = python_env._requirements(pins, 12)
    allowed = {}
    for line in pins.decode("ascii").replace("\\\r\n", " ").replace("\\\n", " ").splitlines():
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        requirement, *hashes = line.split("--hash=sha256:")
        pin, _, marker = requirement.strip().partition(" ; ")
        if marker and not all(python_env._applies(term, 12) for term in marker.split(" and ")):
            continue
        name, version = pin.split("==")
        allowed[python_env._canonical(name)] = (version, {d.strip() for d in hashes})
    _require({n: v for n, (v, _) in allowed.items()} == versions, "Python requirement markers differ")
    return allowed


def _wheel(path, observed, allowed):
    match = wheels_api.WHEEL.fullmatch("server/offline/" + path.name)
    _require(match and wheels_api._canonical(match[2]) == observed["name"] and match[3] == observed["version"],
             "Unexpected wheel name")
    with _regular(path) as (stream, size):
        _require(0 < size <= 32 << 20, "Unexpected wheel size")
        raw = stream.read(size + 1)
    digest = _hash(raw)
    _require(len(raw) == size and digest in allowed, "Python wheel digest mismatch")
    notices = {}
    with ZipFile(io.BytesIO(raw)) as archive:
        info = wheels_api._inspect(archive, match, notices)
        meta = f"{match[2]}-{match[3]}.dist-info"
        metadata = archive.read(meta + "/METADATA")
        _require(_hash(metadata) == observed["manifest_sha256"]
                 and python_env._metadata(metadata) == (observed["name"], observed["version"], observed["license"])
                 and observed["path"] == "lib/python3.12/site-packages/" + meta and notices,
                 "Installed Python metadata mismatch or no notice")
    return dict(name=observed["name"], version=info["version"], license=info["declared"],
                path=observed["path"], wheel=path.name, sha256=digest, manifest_sha256=observed["manifest_sha256"],
                group="설치 도구" if observed["status"] == "tool" else "기관 서버",
                status="설치 명세와 wheel 대조", notices=info["notices"]), notices


def _python(pins, inventory, report, files, wheels, pip_wheel):
    allowed = _requirements(pins)
    allowed["pip"] = ("24.2", {_PIP})
    rows = [r for r in inventory["components"] if r["ecosystem"] == "python" and not r["first_party"]]
    _require(len(rows) == len(allowed) and {r["name"]: r["version"] for r in rows} ==
             {name: v for name, (v, _) in allowed.items()}, "Incomplete installed Python dependencies")
    baseline = {wheels_api._canonical(r["name"]): r for r in report["wheels"] if not r["first_party"]}
    _require(len(baseline) == 9 and set(allowed) - set(baseline) == {"click", "uvicorn", "h11", "pip"},
             "Unexpected prior Python dependency set")
    result = {}
    for observed in sorted(rows, key=lambda r: r["name"]):
        name = observed["name"]
        version, hashes = allowed[name]
        _require(observed["status"] == ("tool" if name == "pip" else "present"), "Unexpected Python role")
        if name == "pip":
            path = pip_wheel
        else:
            path, = wheels.glob(f"{name.replace('-', '_')}-{version}-*.whl")
        row, direct = _wheel(path, observed, hashes)
        if name in baseline:
            previous = baseline[name]
            _require(previous["sha256"] == row["sha256"] and previous["version"] == version
                     and previous["notices"] == row["notices"] and all(files[k] == v for k, v in direct.items()),
                     "Cannot reuse evidence for a different Python wheel")
        else:
            _require(not files.keys() & direct.keys(), "Duplicate Python notice")
            files.update(direct)
        result[name] = row
    return result


def _linked_rows(report, server, image_digest):
    payloads = {
        "학생 실습실": (reference.LAB + "!/" + reference.PAGE, report["browser_lab_sha256"]),
        "서버 내장 명세": (server["cryptography"]["wheel"], server["cryptography"]["sha256"]),
        "격리 채점기": ("Autograde-Python-Grader-linux-arm64.pyz!/python.tar", image_digest),
        "pip 내장": ("Autograde-Python-Grader-linux-arm64.pyz!/python.tar", image_digest),
    }
    rows = []
    for item in report["components"]:
        group = item["group"]
        if group == "교수자 서버":
            continue  # Recomputed from observed dist-info and the actual wheel.
        payload, digest = payloads[group]
        links = [path for _, path in item["links"]]
        _require(links and (group != "서버 내장 명세" or item["payload"] == "server/offline/" + payload),
                 "Unexpected prior evidence")
        rows.append(dict(group=group, name=item["name"], version=item["version"], license=item["label"],
                         status=item["status"], notices=links, path=payload, location=item["location"],
                         sha256=digest, attention=item["attention"], note=item["note"]))
    _require(Counter(r["group"] for r in rows) == _GROUPS, "Incomplete browser, server or grader references")
    return rows


def collect(kit: bytes, inventory: dict, prior: bytes, grader: bytes, wheels: Path,
            pip_wheel: Path) -> tuple[list[dict], dict[str, bytes]]:
    """Return original texts and scoped observations, never a redistribution decision."""
    try:
        report, files = _prior(prior)
        pins = _pins(kit, inventory, report)
        digest = _grader(grader, report, files)
        server = _python(pins, inventory, report, files, wheels, pip_wheel)
        rows = list(server.values()) + _linked_rows(report, server, digest)
        _require({p for row in rows for p in row["notices"]} == files.keys(), "Incomplete notice references")
        return rows, files
    except (KeyError, TypeError, AttributeError, OSError, BadZipFile, tarfile.TarError, EOFError, zlib.error):
        raise ValueError("Incomplete or invalid Python, browser or grader evidence") from None
