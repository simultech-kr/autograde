"""Integrity of the portal-bound and portable offline semester checkers."""
from base64 import b64encode
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import runpy
from types import SimpleNamespace

import pytest

from autograde import semester_check


PINS = dict(csv_digest="sha256:" + "a1" * 32, archive_digest="sha256:" + "b2" * 32,
            scope="page", policy="best")


@pytest.fixture
def packager():
    script = Path(__file__).resolve().parents[2] / "scripts/build_semester_check.py"
    return SimpleNamespace(**runpy.run_path(str(script)))


class _Document(HTMLParser):
    def __init__(self, data):
        super().__init__()
        self.policies = []
        self.blocks = {}
        self.current = None
        self.feed(data.decode("utf-8"))
        self.close()

    def handle_starttag(self, tag, attrs):
        fields = dict(attrs)
        if tag == "meta" and fields.get("http-equiv", "").lower() == "content-security-policy":
            assert not self.blocks  # CSP must precede executable content.
            self.policies.append(fields["content"])
        if tag in ("script", "style"):
            assert not attrs and tag not in self.blocks
            self.blocks[tag] = ""
            self.current = tag

    def handle_endtag(self, tag):
        if tag == self.current:
            self.current = None

    def handle_data(self, data):
        if self.current:
            self.blocks[self.current] += data


def _checked_settings(raw):
    page = _Document(raw)
    policy, = page.policies
    directives = [rule.strip() for rule in policy.split(";")]
    expected = ["default-src 'none'", "base-uri 'none'", "form-action 'none'",
                "connect-src 'none'", "worker-src blob:"]
    for kind in ("style", "script"):
        digest = b64encode(sha256(page.blocks[kind].encode("utf-8")).digest()).decode("ascii")
        expected.append(f"{kind}-src 'sha256-{digest}'")
    assert sorted(directives) == sorted(expected)
    script = page.blocks["script"]
    assert "function analysisWorker()" in script
    _, declaration = script.split("\nconst settings=")
    return json.JSONDecoder().raw_decode(declaration)[0]


def test_server_pins_both_digests_without_demo_or_student_data():
    raw = semester_check.render(**PINS)
    assert _checked_settings(raw) == {"expected": {
        "csv": PINS["csv_digest"], "archive": PINS["archive_digest"], "scope": "page", "policy": "best"}}


@pytest.mark.parametrize("field,value", [
    ("csv_digest", None), ("archive_digest", "a" * 64),
    ("csv_digest", "sha256:" + "f" * 63), ("archive_digest", "sha256:" + "A" * 64),
    ("archive_digest", PINS["archive_digest"] + "\n"),
    ("scope", "course"), ("policy", "</script><script>alert(1)</script>"),
])
def test_rejects_invalid_bindings(field, value):
    with pytest.raises(ValueError):
        semester_check.render(**{**PINS, field: value})


@pytest.mark.parametrize("name,extra", [
    ("worker.js", "</ScRiPt>"), ("check.css", "</STYLE>"), ("check.html", "@@PROGRAM@@"),
])
def test_corrupt_assets_cannot_close_or_duplicate_inline_blocks(monkeypatch, name, extra):
    original = semester_check._asset
    monkeypatch.setattr(semester_check, "_asset", lambda key: original(key) + (extra if key == name else ""))
    with pytest.raises(ValueError):
        semester_check.render(**PINS)


def test_portable_build_is_unbound_private_and_never_overwrites(packager, tmp_path):
    output = tmp_path.resolve() / "check.html"
    result = packager.build(output)
    data = output.read_bytes()
    assert _checked_settings(data) == {}
    assert result == {"bytes": len(data), "sha256": sha256(data).hexdigest(),
                      "examples": False, "production_approved": False}
    if os.name != "nt":
        assert output.stat().st_mode & 0o077 == 0
    output.write_bytes(b"existing")
    with pytest.raises(ValueError):
        packager.build(output)
    assert output.read_bytes() == b"existing"
    with pytest.raises(ValueError):
        packager.build(output.with_suffix(".zip"))


def test_portable_build_refuses_unreviewed_examples_before_publishing(packager, tmp_path):
    root = tmp_path.resolve()
    assert set(packager.SAMPLES) == {"latest.csv", "latest.zip", "best.csv", "best.zip"}
    for name in packager.SAMPLES:
        (root / name).write_bytes(b"unreviewed")
    output = root / "check.html"
    with pytest.raises(ValueError):
        packager.build(output, root)
    assert not output.exists()


def _symlink(link, target):
    try:
        link.symlink_to(target, target_is_directory=target.is_dir())
    except PermissionError:
        if os.name == "nt":
            pytest.skip("Windows test account cannot create symbolic links")
        raise


@pytest.mark.parametrize("kind", ["symlink", "hardlink"])
def test_linked_example_is_rejected_before_read(packager, tmp_path, monkeypatch, kind):
    root = tmp_path.resolve()
    source = root / "private"
    source.write_bytes(b"not for export")
    alias = root / next(iter(packager.SAMPLES))
    if kind == "symlink":
        _symlink(alias, source)
    else:
        os.link(source, alias)
    monkeypatch.setattr(Path, "open", lambda *args, **kwargs: pytest.fail("read linked sample"))
    with pytest.raises(ValueError):
        packager.render(root)


def test_portable_build_refuses_dangling_output_and_parent_alias(packager, tmp_path):
    root = tmp_path.resolve()
    destination = root / "private"
    destination.mkdir()
    target = destination / "check.html"
    _symlink(root / "linked.html", target)
    _symlink(root / "alias", destination)
    for location in (root / "linked.html", root / "alias/check.html"):
        with pytest.raises(ValueError):
            packager.build(location)
        assert not target.exists()
