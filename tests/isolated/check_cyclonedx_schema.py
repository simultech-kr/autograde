"""Check CycloneDX 1.6 JSON with a pinned, reusable offline schema directory.

Requires jsonschema[format-nongpl]==4.25.1 in a separate test environment.
Only --fetch may use the network, and only for missing schema files.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from importlib.metadata import version
from pathlib import Path

from jsonschema import Draft7Validator
from referencing import Registry, Resource


REVISION = "52dc6af1178c975df9b4e880ed34fee682daa7de"
SOURCE = f"https://raw.githubusercontent.com/CycloneDX/specification/{REVISION}/schema/"
BOM = "bom-1.6.schema.json"
HASHES = {
    BOM: "18f57f7482593bad9f21b4feed09084640cbeff419d62ad5090c5ceccca5b37d",
    "spdx.schema.json": "4b345e2329f209f34e960ae2a8e7cb46a166907e6a45e94978565925dc47b359",
    "jsf-0.82.schema.json": "8bae002c25e723db7ee1f26afde680ae1a2b1a8f6b4b4b0fd65dc3becb090aae",
}


def read_schema(directory: Path, name: str, fetch: bool) -> dict:
    path = directory / name
    if path.is_symlink():
        raise ValueError(f"{name}: refusing a symlink")
    missing = not path.exists()
    if missing and fetch:
        data = subprocess.check_output([
            "curl", "-q", "--fail", "--silent", "--show-error", "--proto", "=https",
            "--max-time", "30", "--max-filesize", "1048576", SOURCE + name,
        ])
    elif path.is_file():
        data = path.read_bytes()
    else:
        raise ValueError(f"{name}: missing schema file, prepare the cache with --fetch")
    if hashlib.sha256(data).hexdigest() != HASHES[name]:
        raise ValueError(f"{name}: SHA-256 mismatch, refusing to use or replace the file")
    schema = json.loads(data)
    Draft7Validator.check_schema(schema)
    if missing:
        with path.open("xb") as output:
            output.write(data)
    return schema


def validator(directory: Path, fetch: bool) -> Draft7Validator:
    if directory.is_symlink():
        raise ValueError("refusing a symlinked schema directory")
    if fetch:
        directory.mkdir(parents=True, exist_ok=True)
    schemas = {name: read_schema(directory, name, fetch) for name in HASHES}
    # An explicit registry without a retrieval callback cannot fetch remote references.
    registry = Registry().with_resources(
        (schema["$id"], Resource.from_contents(schema)) for schema in schemas.values()
    )
    formats = Draft7Validator.FORMAT_CHECKER
    required = {"date-time", "idn-email", "iri-reference", "uri"}
    if required.difference(formats.checkers):
        raise ValueError("install jsonschema[format-nongpl] to enable format checks")
    return Draft7Validator(schemas[BOM], registry=registry, format_checker=formats)


def unique_keys(pairs: list[tuple[str, object]]) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def reject_constant(value: str) -> None:
    raise ValueError(f"invalid JSON constant {value}")


def check_documents(directory: Path, checker: Draft7Validator) -> dict[str, str]:
    if directory.is_symlink() or not directory.is_dir():
        raise ValueError("expected a directory of CycloneDX documents")
    documents = {}
    errors = []
    for path in sorted(directory.iterdir()):
        if not path.name.endswith(".cdx.json"):
            continue
        try:
            if path.is_symlink() or not path.is_file():
                raise ValueError("expected a regular file")
            data = path.read_bytes()
            document = json.loads(
                data.decode("utf-8"), object_pairs_hook=unique_keys, parse_constant=reject_constant
            )
            if not isinstance(document, dict) or document.get("specVersion") != "1.6":
                raise ValueError("expected specVersion 1.6")
            error = next(checker.iter_errors(document), None)
            if error is not None:
                raise ValueError(f"{error.json_path}: failed {error.validator} check")
            documents[path.name] = hashlib.sha256(data).hexdigest()
        except (OSError, ValueError, RecursionError) as exc:
            errors.append(f"{path.name}: {exc}")
    if errors:
        raise ValueError("\n".join(errors))
    if not documents:
        raise ValueError("no *.cdx.json files directly in the document directory")
    return documents


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--schemas", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true", help="download missing pinned schemas")
    parser.add_argument("--documents", type=Path, help="check all *.cdx.json files at this level")
    args = parser.parse_args()
    try:
        checker = validator(args.schemas, args.fetch)
        documents = check_documents(args.documents, checker) if args.documents else {}
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        print(f"CycloneDX 1.6 validation failed: {exc}", file=sys.stderr)
        return 1
    print(json.dumps({
        "ok": True, "specVersion": "1.6", "jsonschema": version("jsonschema"),
        "schema_source": SOURCE, "schema_sha256": HASHES,
        "document_count": len(documents), "document_sha256": documents,
    }, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
