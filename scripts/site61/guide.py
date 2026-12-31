"""Generate a self-contained classroom worksheet, requiring no installed server."""
import json
from pathlib import Path
import re

from scripts.site55.catalog import GUIDANCE, LABELS
from scripts.site55.guide import _hash, _put


ASSETS = Path(__file__).resolve().parent / "assets"
VERSION = "R10.49.61"
APPLICATION = f"Autograde-Seats-{VERSION}.pyz"
SCHEMA = "autograde.room-seat.v1"


def render(cli_sha256: str) -> bytes:
    if type(cli_sha256) is not str or not re.fullmatch("[a-f0-9]{64}", cli_sha256):
        raise ValueError("점검 프로그램의 SHA-256 지문을 확인하세요.")
    # The order of LABELS must be identical to the on-disk record's check order.
    settings = dict(tool=APPLICATION, digest=cli_sha256, release=VERSION, schema=SCHEMA,
                    labels=LABELS, guidance=GUIDANCE)
    payload = json.dumps(settings, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    js = _put((ASSETS / "guide.js").read_text(encoding="utf-8"), "__CONFIG__", payload)
    css = (ASSETS / "guide.css").read_text(encoding="utf-8")
    policy = ("default-src 'none'; connect-src 'none'; base-uri 'none'; form-action 'none'; "
              f"style-src {_hash(css)}; script-src {_hash(js)}")
    page = (ASSETS / "guide.html").read_text(encoding="utf-8")
    for tag, value in (("__CSP__", policy), ("__VERSION__", VERSION), ("__STYLE__", css), ("__SCRIPT__", js)):
        page = _put(page, tag, value)
    return page.encode()
