"""Offline supplement for the @next/font issue in the R10.49.23 intake.

python3.12 -B -m scripts.institution_web_provenance --intake /path/to/인수점검 \
    --inputs /private/new-dir --bundle web/node_modules/next/dist/compiled/@next/font/dist/fontkit/index.js --fetch

Omit --fetch to recheck locally. The private inputs include npm source, never run or shipped.
Only the later upstream notice and a review receipt are returned by collect().
"""
from __future__ import annotations

import argparse
from io import BytesIO
import json
from pathlib import Path
import re
import subprocess
import tarfile

from .institution_inventory import encode
from .institution_next_lineage import _read
from .institution_packages import digest, require
from .readiness_web_evidence import DELIVERY_REPORT_SHA256

TRACE = "0fc49e10a86078c12fb1f60e2e951313beed06470bb37f2217d4041d47362502"
ARCHIVE = "f9f926e7399a1a2533fd72614a2b2cdfab07e34a1d849c77a132f03a581b1510"
RELEASE = "bd386c393cbe7e247c382e2afb1bf25b39f4549b"
LATER = "d65a577ea30bfce9ce84dc8045860b2abbc1968b"
NOTICE = "cf22b8198f0886a8d4626121579114f23141070e1fceab02ab3c1c361e163440"
COMMENT = "946e69d6b071af68d9971aceb071ebc9b786a1bfe59e4e363ec6f1ad8f09e810"
NPM = "https://registry.npmjs.org/fontkit/-/fontkit-2.0.2.tgz"
API = "https://api.github.com/repos/foliojs/fontkit/"
RAW = "https://raw.githubusercontent.com/foliojs/fontkit/"
COMPARE = f"{API}compare/{RELEASE}...{LATER}?per_page=1&page=2"
REPLY = "https://github.com/foliojs/fontkit/pull/300#issuecomment-7012715374"
# File, attributed project, comment line, generated declaration line in dist/module.mjs.
# A source-level mention and its symbol do not establish the precise code retained.
REFERENCES = (
    ("src/utils.js", "base64-arraybuffer", 30, 5403),
    ("src/layout/UnicodeLayoutEngine.js", "HarfBuzz", 8, 5715),
    ("src/opentype/shapers/ArabicShaper.js", "HarfBuzz", 59, 7795),
    ("src/opentype/shapers/IndicShaper.js", "HarfBuzz", 25, 8737),
    ("src/opentype/GSUBProcessor.js", "HarfBuzz", 98, 9634),
    ("src/opentype/GPOSProcessor.js", "HarfBuzz", 230, 9782),
    ("src/glyph/GlyphVariationProcessor.js", "FreeType", 272, 11707),
)


def _check(ok):
    require(ok, "fontkit 2.0.2의 설치본, 원본 소스와 후속 고지 근거를 확인하세요.")


def _fetch(url):
    # All URL inputs are fixed in this module. Never follow a redirect or execute package code.
    return subprocess.run(["/usr/bin/curl", "-qfsS", "--proto", "=https", "--connect-timeout", "6",
                           "--max-time", "20", "--max-filesize", "1500000", url],
                          capture_output=True, check=True, timeout=25).stdout


def _source_files(archive):
    _check(digest(archive) == ARCHIVE)
    needed = {"package.json", "dist/module.mjs", "dist/module.mjs.map", *(r[0] for r in REFERENCES)}
    result = {}
    with tarfile.open(fileobj=BytesIO(archive), mode="r|gz") as tar:
        for member in tar:
            _check(not re.search(r"/(license|licence|copying)([.]|$)", member.name, re.I))
            name = member.name.removeprefix("package/")
            if name in needed:
                _check(member.name == "package/" + name and name not in result and member.isfile()
                       and not member.islnk() and 0 < member.size <= 4 << 20)
                result[name] = tar.extractfile(member).read()
    _check(result.keys() == needed)
    return result


def _history(commit, comparison, reply):
    _check(commit["sha"] == LATER and [(f["filename"], f["status"]) for f in commit["files"]] ==
           [("LICENSE", "added")])
    _check(comparison["base_commit"]["sha"] == comparison["merge_base_commit"]["sha"] == RELEASE and
           comparison["html_url"] == f"https://github.com/foliojs/fontkit/compare/{RELEASE}...{LATER}" and
           comparison["status"] == "ahead" and comparison["ahead_by"] == 70 and comparison["behind_by"] == 0)
    _check(reply["html_url"] == REPLY and reply["author_association"] == "MEMBER" and
           digest(reply["body"].encode()) == COMMENT)


def fetch_inputs(inputs):
    """Validate official sources and store only the pinned inputs plus a comparison receipt."""
    _check(inputs.absolute() == inputs.resolve() and not inputs.exists())
    archive = _fetch(NPM)
    files = _source_files(archive)
    registry = json.loads(_fetch("https://registry.npmjs.org/fontkit/2.0.2"))
    _check(registry["gitHead"] == RELEASE and registry["dist"]["tarball"] == NPM)
    for name in ("package.json", *(r[0] for r in REFERENCES)):
        _check(_fetch(f"{RAW}{RELEASE}/{name}") == files[name])
    _history(*(json.loads(_fetch(url)) for url in
               (API + "commits/" + LATER, COMPARE, API + "issues/comments/7012715374")))
    notice = _fetch(f"{RAW}{LATER}/LICENSE")
    _check(digest(notice) == NOTICE)
    inputs.mkdir(mode=0o700)
    for key, value in (("fontkit-2.0.2.tgz", archive), ("LICENSE-later.txt", notice),
                       ("source-check.json", _receipt(files))):
        with (inputs / key).open("xb") as out:
            out.write(value)


def _receipt(files):
    return encode(dict(source=RELEASE, added=LATER, compare=COMPARE, ahead_by=70, behind_by=0,
                       comment_sha256=COMMENT, notice_sha256=NOTICE, npm_sha256=ARCHIVE,
                       source_files={n: digest(files[n]) for n in ("package.json", *(r[0] for r in REFERENCES))}))


def _source_lines(mapping):
    """Decode only the source index of each segment of the pinned v3 map."""
    alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/"
    index = 0
    for nr, row in enumerate(mapping["mappings"].split(";"), 1):
        names = set()
        for segment in row.split(","):
            field = value = shift = 0
            for char in segment:
                code = alphabet.index(char)
                value |= (code & 31) << shift
                if code & 32:
                    shift += 5
                    continue
                if field == 1:
                    index += -(value >> 1) if value & 1 else value >> 1
                    _check(0 <= index < len(mapping["sources"]))
                    names.add(mapping["sources"][index])
                    break
                field += 1
                value = shift = 0
        if names:
            yield nr, names


def _references(files, bundle):
    mapping = json.loads(files["dist/module.mjs.map"])
    _check(mapping["version"] == 3 and len(set(mapping["sources"])) == len(mapping["sources"]))
    originals = dict(zip(mapping["sources"], mapping["sourcesContent"], strict=True))
    lines = files["dist/module.mjs"].decode().splitlines()
    mapped = dict(_source_lines(mapping))
    rows = []
    for name, project, line, nr in REFERENCES:
        source = originals[name]
        _check(source.encode() == files[name] and project.lower() in source.splitlines()[line - 1].lower()
               and mapped[nr] == {name})
        declaration = re.match(r"^(?:class|function) \$[0-9a-f]+\$export\$[0-9a-f]+\b", lines[nr - 1])
        _check(declaration and bundle.count(declaration[0].encode()) == 1)
        rows.append(dict(source=name, source_sha256=digest(files[name]), comment_line=line,
                         source_url=f"{RAW}{RELEASE}/{name}#L{line}", mentions=project,
                         mapped_line=nr, declaration=declaration[0], upstream_version=None))
    return rows


def collect(intake: Path, inputs: Path, bundle: Path):
    """Recheck the actual installed bundle and private inputs. Never infer permission."""
    report = json.loads(_read(intake / "검토/report.json", DELIVERY_REPORT_SHA256, 1 << 20))
    trace = json.loads(_read(intake / "근거검토/web/font-build.json", TRACE))
    row, = (c for c in report["components"] if c["group"] == "npm-nested" and c["name"] == "@next/font")
    _check(row["parent_sha256"] == trace["parent_sha256"] and not row["notices"] and
           row["evidence"] == trace["compiled_files"]["package.json"] and
           trace["fontkit"]["sha256"] == trace["compiled_files"]["dist/fontkit/index.js"])
    compiled = _read(bundle, trace["fontkit"]["sha256"], 1 << 20)
    files = _source_files(_read(inputs / "fontkit-2.0.2.tgz", ARCHIVE, 2 << 20))
    notice = _read(inputs / "LICENSE-later.txt", NOTICE)
    _read(inputs / "source-check.json", digest(_receipt(files)))
    source = trace["origins"]["fontkit@2.0.2"]
    metadata = json.loads(files["package.json"])
    _check(metadata["name"] == "fontkit" and metadata["version"] == "2.0.2" and metadata["license"] == "MIT"
           and digest(files["package.json"]) == source["metadata_sha256"] and source["archive"] == ARCHIVE
           and source["repository"]["base"] == f"{RAW}{RELEASE}/" and
           trace["fontkit"]["packages"]["fontkit@2.0.2"]["chunk_inputs"] ==
           {"dist/module.mjs": digest(files["dist/module.mjs"])})
    record = dict(schema="autograde.fontkit-provenance.v1", release=report["release"], group=row["group"],
                  name=row["name"], version=row["version"], evidence=row["evidence"], targets=row["targets"],
                  report_sha256=DELIVERY_REPORT_SHA256, trace_sha256=TRACE, compiled_sha256=digest(compiled),
                  input="fontkit@2.0.2", npm_url=NPM, comparison=json.loads(_receipt(files)),
                  source_map_sha256=digest(files["dist/module.mjs.map"]), references=_references(files, compiled),
                  declaration=metadata["license"], member_comment=REPLY, upstream_notice=f"{RAW}{LATER}/LICENSE",
                  original_notice_in_package=False, release_notice_confirmed=False, review_required=True,
                  summary="fontkit 저장소 구성원이 전체 릴리스의 MIT 표기를 확인했습니다. "
                          "첨부 원문은 2.0.2의 소스 커밋보다 70개 커밋 뒤에 추가됐습니다.",
                  remaining="2.0.2에 적용할 고지 문구와 별도 소스의 사용 범위를 검토하세요. "
                            "소스 주석과 번들 식별자가 일치해도 각 외부 프로젝트의 버전이나 적용 범위는 확정되지 않습니다.")
    return record, {"fontkit/provenance.json": encode(record), "fontkit/LICENSE-later.txt": notice}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ("intake", "inputs", "bundle"):
        parser.add_argument("--" + arg, type=Path, required=True)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        fetch_inputs(args.inputs)
    print(encode(collect(args.intake, args.inputs, args.bundle)[0]).decode(), end="")
