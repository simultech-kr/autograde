"""Offline evidence for actual npm, bundled, native and first-party inputs of a reviewed release."""
import argparse
from io import BytesIO
import json
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from scripts.portal_provenance import scope, swc_inputs
from scripts.portal_provenance.swc_inputs import digest, members, read_file, require

RELEASE = "R10.49.56"
INDEX = "f73c00db5e9d3050015f9b8b64c4603cb63b3a8f029b69f02c537689d283c588"
CRATES = re.compile(rb"registry/src/index\.crates\.io-[0-9a-f]+/([a-zA-Z0-9_.+-]+)/")
ROOT = "Autograde-Institution-Python/source/"
SEMVER = "scripts/deploy/web_vendor/semver/"
WHEEL = "release/school_autograde-0.1.0-py3-none-any.whl"


def match_notice(text, wanted):
    needle = wanted.strip()
    require(len(needle) >= 100, "Empty or truncated reference notice")
    matches = list(re.finditer(re.escape(needle), text))
    require(matches, "Reference text absent from notices")
    return {"sha256": digest(wanted), "matched_bytes": len(needle),
            "lines": [1 + text.count(b"\n", 0, m.start()) for m in matches]}


def implementation(case, body, upstream, rust):
    """Check all recorded runtime files, not just the package.json that identifies the case."""
    raw_pin = case["archive_sha256"]
    require(digest(body) == raw_pin, "Unexpected npm package")
    if case["archive_scope"] == "package":
        prefix = "package/"
        require(raw_pin == case["sha256"], "Package basis differs")
    else:
        prefix = case["basis"]["path"].rsplit("/", 1)[0] + "/"
    group = members(body, prefix, lambda p: True)
    actual = {n: digest(raw) for n, raw in sorted(group.items())}
    if case["archive_scope"] == "container":
        require(actual[case["basis"]["path"].split("/")[-1]] == case["sha256"], "Inner member mismatch")
    candidates = [a for a in upstream if a["name"] == case["title"] and a["npm_sha256"] == raw_pin]
    if candidates:
        require(len(candidates) == 1 and candidates[0]["installed_files"] == actual, "Web folder differs: " + prefix)
    else:
        require(case["title"] == "@next/swc-linux-arm64-gnu" and len(group) == 3, "Unknown web component")
    result = dict(prefix=prefix, files=actual, prior_match=bool(candidates))
    if case["title"].startswith("@next/swc-"):
        binary, = [b for name, b in group.items() if name.endswith(".node")]
        found = set(k.decode() for k in CRATES.findall(binary))
        require(len(found) in (256, 259, 262), "Unexpected Rust source references")
        result.update(rust_candidates=len(found), revisited=sorted(found & (rust["react"].keys() |
                                                                         rust["source_maps"].keys())))
        require(len(result["revisited"]) == 13, "Missing React or sourcemap paths")
    return result


def non_npm(zip_data, cases, proof):
    recipe = "scripts/deploy/web_vendor/provenance.json"
    pieces = members(zip_data, ROOT, lambda p: p in (WHEEL, recipe) or p.startswith(SEMVER))
    for case in cases:
        if case["archive_scope"] != "server":
            continue
        key = case["basis"]["path"].removeprefix("source/")
        require(digest(pieces[key]) == case["sha256"], key)
        if key == WHEEL:
            with ZipFile(BytesIO(pieces[key])) as whl:
                changed = proof["comparison"]["changed_payload_members"]
                from scripts.portal_followup.first_party import CHANGES
                expected = {f"R10.49.{n}": (edits, sorted(new)) for n, (edits, new) in CHANGES.items()}
                added = proof["comparison"]["added_members"]
                pins = proof["releases"][proof["release"]]["wheel"]["member_sha256"]
                require((set(changed), added) == expected[proof["release"]]
                        and all(digest(whl.read(n)) == pins[n] for n in added)
                        and all(digest(whl.read(n)) == v["sha256"] for n, v in changed.items()),
                        "First-party payloads differ")
        else:
            record = json.loads(pieces[recipe])
            require(key == SEMVER + "index.js" and
                    record["replacement"]["component"] == "semver@" + case["version"] and
                    record["original"]["files_sha256"]["LICENSE"] == digest(pieces[SEMVER + "LICENSE"]) and
                    record["replacement"]["files_sha256"] == {
                        n.removeprefix(SEMVER): digest(b) for n, b in pieces.items() if n.startswith(SEMVER)
                    }, "Semver replacement")
    return {p: digest(data) for p, data in pieces.items()}


def npm_source(package):
    name, member = package["name"], package["member"]
    return dict(name=f'{name} {package["version"]}', sha256=package["sha256"],
                url=f'https://registry.npmjs.org/{name}/-/{member.split("/")[-1]}')


def check_kits(media, src, index, cases, rust):
    version = index["release"]
    def verified(name):
        return read_file(src / name, index["files"][name])
    prior = json.loads(verified("review/prior/reference/web/index.json"))["items"]
    own = json.loads(verified("first-party/changes.json"))
    require(own["release"] == version, "Unexpected first-party report")
    packages = {p["sha256"]: p for p in index["packages"] if p["kind"] == "npm"}
    ref = {path: verified("review/" + path) for c in cases for path in c["notices"]}
    records = {c["id"]: {} for c in cases}
    jobs = {}
    inputs = {}
    for profile in index["profiles"]:
        target, filename = profile["key"], profile["file"]
        folder = "Portal-Update" if target == "update" else "Server"
        raw = read_file(media / f"Autograde-{folder}-{version}" / filename, profile["sha256"], 160 << 20)
        with ZipFile(BytesIO(raw)) as outer:
            if target == "update":
                for edition in ("google", "standard"):
                    program = outer.read("server/" + edition + ".tar.gz")
                    require(digest(program) in inputs and inputs[digest(program)] == edition, "Update payload differs")
                    jobs["update/" + edition] = {"server_sha256": digest(program), "file": filename}
                continue
            notices = outer.read("NOTICES.txt")
            packed = outer.read(filename.replace("Server-" + version, "Compact"))
        with ZipFile(BytesIO(packed)) as z:
            meta = json.loads(z.read("manifest.json"))
            require(meta["release"] == version and meta["edition"] + "/" + meta["target"] == target, target)
            require(notices == z.read("NOTICES.txt"), "Notice differs in compact kit")
            program = z.read("server.tar.gz")
            inputs[digest(program)] = meta["edition"]
            if digest(program) not in jobs:
                jobs[digest(program)] = non_npm(program, cases, own)
            ident = digest(notices)
            jobs[target] = {"file": filename, "notices_sha256": ident, "server_sha256": digest(program)}
            pack = z.read("packages.zip")
        with ZipFile(BytesIO(pack)) as deps:
            verified_inputs = {}
            for case in cases:
                if target not in case["targets"]:
                    continue
                cid = case["id"]
                record = records[cid]
                pin = case["archive_sha256"]
                if case["title"] == "semver":
                    pkg, = [v for v in packages.values() if v["name"] == "semver"]
                    raw_semver = deps.read(pkg["member"])
                    require(digest(raw_semver) == pkg["sha256"], "Standalone semver package differs")
                    library = members(raw_semver, "package/", lambda p: p in {"LICENSE", "package.json"})
                    require(json.loads(library["package.json"])["version"] == case["version"] and
                            jobs[digest(program)][SEMVER + "LICENSE"] == digest(library["LICENSE"]),
                            "Standalone semver version or notice differs")
                    record["standalone"] = npm_source(pkg)
                if pin:
                    pkg = packages[pin]
                    if pin not in verified_inputs:
                        blob = deps.read(pkg["member"])
                        require(digest(blob) == pin, "Mismatch: " + pkg["member"])
                        verified_inputs[pin] = blob
                    if "implementation" not in record:
                        record["implementation"] = implementation(case, verified_inputs[pin], prior, rust)
                        record["package"] = npm_source(pkg)
                references = [ref[p] for p in case["notices"]]
                if case["title"] == "@next/swc-linux-arm64-gnu":
                    references.append(verified("arm-node/swc/notice.txt"))
                record.setdefault("profiles", {})[target] = [match_notice(notices, r) for r in references]
        del verified_inputs, packed, pack, raw
    require(len(inputs) == 2 and len(jobs) == 10, "Missing server targets")
    for c in cases:
        require(set(records[c["id"]]["profiles"]) == set(c["targets"]), "Target scope differs")
    return jobs, records


def brief(case, data, rust):
    count = len(data["profiles"])
    totals = {len(v) for v in data["profiles"].values()}
    require(len(totals) == 1, "Mismatch among installation editions")
    number = totals.pop()
    checks = [f"설치본 {count}종에서 지정 파일과 검토 목록의 SHA-256이 일치합니다."]
    if number:
        checks.append(f"각 설치본의 NOTICES.txt에서 연결된 고지 원문 {number}건을 확인했습니다. 앞뒤 공백만 제외했습니다.")
    else:
        checks.append("이 구성요소에 직접 연결된 고지 원문이 검토 목록에 없습니다.")
    sources = []
    title = case["title"]
    remaining = case["remaining"]
    if "implementation" in data:
        item = data["implementation"]
        size = len(item["files"])
        summary = f"배포 패키지에서 {size}개 파일을 대조했습니다."
        if item["prior_match"]:
            checks.append(f"해당 폴더의 파일 {size}개 모두 선행 검토의 파일 목록과 바이트 단위로 일치합니다.")
        sources.append(data["package"])
        if title.startswith("@next/swc-"):
            selection = set(item["revisited"])
            total = len(selection & rust["react"].keys())
            summary = f"바이너리에 기록된 Rust 경로 {item['rust_candidates']}개 중 React 관련 {total}건의 버전 차이를 대조했습니다."
            checks.append("기록된 커밋의 다음 소스에서 0.1.0 선언과 11개 패키지의 Rust 파일 116개, 원본 명세 11개가 모두 일치합니다.")
            checks.append("Parcel은 코드 6개와 명세가 일치합니다. SWC 소스맵은 9.3.4와 10.0.2의 같은 경로 15개가 모두 다릅니다.")
            remaining = "실제 링크 범위, 배포 절차와 두 소스맵의 정확한 고지 원문을 공급자와 확인하세요. 경로만으로 링크 여부를 판정할 수 없습니다."
            sources += [r for r in rust["source_inputs"] if r["name"] in selection or r["name"] in swc_inputs.SOURCE]
        elif title == "undici/lib/milo":
            summary = "Milo 원문을 npm 내부 파일과 6종의 고지문 양쪽에서 찾았습니다."
            remaining = "제공할 고지의 적용 범위와 설치 후 열람 위치를 확인하세요."
    elif title == "semver":
        summary = "6개 설치본과 갱신본 두 판의 교체 코드와 버전 표기가 일치합니다."
        checks.append("별도 npm 패키지의 7.8.6 버전과 ISC 원문이 교체 기록과 일치합니다. 교체 전후 고지 지문도 같습니다.")
        sources.append(data["standalone"])
        remaining = "교체 범위를 확인하고 실제 배포 시점에 적용한 내역을 보관하세요."
    else:
        own = case["first_party"]
        count = len(own["changed"])
        extra = f', 추가 파일 {len(own["added"])}개' if own["added"] else ""
        summary = f"두 판의 갱신 파일과 6개 설치본에서 자체 wheel과 변경 파일 {count}개{extra}의 지문이 일치합니다."
    return dict(id=case["id"], summary=summary, checks=checks, remaining=remaining, sources=sources, evidence=data)


def report(media, cache, fetch=False, *, number=56):
    spec, index_pin = scope.selected(number)
    src = media / f"Autograde-Sources-{spec.VERSION}"
    index = json.loads(read_file(src / "index.json", index_pin))
    require(index["release"] == spec.VERSION and not index["production_approved"], "Unexpected release")
    cases = [c for c in index["cases"] if (c["group"].startswith("웹") and not c["title"].startswith("@img/"))
             or c["id"] == "component-0261"]
    require(len(cases) == 26, "Web case set changed")
    rust = swc_inputs.review(cache, src, index["files"], fetch)
    jobs, records = check_kits(media, src, index, cases, rust)
    return dict(release=spec.VERSION, index_sha256=index_pin, production_approved=False, license_review_complete=False,
                redistribution_approved=False,
                profiles=jobs, swc=rust, cases=[brief(c, records[c["id"]], rust) for c in cases])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--cache", type=Path, required=True)
    parser.add_argument("--fetch", action="store_true", help="Download pinned comparison sources if missing")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--check", action="store_true")
    scope.option(parser)
    args = parser.parse_args()
    proof = report(args.media, args.cache, args.fetch, number=args.release)
    data = (json.dumps(proof, sort_keys=True, indent=2, ensure_ascii=False) + "\n").encode()
    if args.check:
        read_file(args.output, digest(data))
    else:
        with args.output.open("xb") as file:
            file.write(data)
    print(len(proof["cases"]), "cases", digest(data))


if __name__ == "__main__":
    os.umask(0o077)
    main()
