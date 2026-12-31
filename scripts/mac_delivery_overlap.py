"""Static comparison for two previously authenticated Mac 10.49.2 ZIPs.

The caller authenticates both whole PYZ files before opening them. We read
members without extraction or execution. Matches describe bytes, not imports,
license obligations, or independent package versions.
"""
from __future__ import annotations

from hashlib import sha256
import json
from zipfile import ZipFile


WEB = ".runtime/Autograde-Institution-Python/source/web/"
COMPILED = "node_modules/next/dist/compiled/"
CLIENT = "client-only/error.js"
SERVER = "server-only/index.js"
STORE = "unistore/unistore.js"
FONT = "@next/font/dist/fontkit/index.js"
BABEL = "babel-packages/packages-bundle.js"
PINS = {
    CLIENT: (134, "7d211552731db17e1ff8635eea0970ef57ecc91b04b95536b9fa5abbfafaec26"),
    SERVER: (221, "2c4720b71eb03e5f75a83d43e6fd83c0446aa172a58a4d6ffbd74ecad72ba7b5"),
    STORE: (239, "07778c2ade6946d68cf6ea692ee2fef915cb8c18019ef2158507e32fbf2d2a1c"),
    FONT: (253, "46d99b59b83287d148de5655cbaab3408e46d05a8b636db5f5fc65cd1c0caf4f"),
    BABEL: (125, "1a20ee41e0ac0a702c4fa96a1b85530a14f8bc35a58c38df5cd0e3e738cc3c8e"),
}
BODY_PIN = "a407c43fa47457dbb38a4628442f18aeb8d47904bddd4242e09c44d2426fc43d"
STORE_BODY = slice(21, 579)  # Module 540, excluding its ncc function and bootstrap.
TREE_PIN = "79c264177a1905769582d72104426f3a78e67434f6ee5a2e755118e671e27989"
SUFFIXES = (".js", ".mjs", ".cjs", ".jsx")
API = ("action", "setState", "subscribe", "unsubscribe", "getState")
ERROR = b"This module cannot be imported from a Client Component"
BLOCK = 32
MIN_MATCH = 2 * BLOCK - 1


def _hash(data):
    return sha256(data).hexdigest()


def _require(condition):
    if not condition:
        raise ValueError("Mac 10.49.2 전체판과 경량판의 웹 스크립트 및 대조 범위를 확인하세요.")


def _pieces(originals):
    # Strip only the pinned unistore ncc shell. Shared loader bytes are not
    # evidence for a copy of the actual store implementation.
    pieces = dict(originals)
    body = originals[STORE][STORE_BODY]
    _require(_hash(body) == BODY_PIN)
    pieces[STORE] = body
    return pieces


def _blocks(pieces):
    # Every 63-byte run contains an entire aligned 32-byte block, even
    # when the run starts at offset 1. Index all occurrences, not just
    # the first one, and probe every possible offset in the other file.
    blocks = {}
    for key, source in pieces.items():
        for i in range(0, len(source) - BLOCK + 1, BLOCK):
            blocks.setdefault(source[i:i + BLOCK], []).append((key, i))
    return blocks


def _longest(pieces, blocks, target):
    """Return one longest exact span per source, in bytes, with zero-based offsets."""
    best = {}
    lookup = blocks.get
    for start in range(len(target) - BLOCK + 1):
        anchors = lookup(target[start:start + BLOCK])
        if not anchors:
            continue
        for key, anchor in anchors:
            previous = best.get(key)
            if previous:
                size, pos, ref = previous
                if pos - ref == start - anchor and start + BLOCK <= pos + size:
                    continue  # Same aligned span, already extended to both ends.
            source = pieces[key]
            left, right = 0, BLOCK
            while (left < min(start, anchor)
                   and target[start - left - 1] == source[anchor - left - 1]):
                left += 1
            while (start + right < len(target) and anchor + right < len(source)
                   and target[start + right] == source[anchor + right]):
                right += 1
            if left + right >= MIN_MATCH and (not previous or left + right > previous[0]):
                best[key] = (left + right, start - left, anchor - left)
    return best


def _compare(originals, scripts):
    pieces = _pieces(originals)
    offsets = {key: STORE_BODY.start if key == STORE else 0 for key in pieces}
    blocks = _blocks(pieces)
    matches = {key: [] for key in pieces}
    coverage, api, errors = [], [], []
    for path, data in scripts:
        coverage.append([path, len(data), _hash(data)])
        if ERROR in data:
            errors.append(path)
        if all(word.encode() in data for word in API):
            api.append(path)
        for key, (length, offset, source) in _longest(pieces, blocks, data).items():
            matches[key].append(dict(path=path, bytes=length, compact_offset=offset,
                                     parent_offset=source + offsets[key],
                                     sha256=_hash(data[offset:offset + length])))
    files = {}
    for key, spans in matches.items():
        spans.sort(key=lambda span: (-span["bytes"], span["path"]))
        files[key] = dict(catalog_row=PINS[key][0], parent_path=COMPILED + key, parent_sha256=_hash(originals[key]),
                          compared_sha256=_hash(pieces[key]), compared_bytes=len(pieces[key]),
                          parent_offset=offsets[key], matched_files=len(spans), matches=spans)
    files[STORE].update(api_terms=list(API), api_joint_files=api)
    files[SERVER].update(error_text=ERROR.decode(), error_text_files=errors)
    tree = json.dumps(coverage, ensure_ascii=False, separators=(",", ":")).encode()
    return dict(web_js_files=len(coverage), web_js_bytes=sum(row[1] for row in coverage),
                web_js_tree_sha256=_hash(tree), files=files)


def inspect(parent: ZipFile, compact: ZipFile) -> dict:
    """Compare pre-authenticated full and classroom archives, keeping their notices unchanged."""
    before, after = set(parent.namelist()), set(compact.namelist())
    _require(len(before) == len(parent.infolist()) and len(after) == len(compact.infolist()))
    originals = {}
    for key, (_, pin) in PINS.items():
        path = WEB + COMPILED + key
        _require(path in before and path not in after)
        data = parent.read(path)
        _require(_hash(data) == pin)
        originals[key] = data
    scripts = (name for name in sorted(after) if name.startswith(WEB) and name.endswith(SUFFIXES))
    report = _compare(originals, ((name[len(WEB):], compact.read(name)) for name in scripts))
    _require(report["web_js_tree_sha256"] == TREE_PIN)
    files = report["files"]
    _require(len(files[CLIENT]["matches"]) == 1)
    client = files[CLIENT]["matches"][0]
    _require(client["path"] == "node_modules/" + CLIENT and client["sha256"] == PINS[CLIENT][1])
    _require(not files[SERVER]["matches"] and not files[SERVER]["error_text_files"])
    _require(not files[STORE]["matches"] and not files[STORE]["api_joint_files"])
    babel = files[BABEL]["matches"][0]
    _require(babel["path"] == COMPILED + "webpack/bundle5.js" and babel["bytes"] == 2629)
    _require(files[FONT]["matches"][0]["bytes"] == 378)
    summary = (f"경량판 웹 스크립트 {report['web_js_files']:,}개에서 전체판의 파일 5개와 {MIN_MATCH}바이트 이상 "
               "연속으로 일치하는 구간을 대조했습니다. server-only 오류문과 공통 로더를 뺀 unistore 본문은 "
               "발견되지 않았습니다. client-only 오류문은 상위 패키지에 그대로 남아 있습니다. "
               "Babel과 webpack의 구문 표, fontkit과 다른 번들의 로더에 공통 구간이 있습니다. "
               "이 대조만으로 변형된 코드의 유무, 실행 여부, 버전 또는 재배포 권리를 판단할 수 없습니다.")
    return dict(report, schema="autograde.mac-delivery-overlap.v1", release="10.49.2", summary=summary,
                web_root=WEB, extensions=list(SUFFIXES), minimum_bytes=MIN_MATCH, runtime_observed=False,
                match_scope="원본별·대상 파일별 최장 일치 구간 1개, 0부터 시작하는 바이트 위치",
                evaluation_only=True, production_approved=False, license_review_complete=False)
