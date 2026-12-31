"""Offline school review supplement. All source material stays outside the signed shipment."""
from base64 import b64encode
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

from scripts.deadlines_school import distribution as school
from scripts.qa_files import _read, _require

HERE = Path(__file__).resolve().parent
VERSION = school.VERSION
NAME = f"Autograde-School-Evidence-{VERSION}.html"
ERROR = "학교 수령본과 포털·채점기 원본, 고지 자료의 지문을 확인하세요."
LIMIT = 8 << 20
FLAGS = dict(school.disclosure.history.base.FLAGS, document_signed=False, delivery_signature_checked=False)
digest = school.digest
encode = school.receipt.encode


def page(template, payload):
    """The JSON packet is inert. Only the exact local script and stylesheet can execute."""
    text = _read(HERE / (template + ".html"), 48 << 10).decode()
    for suffix in ("css", "js"):
        value = _read(HERE / (template + "." + suffix), 64 << 10).decode().replace("\r\n", "\n").strip()
        code, pin = "{{" + suffix + "}}", "{{" + suffix + "_hash}}"
        _require(text.count(code) == text.count(pin) == 1, ERROR)
        text = text.replace(code, value).replace(pin, b64encode(sha256(value.encode()).digest()).decode())
    _require(text.count("{{packet}}") == 1, ERROR)
    data = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return text.replace("{{packet}}", b64encode(data).decode()).encode()


def _originals(groups):
    """Never normalize an original, conflate a nested candidate with a direct notice or infer a grant."""
    originals, libraries, count = {}, set(), 0
    for group, texts in groups:
        seen = set()
        for lib in group["libraries"]:
            _require(lib["name"] not in libraries and lib["sources"] and lib["scope"], ERROR)
            libraries.add(lib["name"])
            for source in lib["sources"]:
                _require(source["url"].startswith("https://") and len(source["sha256"]) == 64, ERROR)
                for ref in source["notices"]:
                    key = ref["sha256"]
                    body = texts.get(key)
                    _require(body and digest(body) == key and ref["path"] and body.decode().strip()
                             and originals.setdefault("sources/" + key + ".txt", body) == body, ERROR)
                    seen.add(key)
                    count += 1
        _require(seen == texts.keys(), ERROR)
    return originals, dict(sources=len(libraries), texts=len(originals), references=count)


def _zip(files):
    """Build a deterministic, flat ZIP with no scripts, packages or customer identifiers from the operator."""
    stream = BytesIO()
    with ZipFile(stream, "w", compression=ZIP_DEFLATED) as archive:
        for name, content in sorted(files.items()):
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100600 << 16
            archive.writestr(entry, content, compress_type=ZIP_DEFLATED, compresslevel=9)
    raw = stream.getvalue()
    with ZipFile(BytesIO(raw)) as archive:
        _require(archive.namelist() == sorted(files)
                 and all(archive.read(n) == data for n, data in files.items()), ERROR)
    return raw


def _publish_profile(index, files):
    index = dict(index, files={name: digest(raw) for name, raw in files.items()})
    files["index.json"] = encode(index)
    files["START.html"] = page("book", index)
    files["SHA256SUMS"] = "".join(f"{digest(b)}  {name}\n" for name, b in sorted(files.items())).encode()
    return _zip(files)


def _gap_sources(portal, notices, texts):
    """Expose only the repository references already included for this specific CPU."""
    docs = {}
    for gap in portal["missing_direct_notice"]:
        for ref in gap["sources"]:
            pin = ref["sha256"]
            body = texts[pin]
            marker = f"----- SHA-256 {pin} -----\n".encode()
            _require(digest(body) == pin and marker + body + b"\n" in notices, ERROR)
            docs["sources/" + pin + ".txt"] = body
    return docs


def _profile(key, inputs, downloads, env, vips, grader, files, originals, totals):
    portal = json.loads(downloads["details"])
    edition, target = key.split("-", 1)
    cpu = target.split("-")[1]
    mark = portal["embedded_markers"]
    pins = {r["name"]: r["pin"] for r in portal["missing_direct_notice"]}
    target_image = vips["targets"][target]
    _require(portal["release"] == VERSION and (portal["edition"], portal["target"]) == (edition, target)
             and digest(downloads["notices"]) == portal["notices_sha256"]
             and digest(downloads["bom"]) == portal["bom_sha256"]
             and all(portal[k] is False for k in (*school.disclosure.history.base.FLAGS, "document_signed"))
             and len(pins) == 5 and pins["@next/env"] == env["sha256"] and env["exact_rebuild"] is True
             and target_image["sha256"] == portal["vips"]["sha256"] == pins[target_image["package"]]
             and target_image["native_sha256"] == portal["vips"]["native_sha256"]
             and set(mark) == {"client-only", "server-only"}
             and all(row["release_notice_confirmed"] is False for row in mark.values())
             and pins["client-only"] == mark["client-only"]["sha256"], ERROR)
    grader = grader["targets"][cpu]
    _require(grader["name"] == school.receipt.grader(target)
             and set(inputs) == {"components.html", grader["name"], "grader-notices.txt"}
             and inputs[grader["name"]] == dict(sha256=grader["sha256"], size=grader["size"])
             and inputs["grader-notices.txt"] == school.receipt.item(files[grader["notice"]])
             and inputs["grader-notices.txt"]["sha256"] == grader["notice_sha256"]
             and digest(files[grader["bom"]]) == grader["bom_sha256"], ERROR)
    image = {k: v for k, v in vips.items() if k != "targets"}
    image["target"] = target_image
    title = school.order.offline.LABELS[edition] + " · " + school.order.offline.TARGETS[target]
    index = dict(schema="autograde.school-evidence.v1", release=VERSION, profile=key, title=title,
                 inputs=inputs, school_sha256=school.INDEX_SHA, portal=portal, grader=grader, env=env,
                 vips=image, totals=totals, **FLAGS)
    docs = {name: files[name] for name in (grader["bom"], grader["notice"])}
    docs.update({"portal.cdx.json": downloads["bom"], "portal-notices.txt": downloads["notices"]})
    docs.update(downloads["gap_sources"])
    raw = _publish_profile(index, {**docs, **originals})
    row = dict(inputs=inputs, title=title, cpu=cpu, kit=portal["kit"], runtime=grader["runtime"]["python_version"],
               grader=grader["totals"]["components"], python=portal["python"], npm=portal["npm"],
               package=f"Autograde-Evidence-{VERSION}-{key}.zip", **school.receipt.item(raw))
    return row, raw


def _chunks(raw, pool):
    """Store each ZIP record once. Chrome only joins bytes and checks the complete ZIP before download."""
    with ZipFile(BytesIO(raw)) as archive:
        offsets = [entry.header_offset for entry in archive.infolist()] + [len(raw)]
    keys = []
    for start, end in zip(offsets, offsets[1:]):
        piece = raw[start:end]
        key = digest(piece)
        _require(pool.setdefault(key, piece) == piece, ERROR)
        keys.append(key)
    _require(b"".join(pool[key] for key in keys) == raw, ERROR)
    return keys


def portals(media):
    """Rebuild precisely the component pages the school receiver would copy."""
    source = school.disclosure
    data = source.inputs(media)
    config = school._index()["profile"]
    for key, row in data["inv"]["profiles"].items():
        inputs = dict(config["graders"][row["target"].split("-")[1]])
        parts = source.files(media, data, row["edition"], row["target"])
        reference = source.installed_reference.reference(media, data["inv"], key)
        html = source.render(parts, reference)
        inputs["components.html"] = school.receipt.item(html)
        _require(inputs["components.html"] == config["pages"][key], ERROR)
        parts["gap_sources"] = _gap_sources(json.loads(parts["details"]), parts["notices"], data["texts"])
        yield key, inputs, parts, html


def assemble(media: Path):
    from . import env, grader, vips

    _require(media.is_absolute() and media.resolve(strict=True) == media, ERROR)
    inventory = school.deadlines_components.inventory(media)
    env_report, env_text = env.collect(media, inventory)
    native, native_text = vips.collect(media, inventory)
    grading, documents = grader.collect(media)
    _require(grading["release"] == native["release"] == VERSION == inventory["release"]
             and grading["school_sha256"] == school.INDEX_SHA, ERROR)
    originals, totals = _originals(((native, native_text), (env_report, env_text)))
    profiles, pool = {}, {}
    for key, inputs, parts, _ in portals(media):
        row, raw = _profile(key, inputs, parts, env_report, native, grading, documents, originals, totals)
        profiles[key] = dict(row, pieces=_chunks(raw, pool))
    _require(len(profiles) == len({r["inputs"]["components.html"]["sha256"] for r in profiles.values()}) == 6
             and totals["sources"] == 31, ERROR)
    data = dict(profiles=profiles, release=VERSION, totals=totals,
                blocks={pin: b64encode(piece).decode() for pin, piece in pool.items()})
    raw = page("match", data)
    _require(len(raw) <= LIMIT, ERROR)
    evidence = dict(release=VERSION, name=NAME, totals=totals, records=len(pool),
                    profiles={k: {n: v for n, v in p.items() if n != "pieces"} for k, p in profiles.items()},
                    **school.receipt.item(raw), **FLAGS)
    return raw, evidence
