"""Bounded presenter build. No customer installation or external files needed."""
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import build_faculty_launch as show
finally:
    sys.path.pop(0)


@pytest.fixture
def release(tmp_path, monkeypatch):
    root = tmp_path.resolve() / "시연 파일"
    review = root / show.REVIEW
    review.mkdir(parents=True)
    (review / "START.html").write_bytes(b"original")
    sums = (sha256(b"original").hexdigest() + "  START.html\n").encode()
    (review / "SHA256SUMS").write_bytes(sums)
    monkeypatch.setattr(show, "REVIEW_PIN", sha256(sums).hexdigest())

    def classroom(kit, *, release):
        assert kit == root / show.KIT and release == "R10.49.17"

    def verifier(artifacts, output, *, release, check):
        assert artifacts == root and output == root / show.RECEIPT
        assert release == "R10.49.17" and check is True
        return dict(release=release, sha256sums=show.RECEIPT_PIN)

    monkeypatch.setattr(show.delivery, "verify", classroom)
    monkeypatch.setattr(show.receipt, "prepare", verifier)
    return root


def test_build_never_replaces_existing_page_and_pins_script_and_style(release):
    info = show.build(release, check=False)
    assert info == show.build(release, check=True)
    assert info["production_approved"] is info["signed"] is False
    page = release / info["page"]
    with pytest.raises(FileExistsError):
        show.build(release, check=False)
    html = page.read_text("utf-8")
    assert info["sha256"] == sha256(html.encode()).hexdigest()
    for tag in ("script", "style"):
        body, = re.findall(f"<{tag}>(.*?)</{tag}>", html, flags=re.S)
        pin = b64encode(sha256(body.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{pin}'" in html
    assert "connect-src 'none'" in html and "@@" not in html
    assert html.count('rel="noopener"') == 6 and html.count(" download ") == 2
    assert not re.search(r"\b(?:localStorage|sessionStorage|fetch|XMLHttpRequest|sendBeacon)\b", html)
    assert html.count('type="radio"') == 12
    page.write_text("changed")
    with pytest.raises(ValueError):
        show.build(release, check=True)
    assert page.read_text() == "changed"


@pytest.mark.parametrize("change", ["kit", "review", "manifest", "receipt", "version", "alias", "missing"])
def test_changed_sources_never_create_a_presenter_page(release, monkeypatch, change):
    page = release / show.REVIEW / "START.html"
    if change == "kit":
        def reject(*a, **kw):
            raise ValueError("different release")
        monkeypatch.setattr(show.delivery, "verify", reject)
    elif change == "review":
        page.write_bytes(b"modified")
    elif change == "manifest":
        (page.parent / "SHA256SUMS").write_bytes(b"unreviewed")
    elif change in {"receipt", "version"}:
        monkeypatch.setattr(show.receipt, "prepare", lambda *a, **kw: {
            "release": "R10.49.16" if change == "version" else show.RELEASE,
            "sha256sums": show.RECEIPT_PIN if change == "version" else "0" * 64,
        })
    elif change == "alias":
        copy = page.with_suffix(".copy")
        page.rename(copy)
        page.symlink_to(copy)
    else:
        page.unlink()
    with pytest.raises((ValueError, OSError, show.offline.Stop)):
        show.build(release, check=False)
    assert not (release / show.PAGE).exists()
