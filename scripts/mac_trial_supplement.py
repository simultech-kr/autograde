"""Match supplemental notice receipts to the actual Next bundles and Playwright fonts."""
from hashlib import sha256
import io
import json
from struct import iter_unpack, unpack_from
from zipfile import ZipFile

if __package__:
    from . import mac_trial_sources as sources
else:
    import mac_trial_sources as sources

PREFIX = "notices/trial/sources/"
MODULES = ".runtime/Autograde-Institution-Python/source/web/node_modules/"
BASE = MODULES + "next/dist/compiled/"
# SHA-256 over the compact, sorted {relative path: SHA-256} of 119 files in
# 16 directories from the published Next.js 16.4.6 npm archive.
TREE = "544ea3a3756eb639f4245ce47c303f3b9af999386fef0d03625d273deada309b"
WHEEL = "wheels/playwright-1.66.0-py3-none-macosx_11_0_arm64.whl"
VITE = "playwright/driver/package/lib/vite/"
ICONS = {
    VITE + "dashboard/assets/codicon-DCmgc-ay.ttf",
    VITE + "recorder/assets/codicon-DCmgc-ay.ttf",
    VITE + "traceViewer/codicon.DCmgc-ay.ttf",
}


def _check(ok):
    if not ok:
        raise ValueError("설치본의 웹 모듈 또는 글꼴이 고지 검토 대상과 일치하지 않습니다.")


def _marker(archive, index, root, name):
    prefix = root + name + "/"
    files = {path[len(prefix):]: record[0] for path, record in index.items() if path.startswith(prefix)}
    _check(sources.matches_marker(name, files))
    # Read these resources even when the index has the expected hashes. The
    # notice reader intentionally rejects empty files, but these include one.
    for relative, pin in files.items():
        path = prefix + relative
        _check(0 <= archive.getinfo(path).file_size <= 1024 and sources.digest(archive.read(path)) == pin)


def _web(archive, index, targets):
    names = [r["name"] for r in targets if r["group"] == "next"]
    _check(len(names) == len(set(names)) == 16 and len(targets) == 17)
    prefixes = tuple(BASE + name + "/" for name in names)
    tree = {k[len(BASE):]: v[0] for k, v in index.items() if k.startswith(prefixes)}
    _check(len(tree) == 119 and sources.digest(sources.encode(tree)) == TREE)
    _check(sources.MARKERS.keys() <= set(names))
    _check([r["name"] for r in targets if r["group"] == "npm"] == ["client-only"])
    # Exact npm provenance does not establish a package-specific notice.
    for name in sources.MARKERS:
        _marker(archive, index, BASE, name)
    _marker(archive, index, MODULES, "client-only")
    for target in targets:
        root = BASE if target["group"] == "next" else MODULES
        _check(target["source"] == root + target["name"] + "/package.json")


def _font(archive, index):
    _check(WHEEL in index and archive.getinfo(WHEEL).file_size <= 192 << 20)
    data = archive.read(WHEEL)
    _check(sha256(data).hexdigest() == index[WHEEL][0])
    with ZipFile(io.BytesIO(data)) as wheel:
        members = [n for n in wheel.namelist() if n.lower().endswith(".ttf")]
        _check(len(members) == 3 and set(members) == ICONS)
        for name in members:
            _check(wheel.getinfo(name).file_size == 80340)
            font = wheel.read(name)
            _check(sources.digest(font) == sources.FONT)
    return font  # All three copies have the same reviewed digest.


def _font_version(font):
    """Read the two version strings of the reviewed Codicon file, not a package release."""
    _check(len(font) == 80340 and sources.digest(font) == sources.FONT)
    _check(unpack_from(">IH", font) == (0x00010000, 11))
    tables = {}
    for tag, _, start, size in iter_unpack(">4sIII", font[12:12 + 11 * 16]):
        _check(tag not in tables and start + size <= len(font))
        tables[tag] = font[start:start + size]
    _check(tables.get(b"head", b"")[4:8] == b"\x00\x01\x00\x00")  # fontRevision 1.0
    table = tables.get(b"name", b"")
    _check(len(table) == 504 and unpack_from(">HHH", table) == (0, 16, 198))
    versions = []
    for platform, encoding, language, name_id, size, offset in iter_unpack(">6H", table[6:198]):
        if name_id == 5:
            start = 198 + offset
            _check(start + size <= len(table))
            versions.append((platform, encoding, language, table[start:start + size]))
    _check(versions == [(1, 0, 0, b"Version 1.11"), (3, 1, 1033, "Version 1.11".encode("utf-16-be"))])
    return "1.11"


def attach(archive, index, rows, read):
    """Independent of network and signing identity, including after native wheel re-signing."""
    verified = sources.verify(lambda key: read(PREFIX + key))
    records = json.loads(verified[sources.RECEIPT])["records"]
    targets = [r for r in rows if r["group"] in ("next", "npm") and not r["notices"]]
    _web(archive, index, targets)
    font_version = _font_version(_font(archive, index))
    extra = [
        dict(group="next", name="fontkit", source=BASE + "@next/font/dist/fontkit/index.js",
             version="2.0.2", license="MIT", notices=[]),
        dict(group="browser", name="Codicon", source=WHEEL + "!" + sorted(ICONS)[0],
             version=font_version, license="", notices=[]),
    ]
    rows.extend(extra)
    _check({r["name"] for r in targets + extra} == records.keys())
    for row in targets + extra:
        entry = records[row["name"]]
        row["evidence"] = {key: entry[key] for key in ("scope", "note", "sources")}
        if row["name"] == "Codicon":
            row["evidence"]["note"] += (
                " 글꼴 파일의 Mac·Windows 버전 문자열(name ID 5)은 모두 1.11입니다."
                " 패키지 버전은 확인되지 않았으며 별도 필드인 head.fontRevision은 1.0입니다."
            )
        row["notices"] = [PREFIX.removeprefix("notices/") + f for f in entry["files"]]
        if row["name"] == "@next/font":
            row["notices"] = ["origins/next-license.txt"]
    return verified
