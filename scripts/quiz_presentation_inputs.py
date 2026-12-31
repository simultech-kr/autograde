"""Reviewed non-server inputs for the private R10.49.44 presentation rebuild."""
from hashlib import sha256
import json
from pathlib import Path

from scripts.python_source_4930 import read, require

ROOT = Path(__file__).resolve().parents[1]
MANIFEST = "scripts/quiz_presentation_inputs.json"
MANIFEST_SHA256 = "983ed0df3189f4c7b9b8e568edcbc1fe72c9f0ae919eecc77a933cd47a8ffa9a"
FACULTY_SHA256 = "427dff6af7f61f80300ab611a323c41e3b952f2e685f9ec39de186ed98926909"
SETUP_SHA256 = "6980f82c12539871d1139d290cd7daabacc087a57a9190a58306317e55d8a7dc"


def collect() -> dict[str, bytes]:
    """Recreate only the CLI inputs, without globbing any operator's working files.

    The .44 archives and institution README/CHECK must come from the new server
    build. Neither the completed faculty HTML nor an existing setup ZIP is read.
    """
    raw = read(ROOT / MANIFEST, 8192)
    require(sha256(raw).hexdigest() == MANIFEST_SHA256, "교수자 자료의 제작 목록이 다릅니다.")
    result = {}
    for name, pin in json.loads(raw).items():
        data = read(ROOT / name, 256 << 10)
        require(sha256(data).hexdigest() == pin, "교수자 자료의 제작 원본이 다릅니다. " + name)
        result[name] = data
    return result
