"""Build a self-contained private Python exercise chooser and public handouts."""
from __future__ import annotations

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
    sys.path[:0] = [str(HERE.parents[1]), str(HERE.parents[1] / "src")]

from autograde.assignment_admin import practice_examples
from autograde.python_lab_export import normalized_starter, practice_lesson
from scripts.bicycle_workshop_inputs import _members, _read
from scripts.score_workshop import archives, problems

LAB_SHA256 = "6eaa5c454defae8c582da82529eb9f43625192f09165076be58cc386228147a3"
SHELL_SHA256 = "ef796a6d58bcf6bc40a44512e74ebee8bb02bfd03b798c244560e31794295270"
MARKER = '<script type="application/json" id="data">{"lessons":'
START = """(() => {
"use strict";
const dataElement = document.getElementById("workshopData");
const payload = JSON.parse(dataElement.textContent);
dataElement.remove();
const runtimeData = JSON.parse('{"lessons":[]' + payload.tail);
"""
TOKEN = re.compile(r"@@([A-Z_]+)@@")


def _serialize(value) -> str:
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", r"\u003c")


def _b64(raw: bytes) -> str:
    return b64encode(raw).decode("ascii")


def _row(kind, value):
    material = problems.lesson(kind, value)
    instructor, starter = archives.make_archives(material)
    files = _members(instructor, "document.json", "download-info.json", "grading.zip",
                     "negative.zip", "solution.zip", "starter.zip")
    doc = json.loads(files["document.json"])
    examples = practice_examples(doc)
    if files["starter.zip"] != starter or len(examples) != 3 or len(doc["tests"]) != 5:
        raise ValueError("Unexpected portal transfer or practice data")
    # Match the public lab renderer. Never derive a handout by filtering the
    # instructor page in JavaScript or by redacting private case properties.
    public = _members(starter, "README.md", "main.py")
    lesson = practice_lesson(doc["title"], doc["description"], normalized_starter(public["main.py"]), examples)
    return dict(kind=kind, value=value, studentJson=_serialize([lesson]),
                instructor=_b64(instructor), starter=_b64(starter), tests=doc["tests"],
                negative=material["negative.py"], solution=material["solution.py"])


def collect(lab: Path) -> dict:
    name = "Autograde-Python-Lab.html"
    page = _members(_read(lab, LAB_SHA256), name, limit=20 << 20)[name].decode()
    start = page.index(MARKER) + len(MARKER)
    end = page.index(',"worker":', start)
    close = page.index("</script>", end)
    if sha256((page[:start] + page[end:]).encode()).hexdigest() != SHELL_SHA256:
        raise ValueError("Unexpected public practice runtime")
    return dict(before=page[:start], tail=page[end:close], footer=page[close:],
                rows=[_row(kind, value) for kind, values in problems.PARAMETERS.items() for value in values])


def render(payload: dict) -> str:
    def digest(text):
        return _b64(sha256(text.encode()).digest())

    template = (HERE / "index.html").read_text(encoding="utf-8")
    css = (HERE / "workshop.css").read_text(encoding="utf-8")
    runtime = (HERE.parent / "bicycle_workshop_runtime.js").read_text(encoding="utf-8")
    script = START + runtime + "\n" + (HERE / "workshop.js").read_text(encoding="utf-8") + "\n})();"
    public = json.loads('{"lessons":[]' + payload["tail"])
    bridge = re.fullmatch(r"<script>(.+)</script>", public["bridge"], re.DOTALL)
    if (not bridge or re.search(r"</script", script + bridge[1], re.I)
            or re.search(r"</style", css, re.I)):
        raise ValueError("Unexpected inline code boundary")
    slots = dict(CSS=css, SCRIPT=script, DATA=_serialize(payload),
                 STYLE_HASH=digest(css), SCRIPT_HASH=digest(script), BRIDGE_HASH=digest(bridge[1]))
    if sorted(TOKEN.findall(template)) != sorted(slots):
        raise ValueError("Missing or repeated template field")
    return TOKEN.sub(lambda match: slots[match[1]], template)


def build(lab: Path, output: Path) -> str:
    if output.suffix.lower() != ".html":
        raise ValueError("Choose a new .html file")
    if os.path.lexists(output):
        raise FileExistsError(output)
    if output.absolute().parent != output.parent.resolve(strict=True):
        raise ValueError("Use a direct output directory without symbolic links")
    page = render(collect(lab)).encode()
    with open(output, "xb", opener=lambda name, flags: os.open(name, flags, 0o600)) as stream:
        stream.write(page)
    return sha256(page).hexdigest()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--lab", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(build(args.lab, args.output), args.output.name)
    except (ValueError, OSError) as error:
        parser.error(str(error))
