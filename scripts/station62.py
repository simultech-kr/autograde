"""Build and independently run the .62 field report reader from frozen launcher templates.

The distributed tool receives plain Python modules. This source-side adapter also
lets the Ubuntu VM harness verify raw receipts without importing a received .pyz.
Only the three known sources checked below can be compiled here.
"""
from functools import lru_cache
from pathlib import Path
from types import ModuleType

from scripts.delivery_signature.verify import _require
from scripts.qa_files import _read
from hashlib import sha256

PINS = {
    "station61.py": "4304a38635a95fd2c70992ade25adc644ba15aa3fc038e8ca5079919df7a8cac",
    "station61_report.py": "e46fccd4780f5456d8d5a61dce0046aadcfa22ff0d8365a5988ad0fe33da5d3a",
    "station61_capacity_report.py": "202b1158e336ac036b577a239bdef361514dbfb16048a3b124b5791d9bbedf8a",
}


def source(name):
    raw = _read(Path(__file__).resolve().with_name(name), 64 << 10)
    _require(sha256(raw).hexdigest() == PINS[name], "Review the previous Ubuntu station template")
    return raw.replace(b"R10.49.61", b"R10.49.62")


def reports():
    return {"scripts/" + file.replace("61", "62"): source(file) for file in PINS if file.endswith("_report.py")}


def launcher():
    code = source("station61.py").decode()
    begin = code.index("def server(")
    end = code.index("def receipt(")
    code = code[:begin] + "from scripts.station62_media import server\n\n\n" + code[end:]
    code = code.replace("station61", "station62").replace(".61", ".62").replace("서버 ZIP", "통합 설치 ZIP")
    # A successful trial cannot authorize cleanup for a tool or a ZIP replaced mid-run.
    start = '                data = receipt(read(work / "result.json"'
    _require(code.count(start) == 1, "Review the Ubuntu receipt boundary")
    return code.replace(start,
        '                need(program(path, spec) == pin and server(args.server, spec) == edition, "media")\n'
        + start).encode()


@lru_cache(maxsize=1)
def _reader():
    # No downloaded or guest-provided code is evaluated. The script in the zipapp
    # imports two compiled report templates. Bind the same templates locally.
    text = launcher().decode().replace("from scripts import station_one_entry as base, station62_report",
                                       "from scripts import station_one_entry as base")
    text = text.replace("        from scripts import station62_capacity_report\n", "")
    api = ModuleType("station62_host")
    for key, value in reports().items():
        name = Path(key).stem
        renderer = ModuleType(name)
        exec(compile(value, key, "exec"), vars(renderer))
        setattr(api, name, renderer)
    exec(compile(text, "station62_host.py", "exec"), vars(api))
    return api


HINTS = _reader().HINTS
receipt = _reader().receipt
outputs = _reader().outputs
recheck = _reader().recheck
server = _reader().server
