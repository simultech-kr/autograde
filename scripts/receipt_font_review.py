"""Compare four upstream references in the R10.49.28 fontkit bundle.

Use --fetch once with a new private --inputs directory. Re-run offline without
--fetch. Only the JSON sent to stdout is for reviewers. The fixed, dated files
are comparison points, not proof of an original donor revision or permission.
"""
from __future__ import annotations

import argparse
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import institution_web_provenance as kit
from scripts.check_babel_inputs import safe
from scripts.institution_inventory import encode
from scripts.institution_next_lineage import _member, _read
from scripts.institution_packages import digest, require

REVIEW = "29377242c240d09e1375ed8c9f25ac2d8d6e331cbd01677755602a2ca804ce7c"
NEXT = "https://raw.githubusercontent.com/vercel/next.js/54b876b6b161b0ecda19562eb264bec637e60d6d/"
ROOT_NOTICE = "ee765244e2d59f5234d474f62e0766fa0c8b99af967fdd4c0cb8dcb0c76ea224"
HB_NOTICE = "2a886915de4f296cdae5ed67064f86dba01d0c55286d86e8487f2a5caaf40216"

# Historical fontkit file containing the attribution and the comparison file
# from its referenced project. The fallback and Arabic references began in CoffeeScript.
POINTS = {
    "base64": ("src/utils.js", "b893da4b7061ca651bad5934edbd397647c0ee89",
               "3924250ad3044efdb5f0d3c07b8061a95b4ffea99b024b66ff4dcf643d824aef",
               "5339d8f0abed59c893e87116a785bf52acdc17aa", "src/index.ts",
               "de5d6002ea60ce936013c75e3633ffe13c55d6fb7f6feb12af64134097dadc56"),
    "fallback": ("src/layout/UnicodeLayoutEngine.coffee", "799dc1e717708879d7ff445613ed89a18d6495df",
                 "0db9267cbaee5e4a344a5c5b51ae6defe3495ecd27ff1a3f08630559809244ba",
                 "f724cc351640ee075a9867ef42df32cf5e0ef3b7", "src/hb-ot-shape-fallback.cc",
                 "49f5541c4cffca3a15982082610365f645eeef01922bddae4704584f80b1c969"),
    "arabic": ("src/opentype/shapers/ArabicShaper.coffee", "44ac7ea7fae7dcee19349e8e18892531f936ee6b",
               "8a98665a334e0d033923b7674be599a72e1cea13e684b1e4b06224efc350f2cd",
               "9002c27b2f54bb5135db92045c0d770b47317577", "src/hb-ot-shape-complex-arabic.cc",
               "af16b7eb84ec17887926a6dedbdb19372548dad7d52e24931f785cd5e43f4142"),
    "indic": ("src/opentype/shapers/IndicShaper.js", "a904c095d6aeb0125c1b7c9f6ac1cdd48764ebdd",
              "a0e696c0cefe9ccddb925e1a136407a1b14d1dfecb62c71b48add3d78a62a382",
              "06cfe3f7369684fc05fa16da7f6778350f8bcba5", "src/hb-ot-shape-complex-indic.cc",
              "8fd42fde574ebb25956b57aaa9d07f336d6f7d6211d6f5265d0ce70c66ec9923"),
}


def pins():
    files = {
        "fontkit.tgz": (kit.NPM, kit.ARCHIVE),
        "next.txt": (NEXT + "license.md", ROOT_NOTICE),
        "font.json": (NEXT + "packages/font/package.json",
                      "2f42225c5455a41318fa97385a140887ac297ce3644aaab39a0e934638dab192"),
    }
    for name, (path, ref, sha, rev, target, expected) in POINTS.items():
        repo, license_name, pin = "harfbuzz/harfbuzz", "COPYING", HB_NOTICE
        if name == "base64":
            repo, license_name = "niklasvh/base64-arraybuffer", "LICENSE"
            pin = "f3eca6ff762533fa5a77caf954a143e48afa204668cf97dce758c45a9e006be3"
        raw = f"https://raw.githubusercontent.com/{repo}/{rev}/"
        files[name + ".reference"] = (kit.RAW + ref + "/" + path, sha)
        files[name + ".source"] = (raw + target, expected)
        files[name + ".license"] = (raw + license_name, pin)
    return files


def fetch(folder):
    safe(folder)
    require(not folder.exists(), "새 원본 확인 폴더를 지정하세요.")
    files = {}
    for name, (url, pin) in pins().items():
        data = kit._fetch(url)
        require(digest(data) == pin, "고정한 원본과 다릅니다. " + name)
        files[name] = data
    folder.mkdir(mode=0o700)
    for name, data in files.items():
        with (folder / name).open("xb") as stream:
            stream.write(data)


def _check(condition):
    require(condition, "Next.js의 fontkit 대조 자료 또는 계산 결과를 확인하세요.")


def _arabic(upstream, module, installed):
    # Compare the two joining actions and next state of each 7 x 6 entry.
    item = r"([A-Z0-9]+),([A-Z0-9]+),([0-6])"
    reference = re.findall("{" + item + "}", upstream.split("arabic_state_table[][", 1)[1].split("};", 1)[0])
    table = module.split("const STATE_TABLE = ", 1)[1].split("];", 1)[0]
    shipped = re.findall(r"\[" + item + r"\]", re.sub(r"\s", "", table))
    names = {name: (action or "NONE").upper() for name, action in
             re.findall(r'const (\w+)=(?:"(isol|fina|fin2|fin3|medi|med2|init)"|null);', installed)}
    pairs = re.findall(r"\[(\w+),(\w+),([0-6])\]", installed)
    actual = [(names[a], names[b], c) for a, b, c in pairs if a in names and b in names]
    _check(reference == shipped == actual and len(reference) == 42)
    return dict(check="joining_state_transitions", compared=42, equal=42)


def _fallback(upstream, module, installed):
    def points(text):
        return [int(n, 16) for n in re.findall(r"case 0x(0[eE][a-fA-F0-9]{2})u?:", text)]
    reference, shipped = points(upstream), points(module)
    actual = [int(n) for n in re.findall(r"case (\d+):", installed) if 0xE00 <= int(n) <= 0xEFF]
    _check(len(reference) == 18 and shipped == actual and len(actual) == len(reference))
    diff = [(a, b) for a, b in zip(reference, actual, strict=True) if a != b]
    _check(diff == [(0xE4D, 0xE3D)])
    return dict(check="thai_lao_codepoint_sequence", compared=18, equal=17,
                candidate="U+0E4D", fontkit_and_bundle="U+0E3D")


def _indic(upstream, module, installed):
    reference = re.findall(r"HB_TAG\('([a-z])','([a-z])','([a-z])','([a-z])'\)",
                           upstream.split("indic_features[] =", 1)[1].split("};", 1)[0])
    tags = ["".join(parts) for parts in reference]
    for text in (module, installed):
        rows = re.findall(r"""['"]([a-z]{4})['"]""", text)
        _check(len(tags) == 21 and any(rows[i:i + 21] == tags for i, t in enumerate(rows) if t == tags[0]))
    return dict(check="indic_feature_order", compared=21, equal=21)


def _base64(upstream, module, installed):
    # Compare only three assignments. Normalize local names, whitespace and parentheses.
    def operations(code):
        normalized = re.sub(r"[()\s]", "", code)
        return [s for s in normalized.split(";") if s.startswith("bytes[p++]=")]
    match = re.search(r"let r=new Uint8Array\(t\);let a=0;for\(let t=0,n=e.length;[^}]+}", installed)
    _check(match is not None and ";r[a++]" in match[0])
    body = match[0].split(";r[a++]", 1)[1].rstrip("}")
    mapping = dict(r="bytes", a="p", n="encoded1", s="encoded2", i="encoded3", o="encoded4")
    restored = re.sub(r"\b[a-z]\b", lambda m: mapping[m[0]], "r[a++]" + body)
    values = operations(upstream)
    _check(len(values) == 3 and operations(module) == operations(restored) == values)
    return dict(check="base64_output_assignments", compared=3, equal=3)


def collect(review, next_dir, inputs):
    with ZipFile(BytesIO(_read(review, REVIEW, 2 << 20))) as archive:
        trace = _member(archive, "web/font-build.json", 256 << 10)
        _check(digest(trace) == kit.TRACE)
        bundle = json.loads(trace)
    origin = pins()
    files = {key: _read(inputs / key, pin, 2 << 20) for key, (_, pin) in origin.items()}
    sources = kit._source_files(files["fontkit.tgz"])
    metadata = json.loads(files["font.json"])
    _check(metadata["name"] == "@next/font" and metadata["version"] == "16.4.6"
           and metadata["devDependencies"]["fontkit"] == "2.0.2")
    _check(_read(next_dir / "license.md", ROOT_NOTICE) == files["next.txt"])
    compiled = next_dir / "dist/compiled/@next/font"
    expected = bundle["compiled_files"]
    _check(len(expected) == 57 and set(expected) ==
           {p.relative_to(compiled).as_posix() for p in compiled.rglob("*") if not p.is_dir() or p.is_symlink()})
    installed = {path: _read(compiled / path, sha, 2 << 20) for path, sha in expected.items()}
    js = installed["dist/fontkit/index.js"]
    # Existing v3 source-map checks bind each reference to a declaration in this exact bundle.
    refs = {row["source"]: row for row in kit._references(sources, js)}

    def evidence(key):
        url, sha = origin[key]
        return dict(url=url, sha256=sha)

    rows = {}
    for name, check in [("base64", _base64), ("arabic", _arabic), ("indic", _indic), ("fallback", _fallback)]:
        path, _, _, _, filename, _ = POINTS[name]
        source = path.replace(".coffee", ".js")
        module = sources[source].decode()
        mention = "niklasvh/base64-arraybuffer" if name == "base64" else "behdad/harfbuzz/blob/master/" + filename
        _check(mention in module and mention in files[name + ".reference"].decode())
        donor = files[name + ".source"]
        item = dict(historical_reference=evidence(name + ".reference"), candidate=evidence(name + ".source"),
                    candidate_notice=evidence(name + ".license"),
                    fontkit=dict(url=refs[source]["source_url"], sha256=refs[source]["source_sha256"]),
                    comparison=check(donor.decode(), module, js.decode()))
        if name != "base64":
            header = donor[:donor.index(b"*/") + 2]
            _check(header.startswith(b"/*") and b"Copyright" in header and b"Permission" in header)
            item["file_header"] = dict(bytes=len(header), sha256=digest(header))
        rows[name] = item
    return dict(schema="autograde.fontkit-comparisons.v1", release="R10.49.28", component="@next/font",
                evidence=expected["package.json"], compiled_sha256=digest(js), files_checked=len(installed),
                review_sha256=REVIEW, trace_sha256=digest(trace), upstream=evidence("font.json"),
                next_root_notice=evidence("next.txt"), fontkit_archive=evidence("fontkit.tgz"),
                comparisons=rows, donor_revision_confirmed=False, release_notice_confirmed=False,
                review_required=True, production_approved=False,
                remaining="주석에 명시한 프로젝트의 과거 파일과 일부 로직을 대조했습니다. 원본 버전과 적용할 고지는 별도 확인이 필요합니다. "
                          "GSUB, GPOS, FreeType, 유니코드 자료 등 나머지 참조는 이 대조에 포함되지 않습니다.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for option in ("review", "next", "inputs"):
        parser.add_argument("--" + option, type=Path, required=True)
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()
    if args.fetch:
        fetch(args.inputs)
    sys.stdout.buffer.write(encode(collect(args.review, args.next, args.inputs)))
