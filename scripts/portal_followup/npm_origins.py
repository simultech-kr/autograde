"""Static provenance for five release-specific npm notice questions. No JS is evaluated.

Only acquire() uses the network. collect() reads pinned archives and an offline
cache. Matching content or an import site does not demonstrate a grant, the
license of individual inputs or execution of a module by a particular host.
"""
import base64
from hashlib import sha1, sha512
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
from zipfile import ZipFile

from scripts.build_cohort_receiving import _read
from scripts.build_compact_portal import encode
from scripts.institution_packages import digest, require
from scripts.portal_components.evidence import members, original, pinned
from scripts.portal_followup.releases import for_number
from scripts.portal_intake import catalog

# Legacy callers read these defaults. Collection always resolves its own release.
REVIEW = for_number(53).review
REVIEW_SHA256 = for_number(53).review_sha256
NEXT = "954cc114e2e4f57464f6d2f6640ec9b7a8e493ad4373c692b2d37d135da2806a"
NAMED = {"component-0093": "@next/font", "component-0043": "client-only", "component-0114": "client-only",
         "component-0201": "server-only", "component-0221": "unistore"}
NPM = "https://registry.npmjs.org/"
ADDED = "ff19e7ad304fe10c05b67b0e1eb26cd32de00c18"
RAW = "https://raw.githubusercontent.com/vercel/next.js/" + ADDED + "/"
TREE = "https://api.github.com/repos/"
INPUTS = {
    "taskfile.js": (RAW + "packages/next/taskfile.js", "a73a421fb9576579853da4325825656cb49022749155427b0cb52ab618e61c2b"),
    "pnpm-lock.yaml": (RAW + "pnpm-lock.yaml", "05cc8f7c547055719bc6fe8e9041937c835f7892e1ad10553085460998d3d37b"),
    "server-only.tgz": (NPM + "server-only/-/server-only-0.0.1.tgz",
                        "1e4047892103e8f81503c99fb88ad47394b8438088c999e683ae2e6987145271"),
    "unistore.tgz": (NPM + "unistore/-/unistore-3.4.1.tgz", "894e04593ba98d04f8225eb3f3a9505e232853b27a03ad7d84318a2cf2fbee83"),
    "dfa.tgz": (NPM + "dfa/-/dfa-1.2.0.tgz", "d781eb3a307ab6aa2d97028f695b17dbeadf6fd27788c333b1fb96d18d2a23ad"),
    "swc.tgz": (NPM + "@swc/helpers/-/helpers-0.4.14.tgz", "86114616bbdc26274bd7c0cab125ddc8f482b41f19a69b23df5d02962a9626c0"),
    "brotli.tgz": (NPM + "brotli/-/brotli-1.3.3.tgz", "3c7c260f6263df95fee49a9119e9fd21227d628b6c9d99080a75edfd9e2bdb24"),
    "fontkit.tgz": (NPM + "fontkit/-/fontkit-2.0.2.tgz", "f9f926e7399a1a2533fd72614a2b2cdfab07e34a1d849c77a132f03a581b1510"),
    "dfa-tree": (TREE + "foliojs/dfa/git/trees/3f5e603e5082caedabefefdf53e8a6ca3111e966?recursive=1",
                 "68fefc592de7404c9ab4aa06667fe201ddb9fc642dad4d31f869ad8dca3b8f49"),
    "fontkit-tree": (TREE + "foliojs/fontkit/git/trees/bd386c393cbe7e247c382e2afb1bf25b39f4549b?recursive=1",
                     "8fca9a7baad14804c3ba2a377a8114df15f3c8db37dd887e53a23c86fa30282a"),
    "unistore-tree": (TREE + "developit/unistore/git/trees/c266d1fb93b7c585d1a9110f4da35af0991a624c?recursive=1",
                      "937716d11d4de0abe72199e96071f3489b210296cb86c29920f2d9c26da02be3"),
}
WRAPPER = "package/dist/compiled/"
BUILD = ["package/dist/" + variant + "build/" for variant in ("", "esm/")]


def acquire(cache: Path):
    """Fetch into a fresh or partially populated private directory, refusing replacements."""
    cache.mkdir(mode=0o700, parents=True, exist_ok=True)
    require(cache.resolve() == cache.absolute(), "실제 캐시 경로를 입력하세요.")
    for name, (url, pin) in INPUTS.items():
        target = cache / name
        if os.path.lexists(target):
            require(digest(_read(target, 2 << 20)) == pin, f"{name} 원본 지문이 다릅니다.")
            continue
        data = subprocess.run(["curl", "-q", "--proto", "=https", "-fsS", "--max-time", "35",
                               "--max-filesize", "2097152", url], check=True, capture_output=True, timeout=40).stdout
        require(digest(data) == pin, f"{name} 원본 지문이 다릅니다.")
        with target.open("xb") as f:
            f.write(data)


def _shipped(media, release):
    """Read all six delivered package members, and inspect each unique archive once."""
    pins = catalog.expected(release.number)
    expected = {"next": NEXT, "styled-jsx": "42484b6c98ce658ee672927a3f7b9ac8920dfff3e406c01fbd62e2a8761bb7f9",
                "client-only": "dcd7bc3868e2d3518d08944559952e4a68f581d89a84b6892de9fd8f40860b19"}
    archives, inputs = {}, {}
    for outer, pin in sorted(pins.items()):
        if outer == catalog.update(release.number):
            continue
        inner = outer.replace("Server-" + release.version, "Compact")
        with original(media, outer, pins, release.number) as kit:
            raw = kit.read(inner)
        with ZipFile(BytesIO(raw)) as z:
            meta = json.loads(z.read("manifest.json"))
            packages = z.read("packages.zip")
        require(meta["release"] == release.version
                and outer == catalog.install(meta["edition"], meta["target"], release=release.number)
                and meta["files"]["packages.zip"] ==
                {"sha256": digest(packages), "size": len(packages)}, "내부 설치본의 패키지 지문을 확인하세요.")
        selected = {r["name"]: r for r in meta["packages"] if r["name"] in expected}
        require(selected.keys() == expected.keys(), "세 패키지 중 누락된 항목이 있습니다.")
        archives[outer] = dict(sha256=pin, inner=inner, inner_sha256=digest(raw),
                               packages_sha256=digest(packages), packages=selected)
        del raw
        with ZipFile(BytesIO(packages)) as deps:
            for name, row in selected.items():
                body = deps.read(row["member"])
                require(row["kind"] == "npm" and expected[name] == row["sha256"] == digest(body)
                        and sha512(body).hexdigest() == row["sha512"], f"{name} 배포 지문이 다릅니다.")
                inputs.setdefault(name, body)
        del packages
    require(len(archives) == 6, "서버 6종을 확인하세요.")
    return inputs, archives


def _git_id(raw):
    # Git blob object id, used only for matching paths to pinned upstream trees.
    return sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw, usedforsecurity=False).hexdigest()


def _source_map(cache, name, entry, count):
    """Check the sources attached to the exact module used in this build."""
    tree = json.loads(cache[name + "-tree"])
    blobs = {e["path"]: e["sha"] for e in tree["tree"] if e["type"] == "blob"}
    require(not tree["truncated"] and ("/" + tree["sha"] + "?") in INPUTS[name + "-tree"][0],
            "원본 트리와 소스 버전을 확인하세요.")
    tgz = cache[name + ".tgz"]
    js = "package/" + entry
    raw = members(tgz, {js, js + ".map"})
    source = json.loads(raw[js + ".map"])
    require(source["version"] == 3 and raw[js].rstrip().endswith(("sourceMappingURL=" + Path(entry).name + ".map").encode()),
            f"{name} 소스 맵 연결을 확인하세요.")
    paths = [p.removeprefix("../") for p in source["sources"]]
    require(len(paths) == len(set(paths)) == len(source["sourcesContent"]) == count, "소스 맵 항목 수가 다릅니다.")
    included = {} if name == "dfa" else members(tgz, {"package/" + path for path in paths})
    generated = {}
    for path, original_text in zip(paths, source["sourcesContent"], strict=True):
        data = original_text.encode()
        require(name == "dfa" or included["package/" + path] == data, "소스 맵과 npm 파일이 다릅니다.")
        if path not in blobs:
            generated[path] = data
        else:
            require(_git_id(data) == blobs[path], f"{path}의 Git 원본과 소스 맵이 다릅니다.")
    proof = dict(commit=tree["sha"], module=entry, module_sha256=digest(raw[js]), map_sha256=digest(raw[js + ".map"]),
                 map_entries=count, git_matches=count - len(generated), map_only=sorted(generated))
    return raw[js], proof, generated, blobs


def _tokens(source, renames):
    # Only used with the two pinned JS fragments. Preserve word boundaries and
    # property names. This is a token comparison, not general JS equivalence.
    text = re.sub(rb"/\*.*?\*/|//[^\n]*", b"", source, flags=re.S).decode().replace("'", '"')
    text = re.sub(r"(?<!\.)\b[A-Za-z_]+\b(?!\s*:)", lambda m: renames.get(m[0], m[0]), text)
    return re.findall(r"[a-zA-Z_0-9]+|[^\s]", re.sub(r";(?=\s*(?:}|$))", "", text))


def _piece(bundle, source, start, end, renames):
    left = bundle.find(start)
    right = bundle.find(end, left)
    require(0 <= left < right and bundle.count(start) == 1, "번들 안의 비교 범위를 확인하세요.")
    part = bundle[left:right]
    require(_tokens(source, renames) == _tokens(part, {}),
            "번들에 포함된 코드 구간이 다릅니다.")
    return dict(source_sha256=digest(source), start_byte=left, end_byte_exclusive=right,
                deployed_sha256=digest(part), identifier_map=renames,
                comparison="Pinned JS token comparison. Ignore comments, spacing, quote style and trailing semicolons.")

def _font(cache, dist, source):
    trace = source["fontkit"]
    bundle = dist[WRAPPER + "@next/font/dist/fontkit/index.js"]
    loader = WRAPPER + "@next/font/dist/local/loader.js"
    require(digest(bundle) == trace["sha256"] and b"require('../fontkit').default" in dist[loader],
            "fontkit 원본 연결을 확인하세요.")
    module, font, generated, git = _source_map(cache, "fontkit", "dist/module.mjs", 112)
    dfa, machine, missing, _ = _source_map(cache, "dfa", "index.js", 1)
    path = "src/opentype/shapers/"
    require(not missing and set(generated) == {path + "indic.json", path + "use.json"}, "생성된 자료 두 건을 확인하세요.")
    tables = {}
    for key, raw in generated.items():
        stem = Path(key).stem
        compiler = path + "gen-" + stem + ".js"
        grammar = path + stem + ".machine"
        files = members(cache["fontkit.tgz"], {"package/" + compiler, "package/" + grammar})
        gen = files["package/" + compiler]
        require(all(git[k[8:]] == _git_id(v) for k, v in files.items())
                and b"from 'dfa/compile.js'" in gen and Path(grammar).name.encode() in gen
                and b"writeFileSync(new URL('" + Path(key).name.encode() + b"'" in gen
                and module.count(raw) == bundle.count(raw) == 1, "글꼴 데이터와 배포 번들을 대조할 수 없습니다.")
        tables[key] = dict(sha256=digest(raw), bytes=len(raw), module_offset=module.index(raw),
                           deployed_offset=bundle.index(raw), generator=compiler, grammar=grammar, regenerated=False)
    machine["module_974"] = _piece(bundle, dfa, b'"use strict";var t=1;var r=0;class StateMachine', b"},222:e=>",
                                  dict(INITIAL_STATE="t", FAIL_STATE="r", module="e", dfa="e", str="e",
                                       self="a", state="n", startRun="s", lastAccepting="i", lastState="o",
                                       p="l", c="u", actions="t", start="r", end="a", tags="n", tag="s"))
    dependencies = {}
    for name, label in (("fontkit", "fontkit@2.0.2"), ("dfa", "dfa@1.2.0"),
                        ("brotli", "brotli@1.3.3"), ("swc", "@swc/helpers@0.4.14")):
        expected = trace["packages"][label]["chunk_inputs"]
        data = cache[name + ".tgz"]
        require(digest(data) == source["origins"][label]["archive"], "기존 npm 자료와 다릅니다.")
        bound = dependencies[name] = members(data, {"package/" + k for k in expected})
        require({key[8:]: digest(value) for key, value in bound.items()} == expected, "번들 입력 파일이 다릅니다.")
        if name == "brotli":
            headers = sorted(p[8:] for p, raw in bound.items() if b"Apache License, Version 2.0" in raw)
            locations = {"dec/streams.js": b"function BrotliInput(", "dec/huffman.js": b"function HuffmanCode(",
                         "decompress.js": b"e.exports=r(713).BrotliDecompressBuffer"}
            require(headers == trace["brotli_apache_headers"] and set(expected) - set(headers) == locations.keys()
                    and all(bundle.count(needle) == 1 for needle in locations.values()), "Brotli 선언 대조 실패")
            brotli = dict(headers=headers, other_symbol_offsets={k: bundle.index(v) for k, v in locations.items()},
                          symbols_only=True)
    helper = dependencies["swc"]["package/src/_define_property.mjs"]
    swc = _piece(bundle, helper.removeprefix(b"export default "), b"function _defineProperty(", b"var z=",
                 dict(obj="e", key="t", value="r"))
    swc.update(original_sha256=digest(helper), omitted_prefix="export default ")
    return dict(loader=loader, loader_sha256=digest(dist[loader]), deployed_sha256=digest(bundle),
                fontkit=font, tables=tables, dfa=machine, brotli=brotli, swc=swc)


def _marker(cache, dist, name, tgz, trace):
    key = "error" if name == "client-only" else "empty"
    required = {"index.js", "package.json", key + ".js"}
    src = members(tgz, {"package/" + item for item in required})
    locked = "sha512-" + base64.b64encode(sha512(tgz).digest()).decode()
    require(trace["original_commit"] == ADDED and digest(tgz) == trace["npm_sha256"]
            and ("  /" + name + "/0.0.1:\n    resolution: {integrity: " + locked + "}").encode() in cache["pnpm-lock.yaml"]
            and (".source(join(dirname(require.resolve('" + name + "')), '*'))\n"
                 "    .target('src/compiled/" + name + "')").encode() in cache["taskfile.js"],
            f"{name} 도입 시점의 의존성과 복사 규칙이 다릅니다.")
    for filename in required:
        body = dist[WRAPPER + name + "/" + filename]
        require(body == src["package/" + filename] and digest(body) == trace["compiled_files"][filename],
                "npm과 현재 내장 마커의 내용이 다릅니다.")
    aliases = {}
    for folder in BUILD:
        filename = folder + "create-compiler-aliases.js"
        for value in ("index", key):
            statement = f"'{name}$': 'next/dist/compiled/{name}/{value}'".encode()
            require(dist[filename].count(statement) == 1, "서버와 클라이언트 참조 대조 실패")
        aliases[filename] = digest(dist[filename])
    return dict(archive=trace["marker"]["npm_url"], sha256=digest(tgz), original_commit=ADDED,
                lock_integrity=locked, compiled=trace["compiled_files"], alias_files=aliases)


def _store(cache, dist, receipt):
    entry, trace, missing, _ = _source_map(cache, "unistore", "dist/unistore.js", 2)
    binding = receipt["binding"]
    body = dist[WRAPPER + "unistore/unistore.js"]
    require(not missing and digest(entry) == binding["npm_main_sha256"]
            and digest(body) == binding["bundle_sha256"], "unistore 버전 대조 실패")
    plain = entry.split(b";\n//# sourceMappingURL=", 1)[0]
    converted = bytearray()
    for start, end, names in binding["identifier_substitutions_half_open"]:
        converted.extend(re.sub(rb"[a-zA-Z_]+", lambda m: names.get(m[0].decode(), m[0].decode()).encode(),
                                plain[start:end]))
    left, right = binding["module_540_range_bytes_half_open"]
    require(converted == body[left:right] and digest(converted) == binding["module_540_sha256"], "모듈 540 대조 실패")
    links = {folder + "output/" + page + ".js" for folder in BUILD for page in ("index", "store")}
    require(all(b"next/dist/compiled/unistore" in dist[p] for p in links), "빌드 출력 모듈의 참조가 다릅니다.")
    return dict(source=trace, binding=binding, static_references={p: digest(dist[p]) for p in sorted(links)})


def collect(media: Path, cache: Path, *, number=53) -> tuple[list[dict], dict[str, bytes]]:
    release = for_number(number)
    inputs = {}
    for name, (_, pin) in INPUTS.items():
        raw = _read(cache / name, 2 << 20)
        require(digest(raw) == pin, f"{name}의 지문이 다릅니다.")
        inputs[name] = raw
    with pinned(media / release.review / (release.review + ".zip"), release.review_sha256, 4 << 20) as z:
        index = json.loads(z.read("index.json"))
        require(index["release"] == release.version, "웹 패키지 검토 목록의 판을 확인하세요.")
        rows = {item["id"]: item for item in index["rows"] if item["id"] in NAMED}
        prior = {key: json.loads(z.read("prior/reference/web/web/" + key + ".json"))
                 for key in ("font-build", "client-only", "server-only", "unistore")}
        historic = json.loads(z.read("prior/reference/web/previous/web/unistore.json"))
    require(rows.keys() == NAMED.keys() and all(row["title"] == NAMED[k] and row["topic"] == "missing"
            and not row["notices"] for k, row in rows.items()), "기존 검토 자료가 다릅니다.")
    shipped, packages = _shipped(media, release)
    wanted = {folder + file for folder in BUILD for file in ("output/index.js", "output/store.js", "create-compiler-aliases.js")}
    wanted.add(WRAPPER + "@next/font/dist/local/loader.js")
    for key, evidence in prior.items():
        require(evidence["parent_sha256"] == NEXT, "상위 Next.js 파일이 다릅니다.")
        prefix = "@next/font" if key == "font-build" else key
        wanted.update(WRAPPER + prefix + "/" + path for path in evidence["compiled_files"])
    dist = members(shipped["next"], wanted)
    common = "npm-origins/inputs.json"
    files = {common: encode(dict(archives=packages, review_sha256=release.review_sha256,
                                 inputs={name: dict(url=url, sha256=pin) for name, (url, pin) in INPUTS.items()}))}
    records = []

    def add(num, summary, remaining, checks, trace):
        rid = "component-" + num
        key = "npm-origins/" + rid + ".json"
        target = digest(shipped["client-only"]) if num == "0043" else digest(dist[WRAPPER + NAMED[rid] + "/package.json"])
        require(rows[rid]["sha256"] == target, "검토 대상 지문이 다릅니다.")
        files[key] = encode(dict(id=rid, sha256=target, release=release.version, static_only=True, review_required=True,
                                 release_notice_confirmed=False, redistribution_approved=False, evidence=trace))
        records.append(dict(id=rid, title=NAMED[rid], summary=summary, remaining=remaining, checks=checks, proof=[key, common]))

    add("0093", "6종의 Next.js에서 dfa 실행 모듈과 SWC 함수, 글꼴 데이터 두 건의 실제 위치를 확인했습니다.",
        "fontkit 2.0.2와 dfa 1.2.0의 원문, 생성 자료의 원출처와 SWC·Brotli의 적용 범위를 공급자에게 확인하세요.",
        ["fontkit 소스 맵 112개 중 110개가 Git 원본과 같습니다. 나머지 indic.json과 use.json은 npm과 내장 번들에 같은 바이트로 들어 있습니다.",
         "dfa 1.2.0의 index.js와 번들 974번 모듈, SWC의 _defineProperty 함수는 지정한 이름과 서식을 맞춘 뒤 토큰이 일치합니다.",
         "Brotli 입력 10개 중 7개에 Apache 문구가 있습니다. 나머지 세 파일과 관련된 기호의 위치도 기록했습니다."],
        _font(inputs, dist, prior["font-build"]))
    for name, num, data in (("client-only", "0114", shipped["client-only"]), ("server-only", "0201", inputs["server-only.tgz"])):
        trace = _marker(inputs, dist, name, data, prior[name])
        add(num, "Next.js 내장본과 도입 시점의 복사 규칙 및 0.0.1 패키지를 대조했습니다.",
            "도입한 저장소의 고지를 자동 적용할 수 없습니다. 원 배포자에게 0.0.1의 저작권 표시와 전문을 확인하세요.",
            ["도입 시점의 pnpm 지문과 npm 파일이 일치합니다. 내장 사본의 파일 3개도 같습니다.",
             "빌드 설정 두 곳에서 서버와 클라이언트용 참조를 확인했습니다."], trace)
    styled = members(shipped["styled-jsx"], {"package/package.json", "package/dist/index/index.js"})
    require(json.loads(styled["package/package.json"])["dependencies"]["client-only"] == "0.0.1"
            and b"require('client-only')" in styled["package/dist/index/index.js"], "styled-jsx 참조가 다릅니다.")
    add("0043", "독립 설치 경로는 styled-jsx 5.1.6이 참조합니다.",
        "원 배포자에게 두 배포 위치에 적용할 0.0.1 고지를 요청하세요.",
        ["설치본 6종의 독립 패키지 지문이 같습니다.", "styled-jsx의 의존성 선언과 진입 파일에 모두 참조가 있습니다."],
        {key: digest(data) for key, data in styled.items()})
    add("0221", "unistore 3.4.1과 Next.js 빌드 출력 모듈 네 곳의 참조를 확인했습니다.",
        "3.4.1 당시의 고지 전문과 이 내장 모듈에 적용할 저작권 표시를 확인하세요.",
        ["소스 맵 두 항목을 같은 버전의 npm과 Git 원본에서 확인했습니다.",
         "실제 모듈 540의 558바이트를 이전 대조표의 식별자 치환 규칙으로 대조했습니다."],
        _store(inputs, dist, historic))
    return records, files
