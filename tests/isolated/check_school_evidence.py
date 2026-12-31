"""Verify the downloadable school evidence without running JS, supplier code or a grader.

Requires the local CycloneDX schema environment. The receiver's reviewed page,
its actual browser downloads and the two grader attachments are independent
reference points. No archives are extracted and no network access is used.
"""
from argparse import ArgumentParser
from base64 import b64decode, b64encode
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile
import zlib

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
try:
    import check_cyclonedx_schema as cdx
finally:
    sys.path.pop(0)

ROOT = HERE.parents[1]
ASSETS = ROOT / "docs/testing/assets"
TEMPLATES = ROOT / "scripts/school_evidence"
RELEASE = "3d1ca87cd4ba"
NAME = "Autograde-School-Evidence-" + RELEASE + ".html"
EDITION = {"standard": "표준판", "google": "Google 연동판"}
TARGET = {"macos-arm64": "Mac · Apple Silicon", "ubuntu-amd64": "Ubuntu 24.04 · AMD64",
          "ubuntu-arm64": "Ubuntu 24.04 · ARM64"}
PROFILES = {e + "-" + t for e in EDITION for t in TARGET}
SCHOOL = "42b6182a57fd4d5eba01d316da738cb7bf19f3ab7838fd0ed8b663b7b8fb1154"
PROOFS = {
    "school": SCHOOL,
    "disclosure-browser": "5521ecf3e2fa92b9f8a25dbdd2a57dd97330a30dede5edd81253782f00d7e17b",
    "components": "307a67d94c4a26800d24fe8b30e4ff6c3574c5f5b081c02590fb7bd5840aa761",
    "offline-profiles": "253bfb2c139204b56dcaa44666f0e505df8b6330cecf7bea5febe65d2bf5e490",
}
FLAGS = dict.fromkeys(("full_sbom", "license_review_complete", "production_approved", "redistribution_approved",
                       "installed_environment_checked", "document_signed", "delivery_signature_checked"), False)
TOTALS = dict(sources=31, references=96, texts=86)
# Pin only the source comparisons and the CPU-specific summaries. Revisions
# to the guide and its layout should never change these or the school records.
ENV = "30aa426aa369754240dbe2e7aa95d8abac5241ad04ba6d91aa6ab01f7b5ebb99"
NATIVE = "515168098182449c65f681cd89905c71233155b99fa9b14bfd27f3f8f76e0dd1"
GRADERS = {"amd64": "6d8b00760e45be185fe319a3df9ab290bc981dbf19ef9435dc2d4959b936cef7",
           "arm64": "4d82406cadb98ee2c40298804d15b62616b9f1f9e482452f0f40436c59d0259b"}


def check(condition, message):
    if not condition:
        raise ValueError(message)


def digest(data):
    return sha256(data).hexdigest()


def parse(data):
    return json.loads(data.decode("utf-8"), object_pairs_hook=cdx.unique_keys, parse_constant=cdx.reject_constant)


def pretty(data):
    return (json.dumps(data, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()


def read(path, limit, pin=None):
    check(path.is_file() and not path.is_symlink() and 0 < path.stat().st_size <= limit, path.name)
    with path.open("rb") as stream:
        raw = stream.read(limit + 1)
    check(len(raw) <= limit and (pin is None or digest(raw) == pin), path.name)
    return raw


def packet(raw, template):
    """Require the exact markup, scripts and styles, including their CSP hashes."""
    page = read(TEMPLATES / (template + ".html"), 64 << 10)
    for ext in ("css", "js"):
        body = read(TEMPLATES / (template + "." + ext), 64 << 10).replace(b"\r\n", b"\n").strip()
        page = page.replace(("{{" + ext + "}}").encode(), body)
        page = page.replace(("{{" + ext + "_hash}}").encode(), b64encode(sha256(body).digest()))
    before, after = page.split(b"{{packet}}")
    check(raw.startswith(before) and raw.endswith(after) and b'id="packet"' in before, template)
    data = raw[len(before):-len(after)]
    content = parse(b64decode(data, validate=True))
    canonical = json.dumps(content, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    check(b64encode(canonical) == data, "non-canonical packet")
    return content


def unpack(raw, pieces):
    """Each piece holds one local file. The last also contains the central directory."""
    check(raw.endswith(b"\0\0") and raw[-22:-18] == b"PK\x05\x06", "ZIP trailer")
    with ZipFile(BytesIO(raw)) as archive:
        entries = archive.infolist()
        check(0 < len(entries) == len(pieces) < 128 and archive.namelist() == sorted(set(archive.namelist()))
              and not archive.comment and sum(i.file_size for i in entries) < 12 << 20, "ZIP index")
        files = {}
        offset = 0
        for i, piece in zip(entries, pieces, strict=True):
            check(i.header_offset == offset and i.filename == i.orig_filename and i.filename.isascii()
                  and i.compress_type == ZIP_DEFLATED and i.flag_bits == 0 and not i.extra and not i.comment
                  and i.date_time == (1980, 1, 1, 0, 0, 0) and i.create_system == 3
                  and i.internal_attr == i.volume == i.reserved == 0 and i.external_attr == 0o100600 << 16
                  and 0 < i.file_size <= 3 << 20, "ZIP member")
            header = i.FileHeader(False)
            check(piece.startswith(header), "local ZIP header")
            end = offset + len(header) + i.compress_size
            offset += len(piece)
            check(end == (archive.start_dir if i == entries[-1] else offset), "ZIP piece boundary")
            files[i.filename] = archive.read(i)
    expected = b"".join(f"{digest(data)}  {name}\n".encode() for name, data in sorted(files.items())
                        if name != "SHA256SUMS")
    check(files.pop("SHA256SUMS") == expected, "ZIP SHA256SUMS")
    index = files.pop("index.json")
    info = packet(files.pop("START.html"), "book")
    check(index == pretty(info) and info["files"] == {name: digest(data) for name, data in files.items()},
          "index or book links")
    return info, files


def references(info, files):
    """Follow every source-document link. Omitted and unreferenced bodies both fail."""
    native, env = info["vips"], info["env"]
    target = {k: v for k, v in info["portal"]["vips"].items() if k != "components"}
    check(digest(pretty({k: v for k, v in native.items() if k != "target"})) == NATIVE
          and native["target"] == target and native["original_build_reproduced"] is False, "libvips target")
    evidence = read(ASSETS / "grade214/env/rebuild.json", 32768, ENV)
    check(pretty(env) == pretty(dict(parse(evidence), report_sha256=ENV))
          and env["exact_rebuild"] is True, "env comparison")
    refs = []
    names = set()
    for library in native["libraries"] + env["libraries"]:
        names.add(library["name"])
        for source in library["sources"]:
            for ref in source["notices"]:
                pin = ref["sha256"]
                name = f"sources/{pin}.txt"
                check(re.fullmatch("[0-9a-f]{64}", pin) and digest(files[name]) == pin
                      and files[name].decode().strip(), "source link")
                refs.append(name)
    check(info["totals"] == TOTALS == dict(sources=len(names), texts=len(set(refs)), references=len(refs)),
          "source coverage")
    for gap in info["portal"]["missing_direct_notice"]:
        for entry in gap["sources"]:
            pin = entry["sha256"]
            name = f"sources/{pin}.txt"
            check(digest(files[name]) == pin and f"----- SHA-256 {pin} -----\n".encode() + files[name] + b"\n"
                  in files["portal-notices.txt"], "portal reference")
            refs.append(name)
    return set(refs)


def validate_bom(raw, checker):
    data = parse(raw)
    check(data["bomFormat"] == "CycloneDX" and data["specVersion"] == "1.6"
          and data["compositions"][0]["aggregate"] == "incomplete", "partial inventory")
    error = next(checker.iter_errors(data), None)
    if error:
        raise ValueError(f"CycloneDX {error.json_path} {error.validator}")
    return data


def portal(media, evidence, checker, key, details, files):
    edition, target = key.split("-", 1)
    browser = evidence["disclosure-browser"]["download_sha256"][key]
    source = evidence["components"]["profiles"][key]
    kit = evidence["offline-profiles"]["profiles"][key]
    bom, notice = files["portal.cdx.json"], files["portal-notices.txt"]
    check(digest(pretty(details)) == browser["details"] and details["release"] == RELEASE
          and details["edition"] == edition and details["target"] == target
          and details["source_bundle_sha256"] == source["bundle_sha256"]
          and details["installer_sha256"] == kit["installer_sha256"] and details["kit_sha256"] == kit["sha256"]
          and details["npm"] == kit["npm"] == source["npm"] and details["python"] == kit["python"] == source["python"]
          and len(details["missing_direct_notice"]) == source["missing_direct"] == 5, key + " disclosure")
    original = media / ("Autograde-Components-" + RELEASE) / "sbom" / (key + ".cdx.json")
    check(details["bom_sha256"] == browser["bom"] == source["bom_sha256"] == digest(bom)
          and bom == read(original, 512 << 10) and digest(notice) == details["notices_sha256"] == browser["notices"],
          key + " portal documents")
    top = validate_bom(bom, checker)["metadata"]["component"]
    props = {p["name"]: p["value"] for p in top["properties"]}
    check(top["hashes"] == [dict(alg="SHA-256", content=kit["installer_sha256"])]
          and props["autograde:profile"] == key and top["version"] == RELEASE, key + " installer")


def grader(profile, checker, cpu, entry, files):
    expected = profile["graders"][cpu]
    name = f"Autograde-Python-Grader-linux-{cpu}.pyz"
    check(digest(pretty(entry)) == GRADERS[cpu] and entry["name"] == name
          and expected[name] == dict(size=entry["size"], sha256=entry["sha256"])
          and entry["runtime"]["runner_image"] == profile["images"][cpu], cpu + " image")
    bom, notice = files[entry["bom"]], files[entry["notice"]]
    check(entry["bom"] == f"grader-linux-{cpu}.cdx.json" and entry["notice"] == f"grader-linux-{cpu}.txt"
          and digest(bom) == entry["bom_sha256"] and digest(notice) == entry["notice_sha256"]
          and expected["grader-notices.txt"] == dict(size=len(notice), sha256=digest(notice)), cpu + " attachments")
    data = validate_bom(bom, checker)
    props = {r["name"]: r["value"] for r in data["metadata"]["component"]["properties"]}
    check(props["autograde:architecture"] == cpu and props["autograde:classroom"] == RELEASE
          and props["autograde:school-record-sha256"] == SCHOOL
          and props["autograde:grader-notices-sha256"] == digest(notice)
          and props["autograde:grader-pyz-sha256"] == entry["sha256"] and len(data["components"]) == 125,
          cpu + " grader metadata")


def inspect_profile(media, evidence, checker, key, row, pool):
    edition, target = key.split("-", 1)
    cpu = target.rsplit("-", 1)[1]
    profile = evidence["school"]["profile"]
    component = profile["pages"][key]
    check(evidence["disclosure-browser"]["page_sha256"][key] == component["sha256"], key + " school page")
    inputs = {**profile["graders"][cpu], "components.html": component}
    pieces = row["pieces"]
    additional = 4 if target == "ubuntu-arm64" else 6
    check(len(pieces) == len(set(pieces)) == TOTALS["texts"] + 7 + additional
          and sum(len(pool[k]) for k in pieces) < 8 << 20, key + " pieces")
    content = b"".join(pool[k] for k in pieces)
    header = dict(title=EDITION[edition] + " · " + TARGET[target], inputs=inputs)
    archive = f"Autograde-Evidence-{RELEASE}-{key}.zip"
    summary = dict(**header, cpu=cpu, kit=f"Portal-Offline-{key}.pyz", runtime="3.12.14",
                   grader=125, npm=68, python=12 if edition == "standard" else 20,
                   package=archive, size=len(content), sha256=digest(content))
    check(pretty(row) == pretty(dict(summary, pieces=pieces)), key + " download")
    info, files = unpack(content, [pool[k] for k in pieces])
    expected = dict(**header, schema="autograde.school-evidence.v1", release=RELEASE,
                    profile=key, school_sha256=SCHOOL, totals=TOTALS, **FLAGS)
    check(info.keys() == expected.keys() | {"files", "grader", "portal", "vips", "env"}
          and pretty({k: info[k] for k in expected}) == pretty(expected), key + " index")
    portal(media, evidence, checker, key, info["portal"], files)
    grader(profile, checker, cpu, info["grader"], files)
    sources = references(info, files)
    check(files.keys() == sources | {"portal.cdx.json", "portal-notices.txt",
                                     info["grader"]["bom"], info["grader"]["notice"]}, key + " archive files")
    return summary["sha256"]


def verify(media, schemas, html=None, expected_sha256=None):
    original = html if html is not None else media / NAME
    raw = read(original, 8 << 20, expected_sha256)
    content = packet(raw, "match")
    check(set(content) == {"release", "profiles", "blocks", "totals"} and content["release"] == RELEASE
          and content["profiles"].keys() == PROFILES and content["totals"] == TOTALS, "edition and CPU matrix")
    pool = {}
    for pin, body in content["blocks"].items():
        piece = b64decode(body, validate=True)
        check(digest(piece) == pin and b64encode(piece).decode() == body, "ZIP block")
        pool[pin] = piece
    check(pool.keys() == {p for row in content["profiles"].values() for p in row["pieces"]}, "unreferenced blocks")
    records = {name: parse(read(ASSETS / "grade212" / (name + ".json"), 32 << 10, pin))
               for name, pin in PROOFS.items()}
    check(all(r["release"] == RELEASE and r["production_approved"] is False for r in records.values()),
          "invalid school proof")
    school = records["school"]["profile"]
    for cpu in GRADERS:
        name = f"Autograde-Python-Grader-linux-{cpu}.pyz"
        pyz = media / "python-professor-pilot/institution" / cpu / name
        expected = school["graders"][cpu][name]
        check(pyz.is_file() and not pyz.is_symlink() and pyz.stat().st_size == expected["size"], name)
        with pyz.open("rb") as f:
            check(file_digest(f, "sha256").hexdigest() == expected["sha256"], name)
    checker = cdx.validator(schemas, fetch=False)
    downloads = {key: inspect_profile(media, records, checker, key, row, pool)
                 for key, row in content["profiles"].items()}
    return dict(verified=True, release=RELEASE, sha256=digest(raw), size=len(raw),
                profiles=len(downloads), zip_sha256=downloads, blocks=len(pool), source_totals_per_profile=TOTALS,
                documents_validated=2 * len(downloads), distinct_documents=len(downloads) + len(GRADERS),
                schema_revision=cdx.REVISION, network_used=False, archives_extracted=False, **FLAGS)


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--schemas", type=Path, required=True)
    parser.add_argument("--html", type=Path, help="optional path to a staged HTML file")
    parser.add_argument("--sha256", help="also require the independently recorded HTML SHA-256")
    args = parser.parse_args()
    try:
        result = verify(args.media, args.schemas, args.html, args.sha256)
    except (OSError, KeyError, IndexError, TypeError, AttributeError, ValueError, RuntimeError,
            BadZipFile, zlib.error, EOFError) as exc:
        print(f"School evidence failed: {str(exc)[:120]}", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
