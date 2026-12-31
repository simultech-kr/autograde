"""Offline source and notice links for the 25 R10.49.32 web review targets.

Read frozen ZIPs as data only. Verify the two locks and all four transfer
sets against the current installation reference. Earlier notices stay
separate from declarations, historical texts and repository references.
"""
from __future__ import annotations

import base64
from collections import Counter
from hashlib import sha512
from html import escape
from io import BytesIO
import json
from os.path import abspath
from pathlib import Path
import re
import tarfile
from zipfile import ZipFile

from scripts import institution_node_lineage as node, prepare_offline_classroom as offline
from scripts.build_coaching_classroom import COMPARISON, receiving
from scripts.institution_inventory import encode
from scripts.institution_packages import digest
from scripts.mac_trial_versions import REBUILT, REBUILT_PIN, GRAPH, GRAPH_PIN

TARGETS = COMPARISON["review-targets.json"]
COMPARE = COMPARISON["Autograde-Compare.pyz"]
UPDATE = receiving.COACHING_PIN[1]
PREVIOUS = "2844911c92c7be352d466fd4c52c92d10fd8225dc4540af0c7a9bc7cac15eef6"
CRATES = "332f79488f770f30f34c3a2dd6c5b754a55276445687219040431a1effb175e6"
RUST = "f95150e37e7aab2ac65752e24b64265da1fa13030aa3978e4fd4b8af725b41d4"
BUILDS = {REBUILT.name: REBUILT_PIN, GRAPH.name: GRAPH_PIN}
GROUPS = {"npm", "npm-nested"}


def _require(condition, context):
    if not condition:
        raise ValueError(f"웹 검토 근거가 다릅니다. {context}")


def _read(path, pin, limit=2 << 20):
    try:
        data = offline.local(Path(abspath(path)), limit)
    except (OSError, offline.Stop) as exc:
        raise ValueError(f"웹 검토 원본을 확인하세요. {path.name}") from exc
    _require(digest(data) == pin, path.name)
    return data


def _lock(update, reference, edition, kit):
    raw = update.read(f"server/{edition}.tar.gz")
    _require(digest(raw) == kit, edition)
    with tarfile.open(fileobj=BytesIO(raw), mode="r:gz") as archive:
        data = archive.extractfile("Autograde-Institution-Python/source/web/package-lock.json").read()
    source = json.loads(reference.read(edition + ".json"))
    _require(source["web/package-lock.json"] == ["source", len(data), digest(data)], edition)
    return json.loads(data)["packages"], digest(data)


def _inspect(tgz, package, roots):
    """Keep only selected files' fingerprints, never the native binaries."""
    files, markers = {}, []
    with tarfile.open(fileobj=BytesIO(tgz), mode="r|gz") as bundle:
        for member in bundle:
            if not member.isfile() or not member.name.startswith("package/"):
                continue
            name = package + "/" + member.name.removeprefix("package/")
            if not name.startswith(roots):
                continue
            body = bundle.extractfile(member).read()
            _require(name not in files, name)
            files[name] = digest(body)
            if name.endswith(".node") and package.startswith("@next/swc-"):
                paths = node.CRATES.findall(body)
                _require(len(paths) == body.count(b"registry/src/"), name)
                markers = sorted({p.decode("ascii") for p in paths})
            if name.endswith("/punycode/punycode.js"):
                _require(b'const v={version:"2.1.0",ucs2:' in body, name)
    return files, markers


def _check_package(raw, record, locked, manifest_pin):
    h = sha512(raw)
    sri = "sha512-" + base64.b64encode(h.digest()).decode()
    _require(digest(raw) == record["evidence"] and locked["version"] == record["version"]
             and locked["resolved"] == record["source_url"] and manifest_pin == "sha512:" + h.hexdigest()
             and sri == locked["integrity"] == record["integrity"], record["name"])


def _scope(scope, kit, reference, deps, rows, packages, lock, cache):
    spec = json.loads(reference.read(scope + ".json"))
    _require(spec["scope"] == scope and spec["kit"] == kit and spec["report_sha256"] == TARGETS, scope)
    web = json.loads(reference.read(scope.split("/")[1] + ".json"))
    selected = [r for r in rows if scope in r["targets"]]
    expected = {(r["group"], r["name"], r["evidence"], r["entry"], r["entry_sha256"]) for r in selected}
    actual = [(r["group"], r["name"], r["evidence"], r["entry"], r["sha256"])
              for r in spec["review"] if r["group"] in GROUPS]
    _require(len(actual) == len(expected) == 23 and set(actual) == expected, scope)
    roots = {}
    for row in selected:
        package = row["name"] if row["group"] == "npm" else row["entry"].split("/")[0]
        roots.setdefault(package, []).append(row["entry"].rsplit("/", 1)[0] + "/")
    with ZipFile(BytesIO(_read(deps / (scope + ".zip"), spec["transfer"], 112 << 20))) as archive:
        manifest = json.loads(archive.read("dependencies.json"))
        for name, folders in roots.items():
            record = packages[name]
            source = lock["node_modules/" + name]
            key = f"npm/{name}/" + source["resolved"].split("/")[-1]
            raw = archive.read(key)
            _check_package(raw, record, source, manifest["files"][key])
            # Identical tarballs on multiple targets only need to be inflated once.
            if name not in cache:
                cache[name] = _inspect(raw, name, tuple(folders))
            tree, _ = cache[name]
            _require(tree and tree == {k: v[2] for k, v in web.items()
                                       if v[0] == name and k.startswith(tuple(folders))}, name)
    return dict(kit_sha256=kit, transfer_sha256=spec["transfer"], review_items=len(selected),
                packages=sorted(roots))


def _crates(output, files, by_platform):
    """Bind source texts to exact binary path, Cargo.lock version and checksum."""
    original = output / "Autograde-Python-R10.49.17-review-v2/evidence/crates"
    extra = output / "Autograde-Python-R10.49.17-supplement/rust"
    files["rust/index.json"] = _read(original / "index.json", CRATES)
    files["rust/review.json"] = _read(extra / "review.json", RUST)
    previous = json.loads(files["rust/index.json"])
    supplement = json.loads(files["rust/review.json"])
    missing = supplement["rows"]
    _require(supplement["receipt_sha256"] == CRATES and
             set(missing) == {k for k, row in previous.items() if not row["files"]}, "Rust 원문")
    cargo = node._crate_records(files["node/Cargo.lock.txt"])
    candidates = set().union(*by_platform.values())
    _require(candidates == set(previous), "SWC 내장 경로")
    counts = Counter()
    for key, item in previous.items():
        _require(all(item[k] == cargo[key][k] for k in ("name", "version", "checksum")), key)
        for path in item["files"] + item["references"]:
            files["rust/" + path] = _read(original / path, Path(path).stem)
        if key in missing:
            other = missing[key]
            _require(other["crate_sha256"] == item["checksum"], key)
            for path in other["references"].values():
                if "rust/" + path not in files:
                    files["rust/" + path] = _read(extra / path, Path(path).stem)
            counts[other["kind"]] += 1
        else:
            counts["package"] += 1
    files["rust/START.html"] = _rust_page(previous, missing, by_platform)
    return dict(counts=counts, candidates=len(candidates), by_platform={k: len(v) for k, v in by_platform.items()},
                unresolved=sorted(k for k, v in missing.items() if v["kind"] == "unresolved"),
                receipt_sha256=CRATES, supplement_sha256=RUST,
                scope="두 SWC 바이너리의 경로에서 찾은 후보입니다. 실제 링크된 전체 코드와 빌드 이력은 미확인입니다.")


def _describe(row, tree, files):
    name = row["name"]
    if "lineage" in row:
        info = row["lineage"]
        proof = json.loads(files[info["files"][0]])
        _require(tree == proof["compiled_files"], name)
        return info["summary"], info["remaining"]
    if "native" in row:
        native = row["native"]
        _require(tree[native["native"]] == native["native_sha256"], name)
        if name.startswith("@next/swc-"):
            return (native["summary"] + " 두 기종의 후보 265건 중 195건에 패키지 자체 고지를 연결했습니다.",
                    "별도 원문이 없는 70건 중 버전 차이 11건과 원문 미확인 2건을 먼저 확인하세요. "
                    "실제 빌드에 포함된 코드와 소스 제공 범위도 확인하세요.")
        return (native["summary"] + " libnsgif 소스 비교 기록을 첨부했습니다.", native["remaining"])
    if name == "babel-packages":
        proof = json.loads(files["babel/babel-inputs.json"])
        paths = {"babel/" + p["notice"]["sha256"] + ".txt" for p in proof["packages"]}
        _require(tree == proof["outputs"] and len(proof["packages"]) == 129
                 and len(paths) == 27 and paths <= files.keys(), name)
        return ("두 파일이 재현 기록과 일치합니다. 빌드 입력 129개와 고지 원문 27개를 연결했습니다.",
                "번들의 독립 버전은 미확인입니다. 외부 참조 14개와 고지 적용 범위를 확인하세요.")
    if name == "undici/lib/web/fetch":
        proof = json.loads(files["web/fetch.json"])
        _require(tree == {**proof["code_files"], "LICENSE": proof["notice_sha256"]}, name)
        return proof["summary"], proof["remaining"]
    if name == "undici/lib/milo":
        proof = row["comparison"]["digests"]
        _require(tree == {"LICENSE.md": proof["LICENSE.md"], **{
            v + ".js": proof[f"src/{v}/index.js"] for v in ("simd", "no-simd")}}, name)
        return ("Milo 0.9.0 대조 기록과 JavaScript 두 파일 및 고지문이 일치합니다.",
                "undici와 별도로 Milo 고지문을 유지하고 배포본에 포함되는지 확인하세요.")
    if name == "@next/env":
        return ("설치 명세의 MIT 선언과 Next.js 16.4.6 저장소의 고지문을 연결했습니다.",
                "@next/env 빌드에 포함된 코드에 이 고지가 적용되는지 확인하세요.")
    if name == "saxes":
        return ("잠금 파일의 개발 의존성 saxes 6.0.0에 해당 저장소의 AUTHORS와 LICENSE를 연결했습니다.",
                "개발 도구를 포함한 전달본에 저작자 목록과 고지문을 함께 제공할지 확인하세요.")
    if name == "punycode":
        return ("2.1.1 입력의 재현 결과와 일치합니다. 코드 안의 버전 표시는 2.1.0입니다.",
                "두 버전 표기의 차이와 2.1.1 원문의 적용 범위를 확인하세요.")
    return row["note"], row["issues"][0]


def collect(classroom: Path, previous: Path, deps: Path) -> dict[str, bytes]:
    """Return relative paths for the web evidence directory. No writes or network."""
    manifest = _read(classroom / "review-targets.json", TARGETS)
    review = json.loads(manifest)
    targets = [x for x in review["components"] if x["group"] in GROUPS]
    sums = _read(previous / "SHA256SUMS", PREVIOUS).decode().splitlines()
    pins = {line[66:]: line[:64] for line in sums}
    key = "server/supplements/web-notices.zip"
    files = {}
    with ZipFile(BytesIO(_read(previous / key, pins[key]))) as archive:
        history = json.loads(archive.read("report.json"))
        packages = {x["name"]: x for x in history["components"] if x["group"] == "npm"}
        old = {x["evidence"]: x for x in history["components"] if x["review_required"]}
        _require(len(targets) == len(old) == 25 and set(old) == {t["evidence"] for t in targets}, "대상 수")
        rows = []
        for target in targets:
            candidate = old[target["evidence"]]
            _require(all(candidate[k] == v for k, v in target.items() if k != "status"), target["name"])
            row = dict(candidate, status="pending", attachments=[])
            for group in ("native", "lineage"):
                row["attachments"].extend(row.get(group, {}).get("files", []))
            if "evidence_file" in row:
                row["attachments"].append(row["evidence_file"])
            if row["name"] == "babel-packages":
                row["attachments"].extend(k for k in archive.namelist() if k.startswith("babel/") and k.endswith(".txt"))
            for path in row["attachments"] + row["notices"]:
                files[path] = archive.read(path)
                if re.fullmatch("[a-f0-9]{64}", Path(path).stem):
                    _require(digest(files[path]) == Path(path).stem, path)
            rows.append(row)

    scopes, cache = {}, {}
    with (ZipFile(BytesIO(_read(classroom / "Autograde-Compare.pyz", COMPARE))) as reference,
          ZipFile(BytesIO(_read(classroom / "Autograde-Python-Update-R10.49.32.zip", UPDATE, 24 << 20))) as update):
        _require(reference.read("review-targets.json") == manifest, "대조 도구")
        for edition, kit in review["kits"].items():
            lock, pin = _lock(update, reference, edition, kit)
            for platform in ("macos-arm64", "ubuntu-amd64"):
                scope = f"{edition}/{platform}"
                details = _scope(scope, kit, reference, deps, rows, packages, lock, cache)
                scopes[scope] = dict(details, package_lock_sha256=pin)

    rebuilt = {}
    names = {r["name"] for r in rows}
    for path, pin in BUILDS.items():
        data = json.loads(_read(Path(__file__).with_name(path), pin))
        for name, build in data["modules"].items():
            if name not in names:
                continue
            rebuilt[name] = dict(build, receipt=path, package=data["packages"][build["spec"]])
    platforms = {}
    for row in rows:
        name = row["name"]
        package = name if row["group"] == "npm" else row["entry"].split("/")[0]
        parent = packages[package]
        _require(parent["evidence"] == row.get("parent_sha256", row["evidence"]), name)
        tree, markers = cache[package]
        _require(tree[row["entry"]] == row["entry_sha256"], name)
        root = row["entry"].rsplit("/", 1)[0] + "/"
        subset = {p[len(root):]: h for p, h in tree.items() if p.startswith(root)}
        row.update(installed_files=subset, npm_package=package, npm_version=parent["version"],
                   npm_url=parent["source_url"], npm_sha256=parent["evidence"], npm_integrity=parent["integrity"])
        if name in rebuilt:
            proof = rebuilt[name]
            _require(proof["files"] == subset and proof["package"]["name"] == name
                     and proof["package"]["version"] == row["version"], name)
            row["reproduction"] = proof
        if name.startswith("@next/swc-"):
            info = json.loads(files[row["native"]["files"][0]])
            _require(markers == info["crates"], name)
            platforms[info["platform"]] = markers
            row["attachments"].extend(["rust/START.html", "rust/index.json", "rust/review.json"])
        note = {"@next/font": "font", "unistore": "unistore"}.get(name)
        if name.startswith("@img/sharp-libvips-"):
            note = "libnsgif"
        if note:
            path = f"web/{note}.json"
            files["previous/" + path] = _read(previous / path, pins[path])
            row["attachments"].append("previous/" + path)
        row["page"] = "START.html#web-" + row["evidence"][:12]
        row["finding"], row["remaining"] = _describe(row, subset, files)
        # The combined review links the detail page and one primary record.
        # The web page keeps all supporting texts available by name.
        row["supporting_files"] = row["attachments"]
        row["attachments"] = ["rust/START.html"] if markers else row["supporting_files"][:1]
    rust = _crates(previous.parent, files, platforms)
    index = dict(schema="autograde.coaching-web-sources.v1", release=review["release"], items=rows,
                 review_sha256=TARGETS, comparison_sha256=COMPARE, update_sha256=UPDATE, scopes=scopes,
                 distribution_review_sha256sums=PREVIOUS, web_notices_sha256=pins[key], build_receipts=BUILDS,
                 rust=rust, missing_text=sum(not r["notices"] for r in rows),
                 missing_version=sum(not r["version"] for r in rows),
                 scope="설치 입력과 대조 도구의 기준 파일을 확인했습니다. 실제 서버와 생성된 빌드 결과는 조사하지 않았습니다.",
                 full_sbom=False, redistribution_approved=False, signed=False,
                 license_review_complete=False, production_approved=False)
    files["index.json"] = encode(index)
    files["START.html"] = _web_page(rows, json.loads(files["babel/babel-inputs.json"])["packages"])
    return files


def _page(title, body):
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>{title} · Autograde</title>
<style>body{{max-width:58rem;margin:auto;padding:2rem 5vw;color:#173541;background:#f4f7fa;
font:1rem/1.65 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere}}
h1,h2{{line-height:1.35}}h2{{font-size:1.3rem;margin-top:0}}
article,section{{background:white;border:1px solid #d6e3e7;border-radius:.7rem;padding:1.4rem;margin:1.4rem 0}}
article:target{{border-color:#007975}}aside{{background:#fff7e5;border-left:4px solid #b5701c;padding:.7rem 1rem}}
a{{color:#055b91;text-underline-offset:.2em;margin-right:.6rem}}li{{margin:.7rem 0}}</style>
<main>Autograde · R10.49.32<h1>{title}</h1>{body}</main></html>""".encode()


def _link(path, label):
    return f'<a href="{escape(path)}">{escape(label)}</a>'


def _web_page(rows, babel):
    cards = []
    for row in sorted(rows, key=lambda r: bool(r["notices"])):
        links = {}
        for source in row["notice_sources"]:
            links.setdefault(source["file"], source["origin"])
        notices = " ".join(_link(p, label) for p, label in links.items())
        attachments = " ".join(_link(p, "Rust 구성별 고지" if p == "rust/START.html" else Path(p).name)
                               for p in row["supporting_files"] if not p.startswith("babel/") or p.endswith(".json"))
        if row["name"] == "babel-packages":
            names = [_link("babel/" + pkg["notice"]["sha256"] + ".txt", pkg["name"] + " " + pkg["version"])
                     for pkg in babel]
            attachments += ("<details><summary>빌드 입력별 고지 원문 129건</summary><ol>"
                            + "".join(f"<li>{label}</li>" for label in names) + "</ol></details>")
        host = "npm" if row["group"] == "npm" else row["npm_package"] + " 내장"
        cards.append(f"""<article id="{row['page'].split('#')[1]}">
<h2>{escape(row['name'])} {escape(row['version'] or '독립 버전 미확인')} · {escape(host)}</h2>
<p>{escape(row['finding'])}</p><aside><strong>남은 검토</strong><br>{escape(row['remaining'])}</aside>
<p>{notices or '해당 버전의 고지 전문 미확인'}</p>{attachments}</article>""")
    return _page("웹 설치 파일과 고지 원문", """<p>표준판과 Google 선택판의 Mac·Ubuntu 설치 입력을 대조했습니다.
25건 모두 검토 중입니다. 고지 전문이 없는 다섯 건을 앞에 배치했습니다.
저장소 참조와 다른 버전의 고지는 적용 범위를 별도로 확인하세요.</p>
<a href="index.json">설치 경로와 지문</a><a href="rust/START.html">SWC의 Rust 구성 후보</a>""" + "".join(cards))


def _rust_page(previous, missing, by_platform):
    labels = {"unresolved": "원문 미확인", "workspace-version-differs": "워크스페이스와 버전 불일치",
              "workspace": "워크스페이스 선언과 버전 일치", "existing-repository": "저장소 참조",
              "package": "패키지에 포함된 원문"}
    sections = []
    for kind, label in labels.items():
        rows = []
        for key, item in sorted(previous.items()):
            other = missing.get(key, {})
            if other.get("kind", "package") != kind:
                continue
            platforms = [label for os, label in (("macos-arm64", "Mac"), ("ubuntu-amd64", "Ubuntu"))
                         if key in by_platform[os]]
            docs = item["origins"] if kind == "package" else other["references"]
            links = " ".join(_link(path, Path(origin).name) for origin, path in docs.items())
            rows.append(f'<li>{escape(key)} · {" / ".join(platforms)} · {escape(item["license"])} {links}</li>')
        sections.append(f"<section><h2>{label} · {len(rows)}건</h2><ul>{''.join(rows)}</ul></section>")
    return _page("SWC의 Rust 구성 후보와 고지", """<p>Mac 256건과 Ubuntu 262건의 경로를 Cargo.lock과 대조했습니다.
중복을 제외한 265건은 두 SWC 검토 건의 하위 후보입니다. 실제 빌드에 포함된 범위는 별도로 확인하세요.</p>
<p>패키지 원문이 없는 70건의 저장소 참조는 R10.49.17 대조 자료입니다. React 11건은 패키지 버전과
비교한 워크스페이스 버전이 다릅니다. 원문 미확인 두 건에 다른 고지를 대신 적용하지 않았습니다.</p>
<a href="../START.html">웹 검토 목록</a><a href="index.json">패키지 출처</a>
<a href="review.json">저장소 대조 근거</a>""" + "".join(sections))
