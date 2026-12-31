"""Exercise the portable Next payload without invoking Node or reading real releases."""
from base64 import b64encode
from hashlib import sha256
import json
import os
from pathlib import Path
import stat
import sys

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
try:
    from scripts.portal_installer import prebuilt_files as kit
finally:
    sys.path.pop(0)

pytestmark = pytest.mark.skipif(os.name != "posix", reason="Ubuntu directory handles")
META = {"arch": "amd64", "node": "26.15.1", "source": "f" * 64, "edition": "standard"}
PREVIEW = {"previewModeId": "1" * 32, "previewModeSigningKey": "2" * 64,
           "previewModeEncryptionKey": "3" * 64}
ACTION = b64encode(b"a" * 32).decode()


def put(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(value if type(value) is bytes else json.dumps(value).encode())


def edge(key):
    values = {"node": {}, "edge": {}, "encryptionKey": key}
    return kit._PREFIX.encode() + json.dumps(json.dumps(values)).encode()


@pytest.fixture
def web(tmp_path):
    src = tmp_path.resolve() / "강의 빌드/web"
    tree = src / ".next"
    for name in kit._REQUIRED:
        put(tree / name, b"data")
    put(tree / "BUILD_ID", b"v1")
    put(tree / "server/app/page.js", os.fsencode(src / "app/page.tsx"))
    put(tree / "server/app/page_client-reference-manifest.js", os.fsencode(src / "app/page.tsx"))
    put(tree / "server/app/folder.segments/_tree.segment.rsc", b"rsc")
    put(tree / "static/z.js", b"browser")
    put(tree / "static/css/z.css", b"style")
    put(tree / kit._PREVIEW, PREVIEW)
    put(tree / kit._PRERENDER, {"preview": PREVIEW, "version": 4})
    put(tree / kit._ACTIONS, {"node": {}, "edge": {}, "encryptionKey": ACTION})
    put(tree / kit._EDGE, edge(kit._ENV))
    for name in ("cache/a", "types/test.ts", "diagnostics/a", "trace", "trace-build"):
        put(tree / name, b"sensitive")
    return src


@pytest.fixture
def out(tmp_path):
    dest = tmp_path.resolve() / "install"
    dest.mkdir()
    return dest


def encoded(rows, meta=META):
    head = kit._encode({"metadata": meta, "files": [[name, len(data), sha256(data).hexdigest()]
                                                   for name, data in rows]})
    return kit._MAGIC + len(head).to_bytes(4) + head + b"".join(data for _, data in rows)


@pytest.mark.parametrize("direct", [False, True])
def test_key_rotation_relocation_and_exact_portable_repack(web, out, direct):
    if direct:
        put(web / ".next" / kit._EDGE, edge(ACTION))
    original = kit.pack(web, META)
    assert os.fsencode(web) not in original and b"sensitive" not in original
    assert all(v.encode() not in original for v in (*PREVIEW.values(), ACTION))
    assert kit.pack(web, dict(reversed(list(META.items())))) == original
    table = kit.inspect(original, META)
    assert table["server/app/folder.segments/_tree.segment.rsc"] == sha256(b"rsc").hexdigest()
    observed = []
    for target in (out, out / "second"):
        target.mkdir(exist_ok=True)
        kit.unpack(original, META, target)
        build = target / ".next"
        assert {p.relative_to(build).as_posix() for p in build.rglob("*") if p.is_file()} == table.keys()
        assert stat.S_IMODE(build.stat().st_mode) == 0o700
        assert stat.S_IMODE((build / "BUILD_ID").stat().st_mode) == 0o600
        assert (build / "static/z.js").read_bytes() == b"browser"
        assert (build / "server/app/page.js").read_bytes() == b"/autograde/web/app/page.tsx"
        assert (build / "server/app/page_client-reference-manifest.js").read_bytes() == b"/autograde/web/app/page.tsx"
        preview = json.loads((build / kit._PREVIEW).read_bytes())
        assert preview == json.loads((build / kit._PRERENDER).read_bytes())["preview"]
        key = json.loads((build / kit._ACTIONS).read_bytes())["encryptionKey"]
        assert (build / kit._EDGE).read_bytes() == edge(key if direct else kit._ENV)
        observed.append(set(preview.values()) | {key})
        assert kit.pack(target, META) == original
        with pytest.raises(FileExistsError):
            kit.unpack(original, META, target)
    assert not observed[0] & observed[1]
    assert not observed[0] & set((*PREVIEW.values(), ACTION))
    assert json.loads((web / ".next" / kit._PREVIEW).read_bytes()) == PREVIEW


@pytest.mark.parametrize("path", [
    "../escape", "/tmp/write", "server/../../outside.js", r"static\escape.js", "server//name.js",
    "server/./name.js", "server/evil.js\x00", "server/win:alt.js", "static/z.js", "static/Z.js",
    "static/z.js/child.js", "static/CSS/other.css", "static/secret.key", "cache/x.js",
    "node_modules/file.js", "trace.json", "static/dev.js.map", "static/" + "x" * 220 + ".js",
])
def test_unsafe_and_colliding_names_are_refused_before_extraction(path, web, out):
    files = kit._parse(kit.pack(web, META), META)
    data = encoded(sorted([*files.items(), (path, b"unexpected")]))
    with pytest.raises(ValueError):
        kit.unpack(data, META, out)
    assert not list(out.iterdir())


@pytest.mark.parametrize("kind", ["symlink", "symlink-dir", "symlink-build", "hard", "fifo", "oversize"])
def test_rejects_unsafe_source_files_even_inside_known_subfolders(kind, web, tmp_path):
    other = tmp_path / "secret"
    put(other, b"private")
    name = web / ".next/static/other.js"
    if kind == "symlink":
        name.symlink_to(other)
    elif kind == "symlink-dir":
        (web / ".next/server/alias").symlink_to(other.parent)
    elif kind == "symlink-build":
        (web / ".next").rename(web / "real")
        (web / ".next").symlink_to(web / "real")
    elif kind == "hard":
        os.link(other, name)
    elif kind == "fifo":
        os.mkfifo(name)
    else:
        with name.open("wb") as oversized:
            oversized.truncate(kit._FILE + 1)
    with pytest.raises((ValueError, OSError)):
        kit.pack(web, META)
    assert other.read_bytes() == b"private"


@pytest.mark.parametrize("kind", ["code", "preview", "action", "static", "user", "env", "manifest", "edge"])
def test_no_actions_ambiguous_credentials_or_leaks(kind, web):
    path = web / ".next"
    if kind == "code":
        put(path / kit._ACTIONS, {"node": {"private": {}}, "edge": {}, "encryptionKey": ACTION})
    elif kind == "preview":
        put(path / kit._PREVIEW, dict(PREVIEW, previewModeId="b" * 32))
    elif kind == "action":
        put(path / "static/z.js", ACTION.encode())
    elif kind == "static":
        put(path / "static/z.js", os.fsencode(web))
    elif kind == "user":
        put(path / "server/app/page.js", b"/home/developer/secret")
    elif kind == "env":
        put(path / ".env", b"malformed")
    elif kind == "manifest":
        (path / "server/app/healthz/route.js").unlink()
    else:
        put(path / kit._EDGE, edge("unexpected"))
    with pytest.raises(ValueError):
        kit.pack(web, META)


@pytest.mark.parametrize("bad", ["short", "extra", "changed", "metadata", "order", "key", "limit", "invalid"])
def test_invalid_transport_does_not_create_partial_output(web, out, bad, monkeypatch):
    payload = kit.pack(web, META)
    files = kit._parse(payload, META)
    expected = META
    if bad == "short":
        payload = payload[:-1]
    elif bad == "extra":
        payload += b"x"
    elif bad == "changed":
        payload = payload[:-1] + bytes([payload[-1] ^ 1])
    elif bad == "metadata":
        expected = dict(META, edition="google")
    elif bad == "order":
        payload = encoded(list(reversed(list(files.items()))))
    elif bad == "key":
        files[kit._ACTIONS] = (web / ".next" / kit._ACTIONS).read_bytes()
        payload = encoded(list(files.items()))
    elif bad == "limit":
        monkeypatch.setattr(kit, "_MAX", len(payload) - 1)
    else:
        payload = b"not-a-portal"
    with pytest.raises(ValueError):
        kit.inspect(payload, expected)
    with pytest.raises(ValueError):
        kit.unpack(payload, expected, out)
    assert not list(out.iterdir())


def test_linked_destinations_and_relative_paths_never_write(web, out, tmp_path):
    payload = kit.pack(web, META)
    alias = tmp_path.resolve() / "alias"
    alias.symlink_to(out)
    for destination in (alias, Path("relative")):
        with pytest.raises(ValueError):
            kit.unpack(payload, META, destination)
    (web / ".next").rename(web / "other")
    (web / ".next").symlink_to(out)
    with pytest.raises(FileExistsError):
        kit.unpack(payload, META, web)
    assert not list(out.iterdir())


@pytest.mark.parametrize("bad", [{}, {"node": 26}, {"node": {}}, {"meta": ["x"]}])
def test_metadata_is_flat_strings_only(web, bad):
    with pytest.raises(ValueError):
        kit.pack(web, bad)
