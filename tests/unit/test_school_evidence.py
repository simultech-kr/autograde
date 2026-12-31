"""Publication safety and byte-preserving source supplements."""
from io import BytesIO
import sys
from zipfile import ZipFile

import pytest

if sys.platform not in ("darwin", "linux"):
    pytest.skip("School handoff uses POSIX publication helpers.", allow_module_level=True)

from scripts import build_school_evidence as tool
from scripts.school_evidence import bundle


def source(text, name="library"):
    pin = bundle.digest(text)
    ref = dict(path="COPYING", sha256=pin)
    item = dict(url="https://example.invalid/archive.tgz", sha256="a"*64, notices=[ref])
    group = dict(libraries=[dict(name=name, scope="비교 자료", sources=[item])])
    return group, {pin: text}


def test_preserve_exact_original_and_count_each_citation():
    body = "제작자\r\n\r\n".encode()
    files, total = bundle._originals([source(body, "A"), source(body, "B")])
    assert total == dict(texts=1, references=2, sources=2)
    assert files == {"sources/" + bundle.digest(body) + ".txt": body}


@pytest.mark.parametrize("example", ["missing", "extra", "blank", "different", "duplicate", "url"])
def test_refuse_unverified_notices(example):
    group, texts = source(b" " if example == "blank" else b"notice")
    if example == "missing":
        texts.clear()
    elif example == "extra":
        texts[bundle.digest(b"more")] = b"more"
    elif example == "different":
        texts[next(iter(texts))] = b"notice\n"
    elif example == "url":
        group["libraries"][0]["sources"][0]["url"] = "relative"
    elif example == "duplicate":
        group["libraries"] *= 2
    with pytest.raises(ValueError):
        bundle._originals([(group,texts)])


def test_only_the_selected_portal_original_is_exposed():
    body = b"A real \r\n notice\n"
    pin = bundle.digest(body)
    portal = {"missing_direct_notice":[{"sources":[{"sha256":pin}]},{"sources":[]}]}
    prefix = f"----- SHA-256 {pin} -----\n".encode()
    texts = {pin:body, bundle.digest(b"other"):b"other"}
    assert bundle._gap_sources(portal, prefix+body+b"\n", texts) == {"sources/"+pin+".txt":body}
    for notices in (body, prefix + body.rstrip(), prefix + body + b" extra\n"):
        with pytest.raises(ValueError):
            bundle._gap_sources(portal, notices, texts)
    with pytest.raises(ValueError):
        bundle._gap_sources(portal,prefix+body+b"\n",{pin:body[:-1]})


def test_zip_chunks_reuse_originals_without_combining_edition_data():
    pool = {}
    for edition in ("google","standard"):
        files = {"original.txt": b"common\n","profile.txt":edition.encode()}
        doc = bundle._zip(files)
        assert doc == bundle._zip(dict(reversed(list(files.items()))))
        pieces = bundle._chunks(doc,pool)
        assert b"".join(pool[k] for k in pieces) == doc
        with ZipFile(BytesIO(doc)) as archive:
            assert {k:archive.read(k) for k in archive.namelist()} == files
    assert len(pool) == 3


def test_distinct_output_and_no_replacement(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    dest = root / bundle.NAME
    monkeypatch.setattr(bundle,"assemble",lambda media:(b"page", {"release":bundle.VERSION}))
    assert tool.run(root,check=False)["orders_created"] == 0
    assert tool.run(root,check=True)["verified"]
    dest.write_bytes(b"changed")
    for check in (False, True):
        with pytest.raises(ValueError):
            tool.run(root,check=check)
        assert dest.read_bytes() == b"changed"
    assert set(root.iterdir()) == {dest}


def test_refuse_link_and_input_subfolder_even_if_checking(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    folder = root / "shipment"
    folder.mkdir()
    (folder/bundle.NAME).write_bytes(b"page")
    (root/bundle.NAME).symlink_to(folder / bundle.NAME)
    monkeypatch.setattr(bundle,"assemble",lambda media:pytest.fail("Unexpected build"))
    for dest in (root/bundle.NAME,folder/bundle.NAME,root/"renamed.html"):
        with pytest.raises(ValueError):
            tool.run(root,check=True,output=dest)


def test_destination_created_during_publication_is_preserved(tmp_path, monkeypatch):
    root = tmp_path.resolve()
    dest = root / bundle.NAME

    def race(media):
        dest.write_bytes(b"existing")
        return b"page", {}

    monkeypatch.setattr(bundle,"assemble",race)
    with pytest.raises(OSError):
        tool.run(root,check=False)
    assert dest.read_bytes() == b"existing"
    assert set(root.iterdir()) == {dest}
