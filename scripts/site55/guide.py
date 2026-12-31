"""Render the offline, session-only two-seat worksheet for the selected institution trial."""
from base64 import b64encode
from hashlib import sha256
import json
from pathlib import Path
import re

from scripts.site55.catalog import GUIDANCE, LABELS, SCHEMA
from scripts.site55.versions import identify

ASSETS = Path(__file__).resolve().parent / "assets"


def _asset(name):
    return (ASSETS / name).read_text(encoding="utf-8")


def _hash(source):
    return "'sha256-" + b64encode(sha256(source.encode()).digest()).decode("ascii") + "'"


def _put(source, tag, value):
    if source.count(tag) != 1:
        raise ValueError("현장 점검 안내 양식을 확인하세요.")
    return source.replace(tag, value)


def render(cli_sha256: str, *, release=55) -> bytes:
    version, application = identify(release)
    if not isinstance(cli_sha256, str) or not re.fullmatch("[a-f0-9]{64}", cli_sha256):
        raise ValueError("좌석 점검 도구의 SHA-256 지문을 확인하세요.")
    # The order of check keys is part of the file format. Do not sort the labels.
    data = dict(tool=application, digest=cli_sha256, release=version, schema=SCHEMA, labels=LABELS, guidance=GUIDANCE)
    payload = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", r"\u003c")
    js = _put(_asset("guide.js"), "__CONFIG__", payload)
    css = _asset("guide.css")
    csp = ("default-src 'none'; connect-src 'none'; base-uri 'none'; form-action 'none'; "
           f"style-src {_hash(css)}; script-src {_hash(js)}")
    page = _asset("guide.html")
    for tag, value in (("__CSP__", csp), ("__VERSION__", version), ("__STYLE__", css), ("__SCRIPT__", js)):
        page = _put(page, tag, value)
    return page.encode()
