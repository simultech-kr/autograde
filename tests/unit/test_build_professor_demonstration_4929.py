"""Run without the private instructor pack or a browser."""
from base64 import b64encode
from hashlib import sha256
import os
from pathlib import Path
import re

import pytest

from scripts import build_professor_demonstration_4929 as demo


EXAMPLES = [b"first()", b"private_solution()", b"compare()"]


def old_home():
    template = Path(demo.demo.__file__).with_name("python_professor_demo.html").read_text(encoding="utf-8")
    values = dict(zip(("partial", "solution", "revision"), EXAMPLES))
    return demo.previous.home(demo.demo.render(template, values, guided=True))


def test_walkthrough_has_one_csp_pinned_script_and_no_plaintext_answer_or_direct_download():
    page = demo.home(old_home(), EXAMPLES).decode()
    assert demo.RELEASE in page
    for value in EXAMPLES:
        assert value.decode() not in page
        assert b64encode(value).decode() in page
    assert "instructor-only/attempt-" not in page
    assert not re.search(r'<a [^>]*download', page)
    assert page.count('<dialog id="approval"') == 1
    assert '<button id="cancel" autofocus>' in page
    assert '<pre id="code" tabindex="0" hidden></pre>' in page
    for tag in ("script", "style"):
        body = demo.previous.block(page, tag)
        pin = "sha256-" + b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src '{pin}'" in page.split("</head>")[0]
    assert "unsafe-inline" not in page


@pytest.mark.parametrize("invalid", [EXAMPLES[:2], [b"code", b"", b"code"], [*EXAMPLES[:2], b"\xff"]])
def test_unexpected_answers_do_not_produce_a_page(invalid):
    with pytest.raises(ValueError, match="시연용 답안"):
        demo.home(old_home(), invalid)


@pytest.mark.skipif(os.name != "posix", reason="Offline publishing requires POSIX paths")
def test_never_unpack_an_unapproved_source_or_write_an_unreviewed_zip(tmp_path, monkeypatch):
    source = tmp_path.resolve() / demo.previous.NAME
    source.write_bytes(b"not an archive")
    output = source.parent / "out"
    with pytest.raises(ValueError, match="R10.49.28.2"):
        demo.build(source, output)
    assert not output.exists()
    monkeypatch.setattr(demo, "assemble", lambda path: {"START.html": b"different"})
    with pytest.raises(ValueError, match="검토한"):
        demo.build(source, output)
    assert not output.exists()
