"""Build the private instructor resource next to the offline workshop, without a running server.

At the project root run `python scripts/score_workshop/server_catalog.py NEW.json`.
Compare with src/autograde/workshops/python_score_catalog.json before replacing it.
Each inner ZIP must match the same reviewed bytes as the offline export. A different
deflate implementation can yield other bytes, so never regenerate on installation.
"""
from __future__ import annotations

from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import sys

if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    sys.path[:0] = [str(root), str(root / "src")]

from autograde.python_term_archive import _WORKBOOK_HASHES
from scripts.score_workshop import archives, problems


def generate() -> bytes:
    entries = {}
    for kind, values in problems.PARAMETERS.items():
        for value in values:
            key = f"{kind}-{value}"
            private, _ = archives.make_archives(problems.lesson(kind, value))
            if sha256(private).hexdigest() != _WORKBOOK_HASHES.get(key):
                raise ValueError(f"Unreviewed private export for {key}. Check the exercise and zlib version.")
            entries[key] = b64encode(private).decode("ascii")
    if entries.keys() != _WORKBOOK_HASHES.keys():
        raise ValueError("Incomplete exercise catalog")
    return (json.dumps(entries, indent=2) + "\n").encode("ascii")


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    path = parser.parse_args().output
    contents = generate()
    with open(path, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as out:
        out.write(contents)
