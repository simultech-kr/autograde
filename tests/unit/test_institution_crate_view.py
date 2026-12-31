"""The SWC page must distinguish local notices from secondary source documents."""
from base64 import b64encode
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import re
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts import institution_crate_view as view
finally:
    sys.path.pop(0)


def _pin(value):
    return view.crates._digest(view.crates._canonical(value))


def _crate(key):
    return dict(name=key, version="1", checksum="a" * 64, files=[], origins={}, references=[],
                license="Apache-2.0 OR MIT", status="missing-text")


@pytest.fixture
def proof(monkeypatch):
    one, two, three = (_crate(key) for key in ("article", "example", "needs-check"))
    notice = "notices/" + "b" * 64 + ".txt"
    ref = "references/" + "c" * 64 + ".txt"
    one.update(status="verified", origins={"README.md": notice}, excerpts={"README.md": {}}, files=[notice])
    revision = "d" * 40
    path = "https://raw.githubusercontent.com/author/example/" + revision + "/LICENSE"
    two.update(references=[ref], vcs=dict(repo="author/example", commit=revision, manifest_matches=True,
                                          declared=True, dirty=True, reference_origins={path: ref}))
    index = {row["name"] + "-1": row for row in (one, two, three)}
    keys = {k: {name: item[name] for name in ("name", "version", "checksum")} for k, item in index.items()}
    platforms = {"macos-arm64": list(keys)[:2], "ubuntu-amd64": list(keys)[1:]}
    monkeypatch.setattr(view.crates, "LOCK", _pin(keys))
    monkeypatch.setattr(view.crates, "RECEIPT", _pin(index))
    for key, selected in platforms.items():
        monkeypatch.setitem(view.PLATFORMS, key, (view.PLATFORMS[key][0], _pin(sorted(selected))))
    return index, platforms


def test_local_notice_repository_reference_and_missing_are_distinct(proof):
    raw = view.page(*proof).decode()
    assert all(raw.count(f'<details data-status="{status}"') == 1 for status in view.LABELS)
    assert raw.count('href="evidence/crates/notices/') == 1
    assert raw.count('href="evidence/crates/references/') == 1
    assert "라이선스 부분 발췌" in raw and "커밋 이후 수정" in raw and "저장소 커밋" in raw
    assert 'href="https:' not in raw and 'href="START.html"' in raw and 'href="evidence.html"' in raw
    assert "unsafe-inline" not in raw and "default-src 'none'" in raw
    for tag in ("style", "script"):
        code, = re.findall(f"<{tag}>(.*?)</{tag}>", raw, re.S)
        assert "'sha256-" + b64encode(sha256(code.encode()).digest()).decode() + "'" in raw
    index, mappings = proof
    assert view.page(dict(reversed(index.items())), {k: v[::-1] for k, v in mappings.items()}) == raw.encode()


@pytest.mark.parametrize("change", ["signature", "swap", "duplicate", "missing"])
def test_different_evidence_or_reassigned_platform_rejected(proof, change):
    index, systems = deepcopy(proof)
    if change == "signature":
        index["article-1"]["license"] = "changed"
    elif change == "swap":
        systems["macos-arm64"], systems["ubuntu-amd64"] = systems["ubuntu-amd64"], systems["macos-arm64"]
    elif change == "duplicate":
        systems["macos-arm64"].append("article-1")
    else:
        del systems["ubuntu-amd64"]
    with pytest.raises(ValueError):
        view.page(index, systems)


@pytest.mark.parametrize("change", ["manifest", "host", "traversal", "type", "reference", "file"])
def test_local_destination_must_correspond_to_verified_origin(proof, change):
    row = proof[0]["example-1"]
    refs = row["vcs"]["reference_origins"]
    url, = refs
    if change == "manifest":
        row["vcs"]["manifest_matches"] = False
    elif change == "host":
        refs[url.replace("raw.githubusercontent.com", "example.org")] = refs.pop(url)
    elif change == "traversal":
        refs[url] = row["references"][0] = "references/../../example.txt"
    elif change == "type":
        refs[url] = row["references"][0] = row["references"][0].replace("references/", "notices/")
    elif change == "reference":
        refs.clear()
    else:
        row["status"] = "verified"
    with pytest.raises(ValueError):
        view._item(row, ["macos-arm64"])


def test_escape_non_path_display_text(proof):
    row = proof[0]["article-1"]
    row["license"] = '<script>blocked()</script>'
    label = view._item(row, ["macos-arm64"])
    assert "&lt;script&gt;blocked()" in label and "<script>" not in label
