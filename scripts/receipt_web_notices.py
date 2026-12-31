"""Offline npm attribution review for both R10.49.28 server editions.

Recompute the installed web tree from the actual server kits and dependency
transfers. Read the comparison ZIP as data only. Do not inherit approvals.
"""
from __future__ import annotations

import argparse
from base64 import b64encode
from hashlib import sha512
from html import escape
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_school_comparison as layout
from scripts import classroom_operations as ops
from scripts import institution_web_provenance as font
from scripts import next_semver_rebuild as semver
from scripts import readiness_web_evidence as support
from scripts import school_comparison as comparison
from scripts.institution_inventory import encode
from scripts.institution_next_sources import _pack
from scripts.institution_packages import digest, require
from scripts.prepare_offline_classroom import local

RELEASE = ops.receipt.RELEASE
FONT_MAP = "70121d3e5eba0101d8e19773db40e1b294a9aac2ffbca92efbba055da21bd122"
FETCH = "101bbdd058c7ce373308e52d5cd5767fa7a571405d5793f2f92ac6ac6e369067"
OVERRIDE = "next/dist/compiled/semver/package.json"
GROUPS = {"npm", "npm-nested"}
NEXT_ORIGINS = "4a20ebcff70223c813ebbce7ed397485463dd1bbe5447d06e5393fa236b82afd"
NPM_ORIGINS = "21eaea949cad51c269612ff0212a43af02b9ee6169c6ee9330eb83312ad8c606"
NATIVE = {
    "sharp-libvips-darwin-arm64": "878aa25ceeb249d9f1b59d852d854d547ab8edb7698769fc33efb0c026f6fb11",
    "sharp-libvips-linux-x64": "65e7a3f747da69ff5d1b46474cd2f663b770bf3e9625d10773d570aae3b882df",
    "swc-darwin-arm64": "677efc9d96e42822e55cba555baf845d2bd1da40f77d2226ddf0c23b94717301",
    "swc-linux-x64-gnu": "e009237a6c19c19184cb5455da1f94d487477f5e0fb0eff25666007c05e225b7",
}


def pinned(path, expected, limit=1 << 20):
    data = local(path, limit)
    require(digest(data) == expected, f"대조용 원본이 다릅니다. {path.name}")
    return data


def subtree(tree, folder):
    prefix = folder + "/"
    return {k[len(prefix):]: v[2] for k, v in tree.items() if k.startswith(prefix)}


def compare_rows(rows, web, locked):
    """Associate each notice with its installed file, keeping supplements separate."""
    direct = {row["origin"]: row["evidence"] for row in rows if row["group"] == "npm"}
    require(direct == {k: v["sha256"] for k, v in locked.items()}, "의존성 목록과 npm 파일이 다릅니다.")
    for row in rows:
        origin = row["origin"]
        nested = row["group"] == "npm-nested"
        name = origin.split("/")[0] if nested else origin.removeprefix("node_modules/")
        entry = origin if nested else name + "/package.json"
        require(entry in web and web[entry][0] == name, f"설치 파일을 확인하세요. {entry}")
        if nested:
            if entry == OVERRIDE:
                require(row["evidence"] == semver.ORIGINAL["package.json"] and row["version"] == "7.3.2"
                        and subtree(web, layout.EMBEDDED) == semver.UPDATED,
                        "Next.js 내부 semver 교체본이 다릅니다.")
                row["effective_version"] = "7.8.6"
            else:
                require(web[entry][2] == row["evidence"], f"내장 파일이 다릅니다. {entry}")
            parent = direct["node_modules/" + name]
            require(row.get("parent_sha256", parent) == parent, "내장 파일의 상위 npm 원본이 다릅니다.")
            row["parent_sha256"] = parent
        else:
            require(locked[origin]["integrity"] == row["integrity"], "npm 잠금 정보가 다릅니다.")
            row["source_url"] = locked[origin]["url"]
        row["optional"] = name in comparison.OPTIONAL
        row["entry"] = entry
        row["entry_sha256"] = web[entry][2]
        if "native" in row:
            native = row["native"]
            require(native["manifest_sha256"] == row["entry_sha256"]
                    and web[name + "/" + native["native"]][2] == native["native_sha256"],
                    f"기종별 실행 파일과 근거가 다릅니다. {name}")
        for item in row["notice_sources"]:
            key = name + "/" + item["origin"]
            if item["kind"] == "package":
                require(key in web and web[key][2] == Path(item["file"]).stem,
                        f"설치된 고지 파일이 다릅니다. {key}")
            else:
                require(item["kind"] == "supplement", "보충 자료 유형을 확인하세요.")


def install_scope(kit, locks, vendor, tool, transfer, reference, rows, scope):
    edition, target = scope.split("/")
    packed = pinned(transfer / (scope + ".zip"), reference["sha256"], 120 << 20)
    baseline = layout.offline.baseline(locks)
    packages, modules = layout.offline.dependencies(locks, target)
    web, bins, locked = {}, {}, {}
    with ZipFile(BytesIO(packed)) as bundle:
        require(layout.offline._read_manifest(bundle) == layout.offline.manifest(target, packages, origin=baseline),
                "의존성 ZIP의 명세가 다릅니다.")
        for path, pkg in modules.items():
            data = bundle.read(pkg.member)
            pkg.verify(data)
            locked[path] = dict(sha256=digest(data), url=pkg.url,
                                integrity="sha512-" + b64encode(sha512(data).digest()).decode())
            layout.npm_files(web, data, path.removeprefix("node_modules/"), bins)
    require(subtree(web, layout.EMBEDDED) == semver.ORIGINAL, "Next.js 공급 원본을 확인하세요.")
    layout.patched(web, vendor)
    expected = comparison.reference(BytesIO(tool), edition, target)
    require(expected["release"] == RELEASE and expected["kit"] == kit and expected["transfer"] == digest(packed)
            and expected["report_sha256"] == ops.RECEIPT_INDEX and expected["roots"][layout.WEB] == web
            and expected["bins"] == bins, f"{scope} 설치 대조 도구의 기준 파일과 다릅니다.")
    subset = [r for r in rows if scope in r["targets"]]
    compare_rows(subset, web, locked)
    selected = {r["evidence"]: r["entry_sha256"] for r in subset if r["issues"]}
    require(selected == {r["evidence"]: r["sha256"] for r in expected["review"] if r["group"] in GROUPS},
            "검토 대상과 검사 도구의 파일 지문이 다릅니다.")
    counts = dict(kit_sha256=kit, transfer_sha256=reference["sha256"], npm=len(locked), total=len(web),
                  optional=sum(v[0] in comparison.OPTIONAL for v in web.values()), links=len(bins),
                  pending=len(selected), web_tree_sha256=digest(layout.encode(web)))
    return counts, web


def origins(intake, legacy, rows, files):
    for which, pin in (("Next", NEXT_ORIGINS), ("Npm", NPM_ORIGINS)):
        artifact = pinned(legacy / "sources" / f"Autograde-{which}-Origins.zip", pin)
        with ZipFile(BytesIO(artifact)) as archive:
            data = json.loads(archive.read("origins.json"))
            embedded = which == "Next"
            for row in rows:
                name = row["name"]
                if not row["issues"] or (row["group"] == "npm-nested") != embedded or name.startswith("undici/"):
                    continue
                if embedded:
                    item = data["records"][name]
                    row["sources"] = item["sources"]
                    # The inventory has the split declaration and CC0 reference for
                    # string-hash. Never substitute the absent legacy member.
                    if name in {"string-hash", "unistore"}:
                        continue
                    expected = item["files"]
                else:
                    item = data["packages"][name]
                    require(item["sha256"] == row["evidence"] and item["integrity"] == row["integrity"],
                            f"npm 출처 파일을 확인하세요. {name}")
                    row["sources"] = [data["catalog"]["linux-x64"][key] for key in item["sources"]]
                    expected = [key + ".txt" for key in item["sources"]]
                    for key, source, member in zip(item["sources"], row["sources"], expected, strict=True):
                        require(data["catalog"]["mac"][key] == source
                                and source["sha256"] == digest(archive.read(member)),
                                f"기종별 보충 원문이 다릅니다. {name}")
                actual = {digest(archive.read(key)) for key in expected}
                require(actual == {Path(k).stem for k in row["notices"]}, f"보충 원문을 확인하세요. {name}")
    for name, pin in NATIVE.items():
        key = "node/" + name + ".json"
        files[key] = pinned(intake / "근거검토" / key, pin)
        native = json.loads(files[key])
        row = next(r for r in rows if r["evidence"] == native["evidence"])
        require(row["name"] == native["name"] and row["targets"] == native["targets"]
                and native["review_required"] is True, "기종별 대상이 다릅니다.")
        source = "node/" + ("versions.properties.txt" if name.startswith("sharp-") else "Cargo.lock.txt")
        files[source] = pinned(intake / "근거검토" / source, native["source_sha256"])
        row["native"] = {k: native[k] for k in ("native", "native_sha256", "manifest_sha256", "summary", "remaining")}
        row["native"]["files"] = [key, source]


def evidence(intake, legacy, fontkit, historical, rows, files):
    """Read authenticated reference texts only, never previous dispositions."""
    attachments, refs = support.collect(legacy, historical)
    files.update(refs)
    origins(intake, legacy, rows, files)
    by_id = {r["evidence"]: r for r in rows if r["issues"]}
    for item in attachments:
        row = by_id[item["evidence"]]
        require(not row["notices"] and row["name"] == item["name"], "원문 미확인 대상이 다릅니다.")
        row["lineage"] = item
    f = json.loads(pinned(fontkit / "provenance.json", FONT_MAP))
    require(f["release_notice_confirmed"] is False and f["original_notice_in_package"] is False
            and f["comparison"]["notice_sha256"] == font.NOTICE, "fontkit 후속 원문 기록을 확인하세요.")
    files["fontkit/provenance.json"] = encode(f)
    files["fontkit/LICENSE-later.txt"] = pinned(fontkit / "LICENSE-later.txt", font.NOTICE)
    by_id[f["evidence"]]["lineage"]["files"].extend(["fontkit/provenance.json", "fontkit/LICENSE-later.txt"])
    files["web/fetch.json"] = pinned(intake / "근거검토/web/fetch.json", FETCH)
    b = historical["babel"]
    files["babel/babel-inputs.json"] = pinned(intake / "검토/babel/babel-inputs.json", b["review_sha256"], 2 << 20)
    bundle = json.loads(files["babel/babel-inputs.json"])
    require(bundle["outputs"] == b["outputs"] and len(bundle["packages"]) == 129,
            "Babel 입력 구성 자료를 확인하세요.")
    for item in bundle["packages"]:
        pin = item["notice"]["sha256"]
        key = "babel/" + pin + ".txt"
        files[key] = pinned(intake / "검토" / key, pin)
    for row in rows:
        if row["name"] == "babel-packages":
            row["evidence_file"] = "babel/babel-inputs.json"
        elif row["name"] == "undici/lib/web/fetch":
            row["evidence_file"] = "web/fetch.json"
        for source in row["notice_sources"]:
            key = source["file"]
            files[key] = pinned(intake / "검토" / key, Path(key).stem)


def verify_lineage(tree, files):
    for name in ("client-only", "server-only", "unistore", "@next/font"):
        key = "font-build" if name == "@next/font" else name
        record = json.loads(files[f"web/{key}.json"])
        require(subtree(tree, "next/dist/compiled/" + name) == record["compiled_files"],
                f"Next.js에 포함된 파일이 검토 근거와 다릅니다. {name}")
        if name == "client-only":
            require(subtree(tree, name) == record["compiled_files"], "client-only의 두 사본을 확인하세요.")
    font_record = json.loads(files["fontkit/provenance.json"])
    require(font_record["compiled_sha256"] == tree["next/dist/compiled/@next/font/dist/fontkit/index.js"][2],
            "fontkit의 검토 번들이 다릅니다.")
    require(subtree(tree, "next/dist/compiled/babel-packages") ==
            json.loads(files["babel/babel-inputs.json"])["outputs"], "Babel 번들을 확인하세요.")
    fetch = json.loads(files["web/fetch.json"])
    require(subtree(tree, "undici/lib/web/fetch") == {**fetch["code_files"], "LICENSE": fetch["notice_sha256"]},
            "undici의 fetch 파일을 확인하세요.")


def collect(operations, offline, intake, legacy, fontkit):
    tool = pinned(operations / "Autograde-Compare.pyz", ops.RECEIPT_TOOL, 2 << 20)
    index = json.loads(pinned(operations / "review-targets.json", ops.RECEIPT_INDEX))
    require(index["kits"] == ops.receipt.SERVERS and index["release"] == RELEASE,
            "두 서버 설치 원본을 확인하세요.")
    historical = json.loads(pinned(intake / "검토/report.json", support.DELIVERY_REPORT_SHA256))
    rows = [dict(row, review_required=bool(row["issues"])) for row in historical["components"]
            if row["group"] in GROUPS]
    pending = {r["evidence"]: r for r in index["components"] if r["group"] in GROUPS}
    issues = [r for r in rows if r["issues"]]
    require(len(rows) == 220 and len(issues) == len(pending) == 25 and
            sum(not r["notices"] for r in rows) == 5, "웹 검토 범위가 다릅니다.")
    for row in issues:
        current = pending.get(row["evidence"])
        require(current and current["status"] == "pending" and current["review_required"] is True
                and all(row[k] == current[k] for k in ("name", "group", "origin", "version", "targets", "issues")),
                "웹 검토 대상과 설치판이 다릅니다.")
    files, scopes = {}, {}
    evidence(intake, legacy, fontkit, historical, rows, files)
    for edition, pin in ops.receipt.SERVERS.items():
        archive = pinned(operations / "server" / (edition + ".tar.gz"), pin, 16 << 20)
        locks = layout.opening._locks(archive, edition)
        _, _, vendor = layout.source_files(archive)
        for target in ("macos-arm64", "ubuntu-amd64"):
            scope = edition + "/" + target
            scopes[scope], tree = install_scope(pin, locks, vendor, tool, offline, historical["transfers"][scope],
                                               rows, scope)
            verify_lineage(tree, files)
    require(all("entry_sha256" in row for row in rows), "설치 범위에 연결되지 않은 웹 항목이 있습니다.")
    summary = dict(packages=sum(r["group"] == "npm" for r in rows), embedded=sum(r["group"] == "npm-nested" for r in rows),
                   pending=len(pending), missing_text=sum(not r["notices"] for r in rows),
                   notice_files=sum(k.startswith("notices/") for k in files), babel_inputs=129)
    report = dict(schema="autograde.web-notices.v1", release=RELEASE, source_inventory=support.DELIVERY_REPORT_SHA256,
                  comparison_tool=ops.RECEIPT_TOOL, review_targets=ops.RECEIPT_INDEX, scopes=scopes,
                  next_origins=NEXT_ORIGINS, npm_origins=NPM_ORIGINS,
                  production_approved=False, signed=False, license_review_complete=False, full_sbom=False,
                  summary=summary, components=rows)
    return report, files


def valid_key(key):
    return (key.startswith(("notices/", "babel/", "fontkit/", "web/", "node/"))
            and ".." not in key and all(c.isascii() and (c.isalnum() or c in "./_-") for c in key))


def entry(row, files):
    def link(key, label):
        require(key in files and valid_key(key), "근거 파일 연결을 확인하세요.")
        return f'<a href="{key}">{escape(label)}</a>'

    name = escape(row["name"])
    version = escape(row.get("effective_version") or row["version"] or "버전 미상")
    tag = "npm" if row["group"] == "npm" else "내장"
    scope = " · ".join(escape(k) for k in row["targets"])
    extra = []
    if row.get("effective_version"):
        extra.append("공급 원본 7.3.2에서 설치본 7.8.6으로 교체했습니다. 설치 파일의 지문을 별도로 기록했습니다.")
    if row["optional"]:
        extra.append("선택 의존성입니다. 실제 설치 환경에 없을 수 있습니다.")
    if row["name"] == "@next/font":
        extra.append("fontkit의 후속 LICENSE는 참고 자료입니다. 2.0.2의 고지로 확인되지 않았습니다.")
    if row["name"] == "unistore":
        extra.append("3.0.3의 고지는 과거 참고 자료입니다. 3.4.1에 적용된다고 볼 수 없습니다.")
    links = []
    for key in ("lineage", "native"):
        if key in row:
            evidence = row[key]
            extra.extend((evidence["summary"], evidence["remaining"]))
            links.extend(link(k, "참고 · " + Path(k).name) for k in evidence["files"])
    if "evidence_file" in row:
        links.append(link(row["evidence_file"], "출처 및 구성 내역"))
    for s in row["notice_sources"]:
        prefix = "동봉" if s["kind"] == "package" else "보충"
        links.append(link(s["file"], prefix + " · " + s["origin"]))
    details = "".join(f"<p>{escape(x)}</p>" for x in [row["note"], *extra, *row["issues"]] if x)
    summary = f'<summary><b>{name}</b> <small>{version} · {tag}</small></summary>'
    return (f'<details>{summary}<p>{escape(row["declared"] or "선언 미확인")} · {scope}</p>'
            f'<code>{escape(row["entry"])}</code>{details}<div>{"".join(links)}</div>'
            f'<p>설치 파일 SHA-256</p><code>{escape(row["entry_sha256"])}</code></details>')


def render(report, files):
    groups = [("missing", "원문 추가 확인"), ("review", "적용 범위와 구성 검토"), ("other", "그 밖의 고지")]
    rows = {key: [] for key, _ in groups}
    for row in sorted(report["components"], key=lambda i: i["name"].casefold()):
        section = "missing" if not row["notices"] else "review" if row["review_required"] else "other"
        rows[section].append(entry(row, files))
    nav = "".join(f'<a href="#{key}">{label} {len(rows[key])}</a>' for key, label in groups)
    panels = "".join(f'<section id="{key}"><h2>{label} · {len(rows[key])}</h2>'
                     + "".join(rows[key]) + '<a href="#top">처음으로</a></section>' for key, label in groups)
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>웹 서버 구성과 고지 검토 · Autograde</title>
<style>
*{{box-sizing:border-box}}body{{margin:auto;padding:24px;max-width:920px;color:#142739;background:#f5f7fa;font:16px/1.6 system-ui;overflow-wrap:anywhere}}
h1{{font-size:clamp(1.55rem,4vw,2rem);margin:.35rem 0}}h2{{font-size:1.26rem;margin:2rem 0 .8rem}}
header,details{{background:white;border-radius:10px;border:1px solid #d7e0e8}}header{{padding:20px}}
summary{{padding:14px;cursor:pointer}}small,code{{color:#465a6e}}code{{display:block;margin:10px 0}}
details{{margin:6px 0}}details[open]{{padding:0 14px 14px}}details[open] summary{{padding-left:0;color:#064c88}}
a{{display:inline-block;max-width:100%;margin:4px 6px 4px 0;padding:8px 10px;border-radius:6px;background:#e9f1fc;color:#064b8c;text-underline-offset:3px}}
a:focus-visible,summary:focus-visible{{outline:3px solid #13518a}}#missing h2{{color:#963b0a}}
@media(max-width:480px){{body{{padding:12px}}small{{display:block}}}}
</style><main id="top"><header><b>Autograde · {escape(report['release'])} · 표준판 / Google 연동판</b>
<h1>웹 서버 구성과 고지 검토</h1>
<p>macOS arm64와 Ubuntu amd64의 설치 자료를 대조했습니다.
npm {report['summary']['packages']}개와 내장 항목 {report['summary']['embedded']}개 중
{report['summary']['pending']}개는 배포 전에 검토가 필요합니다. 원문 확인 대상도 이 수에 포함됩니다.</p>
<nav>{nav}</nav>
<p>항목을 펼쳐 동봉 자료와 보충 자료를 구분해 확인하세요. 예전 검토 자료는 해당 파일의 지문을 대조한 뒤 연결했습니다.
외부에서 가져온 원문이 해당 버전에 적용되는지는 별도 확인이 필요합니다.</p>
<p>설치 자료 기준의 검토 목록입니다. 전체 구성 명세나 판매 승인으로 사용할 수 없습니다.</p>
<a href="report.json">원본 출처와 대조 기록</a><a href="SHA256SUMS">파일별 SHA-256</a></header>
{panels}</main></html>""".encode()


def package(report, files):
    require(report["license_review_complete"] is False and report["production_approved"] is False
            and report["signed"] is False, "승인 상태를 바꿀 수 없습니다.")
    for key in files:
        require(valid_key(key), "잘못된 검토 자료 경로입니다.")
    payload = dict(files)
    payload["report.json"] = encode(report)
    payload["START.html"] = render(report, files)
    payload["SHA256SUMS"] = "".join(f"{digest(data)}  {key}\n" for key, data in sorted(payload.items())).encode()
    return _pack(payload)


def build(operations, offline, intake, legacy, fontkit, output, check=False):
    report, files = collect(operations, offline, intake, legacy, fontkit)
    data = package(report, files)
    out = output.absolute()
    require(out.suffix == ".zip" and out.parent.resolve(strict=True) == out.parent, "저장 위치를 확인하세요.")
    if check:
        require(local(out, 8 << 20) == data, "검토본이 원본에서 다시 생성한 내용과 다릅니다.")
    else:
        with os.fdopen(
            os.open(out, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600), "wb"
        ) as stream:
            stream.write(data)
    return dict(sha256=digest(data), bytes=len(data), files=len(files) + 3, **report["summary"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("operations", "offline", "intake", "legacy", "fontkit", "output"):
        parser.add_argument("--" + name, required=True, type=Path)
    parser.add_argument("--check", action="store_true", help="기존 결과와 비교만 수행")
    result = build(**vars(parser.parse_args()))
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
