"""Internal entry page for the local .61 collection. Never embeds a server or student data."""
from pathlib import Path

from scripts.qa_files import _read
from scripts.site55.guide import _hash, _put

HERE = Path(__file__).resolve().parent
ASSETS = HERE / "home_assets"


def _text(path):
    return _read(path, 48 << 10).decode("utf-8").replace("\r\n", "\n")


def render() -> bytes:
    page = _text(ASSETS / "home.html")
    style = _text(HERE / "start_assets/start.css") + "\n" + _text(ASSETS / "home.css")
    script = _text(ASSETS / "home.js")
    policy = ("default-src 'none'; base-uri 'none'; form-action 'none'; connect-src 'none'; "
              f"style-src {_hash(style)}; script-src {_hash(script)}")
    for key, content in (("__POLICY__", policy), ("__STYLE__", style), ("__SCRIPT__", script)):
        page = _put(page, key, content)
    return page.encode("utf-8")
