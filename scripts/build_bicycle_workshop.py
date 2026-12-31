"""Build a private, single-file offline Python instructor workshop."""

import argparse
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sys


HERE = Path(__file__).resolve().parent
if __name__ == "__main__":
    sys.path.insert(0, str(HERE.parent))

from scripts import bicycle_workshop_inputs as inputs


EVIDENCE = HERE.parent / "docs/operations/evidence/python-first-tariff"
PHOTOS = {
    "queue": "ba86eea2a2d8246bbb1232b70e1cee721d07720ead21dfe878335b4c5e17346a",
    "improvement": "1adc690f732333050758c7c3f9d33164bf2efcc5c4304d0ed71e072aa3e11c9a",
    "teacher": "924fcec1a5c778607f6e57abcfbce9e43ccaabd9909a28994596495951d24188",
}
START = """(()=>{
'use strict';
const payload=JSON.parse(document.getElementById('workshopData').textContent), {runtimeData,lesson}=payload;
document.getElementById('workshopData').remove();
"""
TOKEN = re.compile(r"@@([A-Z_]+)@@")


def collect(folder: Path, instructor: Path) -> dict:
    payload = inputs.collect(folder, instructor)
    photos = {}
    for key, digest in PHOTOS.items():
        raw = inputs._read(EVIDENCE / f"{key}-1366.png", digest)
        if not raw.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("Expected a PNG capture")
        photos[key] = "data:image/png;base64," + b64encode(raw).decode("ascii")
    return {**payload, "photos": photos}


def _hash(text: str) -> str:
    return b64encode(sha256(text.encode("utf-8")).digest()).decode("ascii")


def render(payload: dict) -> str:
    def source(suffix):
        return (HERE / ("bicycle_workshop" + suffix)).read_text(encoding="utf-8")

    template, css = source(".html"), source(".css")
    script = START + source("_runtime.js") + "\n" + source(".js") + "\n})();"
    # CSP applies to the script element's text, without its tags. srcdoc
    # inherits the parent's policy. Keep the bridge in the JSON payload.
    bridge = re.fullmatch(r"<script>(.+)</script>", payload["runtimeData"]["bridge"], re.DOTALL)
    if not bridge or re.search(r"</script", bridge[1], re.I):
        raise ValueError("Expected one inline script in the isolated Python bridge")
    if re.search(r"</script", script, re.I) or re.search(r"</style", css, re.I):
        raise ValueError("Unexpected closing tag in workshop sources")
    data = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    values = dict(CSS=css, SCRIPT=script, DATA=data.replace("<", r"\u003c"),
                  STYLE_HASH=_hash(css), SCRIPT_HASH=_hash(script), BRIDGE_HASH=_hash(bridge[1]))
    if sorted(TOKEN.findall(template)) != sorted(values) or not all(slot in template for slot in (
            "<style>@@CSS@@</style>", "<script>@@SCRIPT@@</script>",
            '<script id="workshopData" type="application/json">@@DATA@@</script>',
            "'sha256-@@STYLE_HASH@@'", "'sha256-@@SCRIPT_HASH@@'", "'sha256-@@BRIDGE_HASH@@'")):
        raise ValueError("Unexpected workshop template or policy slots")
    # Never expand placeholder-like text inside code, notices or student input.
    return TOKEN.sub(lambda match: values[match[1]], template)


def build(folder: Path, instructor: Path, output: Path) -> str:
    if output.suffix.lower() != ".html":
        raise ValueError("Choose a new .html file")
    if os.path.lexists(output):
        raise FileExistsError(output)
    content = render(collect(folder, instructor)).encode("utf-8")
    # Exclusive creation still protects against a file appearing during render.
    with open(output, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
        stream.write(content)
    return sha256(content).hexdigest()


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    for name in ("folder", "instructor", "output"):
        cli.add_argument("--" + name, type=Path, required=True)
    args = cli.parse_args(argv)
    try:
        digest = build(args.folder, args.instructor, args.output)
    except (OSError, ValueError) as error:
        cli.error(str(error))
    print(f"{digest}  {args.output.name}")


if __name__ == "__main__":
    main()
