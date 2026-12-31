"""Check the offline desk adapter without rebuilding or running a server."""
from base64 import b64encode
from hashlib import sha256
import re

import pytest

from scripts import build_site_review as review
from scripts.field_review.desk_site import PIN, adapt


@pytest.fixture(scope="module")
def original(tmp_path_factory):
    folder = tmp_path_factory.mktemp("site").resolve() / review.FOLDER
    review.build(folder)
    raw = (folder / "START.html").read_bytes()
    assert sha256(raw).hexdigest() == PIN
    return raw


def test_accept_only_original_r2(original):
    for raw in (review.base.files()["START.html"], original + b" ", adapt(original)):
        with pytest.raises(ValueError):
            adapt(raw)


def test_site_csp_and_unchanged_review_logic(original):
    adapted = adapt(original)
    assert adapted == adapt(original)
    for tag in (b"style", b"script"):
        content, = re.findall(b"<" + tag + b">(.*?)</" + tag + b">", adapted, re.S)
        pattern = tag + b"-src 'sha256-" + b64encode(sha256(content).digest()) + b"'"
        assert adapted.count(pattern) == 1
    assert b"default-src 'none'" in adapted
    assert review.PIN.encode() in adapted
    for start, stop in ((b"const tool =", b'set("copied"'), (b"function parse(", b"return row;"),
                        (b"function inspect()", b"function ask("), (b"const schema =", b"function show(")):
        expected = original[original.index(start):original.index(stop, original.index(start))]
        assert len(expected) > 100
        assert adapted.count(expected) == 1


def test_requires_an_explicit_edition_and_keeps_scope_controls(original):
    page = adapt(original).decode()
    assert "site 폴더" in page and 'href="../START.html"' in page
    assert '<main class="wrap" hidden>' in page
    assert '<code id="command"></code>' in page
    radios = re.findall(r'<input name="edition"[^>]+>', page)
    assert len(radios) == 2 and all("disabled" in r and "checked" not in r for r in radios)
    assert 'edition = "standard"' not in page
    assert 'field("edition")' not in page
    assert 'field("scope")' in page
    assert 'window.addEventListener("hashchange", route)' in page
