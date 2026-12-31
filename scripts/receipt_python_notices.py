"""Build the Python-only notice supplement for R10.49.28 from verified local inputs.

Read archives as data, never execute hooks, extracted programs or shell commands.
Run with Python 3.12 at the release desk. Use --inputs to list the three
source downloads and digests. Put those files in a separate --sources folder.
All modes are offline. Directory arguments refer to the extracted packages:

  --operations   R10.49.28.1/operations (server kits and compare references)
  --offline      R10.49.19/operations/offline (four byte-identical wheel carriers)
  --crypto       R10.49.17-review-v2/evidence/crypto (receipt and text by digest)
  --output       new ZIP outside those kits, or existing ZIP with --check

The workflow is pinned at python-cffi/cffi refs/tags/v2.1.1. Its flags are
corroborating evidence. They do not attest how PyPI binaries were built.
"""
from __future__ import annotations

import argparse
from html import escape
from io import BytesIO
import json
from pathlib import Path
import sys
import tarfile
import tomllib
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts import build_school_comparison as school
from scripts import classroom_operations as desk
from scripts import institution_crypto_notices as crypto
from scripts import institution_packages as packages
from scripts import institution_wheel_lineage as lineage
from scripts import prepare_offline_classroom as offline
from scripts import school_comparison as installed
from scripts.build_python_acceptance import _archive
from scripts.institution_inventory import checksums, encode
from scripts.institution_packages import EDITIONS, SYSTEMS, MIB, digest, require

VERSION = "R10.49.28"
COMPARISON = "7317cc4e5669f05492d6fc1c440dcf3c8ece07fb5fbd05e2893ed7f11b6dd04a"
COMMIT = "fd33e7700f0ebafe6f30bd5053f13327221b77a2"
INPUTS = {
    "cffi-2.1.1.tar.gz": ("https://files.pythonhosted.org/packages/9e/ef/"
                          "008a1939e372c06329a3fce4279c02f328488f3526744906eeec3da7ad5f/cffi-2.1.1.tar.gz",
                          "dd31f52ea1086513bb9df30f8fcee9b8918323ae067a3d5b78bc826a000712be"),
    "ci.yaml": (f"https://raw.githubusercontent.com/python-cffi/cffi/{COMMIT}/.github/workflows/ci.yaml",
                "b1910ddbfc69d2fbe41f1493cb564658d0970522bfeb5e6fe93d3288c802736c"),
    "libffi-3.4.6.tar.gz": ("https://codeload.github.com/libffi/libffi/tar.gz/refs/tags/v3.4.6",
                            "9ac790464c1eb2f5ab5809e978a1683e9393131aede72d1b0a0703771d3c6cda"),
}
STATIC = "cffistatic_ffi_call"
HEADERS = (
    "include/ffi.h.in", "include/ffi_cfi.h", "include/ffi_common.h", "include/tramp.h",
    "src/closures.c", "src/debug.c", "src/java_raw_api.c", "src/prep_cif.c", "src/raw_api.c",
    "src/tramp.c", "src/types.c", "src/x86/ffi64.c", "src/x86/ffiw64.c", "src/x86/ffitarget.h",
    "src/x86/unix64.S",
)


def checked(path, pin, limit=MIB):
    data = offline.local(path, limit)
    require(digest(data) == pin, f"{path.name} 원본과 SHA-256을 확인하세요.")
    return data


def _source(data, prefix, paths):
    members = {}
    with tarfile.open(fileobj=BytesIO(data), mode="r:gz") as source:
        for info in source:
            key = info.name.removeprefix(prefix + "/")
            if key not in paths:
                continue
            require(info.name == prefix + "/" + key and key not in members and info.isfile()
                    and not info.issparse() and info.size < MIB, "소스 파일 경로나 내용을 확인하세요.")
            members[key] = source.extractfile(info).read()
    require(set(members) == set(paths), "검토할 소스 파일이 없습니다.")
    return members


def _libffi(data, files):
    raw = _source(data, "libffi-3.4.6", {*HEADERS, "src/dlmalloc.c", "Makefile.am", "configure.host",
                                        "src/x86/win64.S", "LICENSE", "LICENSE-BUILDTOOLS"})
    require(b'ffi64.c unix64.S ffiw64.c win64.S' in raw["configure.host"]
            and all(path.encode() in raw["Makefile.am"] for path in HEADERS if path.endswith(".c")),
            "libffi x86-64 소스 목록을 대조하세요.")
    notices = {name: raw[name] for name in ("LICENSE", "LICENSE-BUILDTOOLS")}
    for name in HEADERS:
        h, end, _ = raw[name].partition(b"*/")
        require(h.startswith(b"/*") and end and b"Permission is hereby granted" in h and b"Copyright" in h,
                "libffi의 파일별 고지 머리말을 확인하세요.")
        notices[name] = h + end
    # Keep dlmalloc's attribution, not the documentation and program below it.
    intro, end, _ = raw["src/dlmalloc.c"].partition(b"   Note:")
    require(end and b"Doug Lea" in intro and b"Version 2.8.3" in intro, "dlmalloc 머리말을 확인하세요.")
    notices["src/dlmalloc.c"] = intro
    rows = []
    for name, body in sorted(raw.items()):
        row = dict(member=name, sha256=digest(body))
        if name in notices:
            path = f"notices/libffi-3.4.6/{name}.txt"
            files[path] = notices[name]
            row.update(notice=path, notice_sha256=digest(notices[name]))
        rows.append(row)
    return rows


def _cffi(wheels, inputs, files):
    script = inputs["ci.yaml"].decode().splitlines()
    markers = {77: "cp312-manylinux_x86_64", 167: "-Dffi_call=" + STATIC,
               173: "https://github.com/libffi/libffi/archive/v3.4.6.tar.gz",
               177: "--enable-shared=no", 182: "manylinux2014", 238: "cp312-macosx_arm64"}
    require(all(text in script[line - 1] for line, text in markers.items()), "cffi 빌드 정의를 확인하세요.")
    prefix = "cffi-2.1.1.dist-info/"
    reference = None
    for system, raw in sorted(wheels.items()):
        data = lineage._contents(raw, prefix)
        matched = {"src/" + key: body for key, body in data.items() if key.startswith("cffi/")}
        matched["LICENSE"] = data[prefix + "licenses/LICENSE"]
        require(len(matched) > 1 and (reference is None or matched == reference), "두 wheel의 cffi 원본이 다릅니다.")
        reference = matched
        if system == "ubuntu-amd64":
            binary, = [v for k, v in data.items() if k.endswith(".so")]
            facts = lineage._elf(binary, samples={STATIC})
            require(facts["defined_ffi_samples"] == [STATIC] and b"ffi64.c\0" in binary and b"ffiw64.c\0" in binary,
                    "Ubuntu wheel의 정적 빌드 표시를 대조하세요.")
    require(set(wheels) == set(SYSTEMS) and reference ==
            _source(inputs["cffi-2.1.1.tar.gz"], "cffi-2.1.1", reference), "cffi 소스 배포본과 wheel이 다릅니다.")
    return dict(source_members={name: digest(body) for name, body in sorted(reference.items())},
                workflow_commit=COMMIT, workflow_lines=markers, linux_defined_function=STATIC,
                linux_workflow_libffi="3.4.6", producer_build_attested=False,
                macos_system_libffi_version=None, upstream_members=_libffi(inputs["libffi-3.4.6.tar.gz"], files))


def _supplier(wheels, source, files):
    expected, parent, bindings = crypto._inventory(wheels)
    raw = checked(source / crypto.RECEIPT, crypto.PIN)
    receipt = json.loads(raw)
    crypto._verify(receipt, expected, parent, bindings)
    require(receipt["scope"] == crypto.SCOPE and receipt["redistribution_approved"] is False,
            "공급자 명세의 의존성 구분을 확인하세요.")
    files[crypto.RECEIPT] = raw
    for path, pin in receipt["documents"].items():
        data = checked(source / (pin + ".txt"), pin)
        require(path not in files or files[path] == data, "동일 경로의 고지 파일이 다릅니다.")
        files[path] = data
    return dict(receipt=crypto.RECEIPT, receipt_sha256=crypto.PIN, components=len(expected),
                scope=crypto.SCOPE, source_archives=receipt["source_archives"], documents=len(receipt["documents"]))


def _wheel(name, data, target, role, known, files):
    (entry,), texts = packages._inspect_wheel(name, data)
    with ZipFile(BytesIO(data)) as z:
        path, = [x for x in z.namelist() if x.endswith(".dist-info/RECORD")]
    entries = lineage._contents(data, path.removesuffix("RECORD"))
    require(entry["notices"] and all(k not in files or files[k] == v for k, v in texts.items()),
            "wheel의 고지 원본이 없거나 같은 이름의 파일이 다릅니다.")
    files.update(texts)
    entry.update(role=role, record_files=len(entries) - 1, record_sha256=digest(entries[path]))
    key = entry["evidence"]
    if key in known:
        require(entry == known[key]["wheel"] and target not in known[key]["targets"], "반복된 wheel의 정보가 다릅니다.")
        known[key]["targets"].append(target)
    else:
        known[key] = dict(wheel=entry, targets=[target])
    return key


def _scope(edition, system, server, locks, transfer, pyz, case, known, files, native):
    target = f"{edition}/{system}"
    origin = offline.baseline(locks)
    ref = installed.reference(BytesIO(pyz), edition, system)
    pin = school.PACKS[f"{origin}/{system}"]
    require(ref["release"] == VERSION and ref["kit"] == case["kit"] == digest(server)
            and ref["transfer"] == case["transfer"] == pin, "검사 도구와 서버 설치 대상이 다릅니다.")
    payload = checked(transfer / (target + ".zip"), pin, 112 * MIB)
    selected = school.python_env._requirements(locks["server-requirements.txt"], 12)
    selected["school-autograde"] = "0.1.0"
    applications = packages.python._requirements(locks["server-requirements.txt"])
    qa = packages.python._requirements(locks["qa-requirements.txt"])
    dependencies, _ = offline.dependencies(locks, system)
    _, school_wheel, _ = school.source_files(server)
    tree = {}
    installed_names = {school.wheel_files(tree, school_wheel, selected)}
    server_wheels, qa_wheels = [], []
    with ZipFile(BytesIO(payload)) as archive:
        require(offline._read_manifest(archive) == offline.manifest(system, dependencies, origin=origin),
                "Python 의존성 ZIP의 검증 대상 목록이 다릅니다.")
        for package in dependencies:
            if not package.member.startswith("wheels/"):
                continue
            raw = archive.read(package.member)
            package.verify(raw)
            name, _ = packages._check_wheel(package, applications, qa)
            match = school.wheel_files(tree, raw, selected)
            if match:
                installed_names.add(match)
            require(match == (name if name in applications else None), "설치용 wheel의 범위가 다릅니다.")
            key = _wheel(Path(package.member).name, raw, target, "server" if match else "qa",
                         known, files)
            (server_wheels if match else qa_wheels).append(key)
            if name in native:
                require(system not in native[name] or native[name][system] == raw,
                        "설치판 사이의 네이티브 wheel 원본을 확인하세요.")
                native[name][system] = raw
    require(tree == ref["roots"][installed.PYTHON] and len(tree) == case["counts"][1]
            and installed_names == selected.keys() and len(qa_wheels) == len(qa),
            "설치 대조 도구의 Python 파일과 의존성 원본이 다릅니다.")
    return dict(transfer=pin, server=digest(server), matched_files=len(tree), installed_reference=case["sha256"],
                application=sorted(server_wheels), qa_only=sorted(qa_wheels))


def _native(index, known, targets, native, files):
    pending = [c for c in index["components"] if c["group"] == "python"]
    expected = {key for key, row in known.items() if row["wheel"]["name"] in native}
    require(len(pending) == len(expected) == 4 and expected == {c["evidence"] for c in pending},
            "Python 검토 대상의 개수나 지문을 확인하세요.")
    for c in pending:
        row = known[c["evidence"]]
        item = row["wheel"]
        require(c["review_required"] is True and c["status"] == "pending" and
                all(item[k] == c[k] for k in ("name", "version", "origin", "group", "evidence")) and
                c["targets"] == sorted(row["targets"]), "Python 검토 대상과 설치판을 대조하세요.")
        systems = {target.split("/")[1] for target in row["targets"]}
        system, = systems
        bundles = {target + ".zip": targets[target]["transfer"] for target in row["targets"]}
        refs = sorted("notices/" + digest(files[v]) + ".txt" for v in item["notices"])
        details = lineage._row(dict(item, notices=refs), system, native[c["name"]][system], bundles, files)
        if c["name"] == "cryptography":
            details["remaining"] = ("고지 원문과 출처 명세를 대조했습니다. 링크 범위 및 배포 조건을 검토하세요. "
                                    "소스 압축 파일은 이번에 다시 내려받지 않았습니다.")
        elif system == "ubuntu-amd64":
            details["remaining"] = ("빌드 정의의 libffi 3.4.6 설정과 정적 함수 표시가 부합합니다. "
                                    "공급자의 빌드 증명과 실제 포함 파일의 범위는 미확인입니다.")
        row.update(native=details, status=c["status"])


def collect(operations, transfer, source, inputs):
    index = json.loads(checked(operations / "review-targets.json", desk.RECEIPT_INDEX, 4 * MIB))
    pyz = checked(operations / "Autograde-Compare.pyz", desk.RECEIPT_TOOL, 4 * MIB)
    cases = json.loads(checked(operations / "comparison.json", COMPARISON))["cases"]
    require(index["kits"] == desk.receipt.SERVERS and index["release"] == VERSION, "서버 설치판을 확인하세요.")
    originals = {name: checked(inputs / name, pin, 2 * MIB) for name, (_, pin) in INPUTS.items()}
    files, known, targets, native = {}, {}, {}, {"cffi": {}, "cryptography": {}}
    for edition in EDITIONS:
        server = checked(operations / "server" / (edition + ".tar.gz"), index["kits"][edition], 16 * MIB)
        locks = school.opening._locks(server, edition)
        url, pin = INPUTS["cffi-2.1.1.tar.gz"]
        sdist, = [row["sdist"] for row in tomllib.loads(locks["uv.lock"].decode())["package"]
                  if row["name"] == "cffi" and row["version"] == "2.1.1"]
        require((sdist["url"], sdist["hash"]) == (url, "sha256:" + pin), "cffi의 원본 출처를 확인하세요.")
        for system in SYSTEMS:
            target = f"{edition}/{system}"
            targets[target] = _scope(edition, system, server, locks, transfer, pyz, cases[target],
                                     known, files, native)
    _native(index, known, targets, native, files)
    supplier = _supplier(native["cryptography"], source, files)
    cffi = _cffi(native["cffi"], originals, files)
    report = dict(schema=1, release=VERSION, redistribution_approved=False, license_review_complete=False,
                  comparison=COMPARISON, tool=desk.RECEIPT_TOOL, review_targets=desk.RECEIPT_INDEX,
                  sources={name: dict(url=url, sha256=pin) for name, (url, pin) in INPUTS.items()},
                  targets=targets, wheels=known, cffi=cffi, supplier=supplier,
                  documents={k: digest(v) for k, v in files.items()})
    return report, files


def _links(paths):
    return " ".join(f'<a href="{escape(path)}">{escape(Path(path).name)}</a>' for path in paths)


def _cards(report):
    wheels = report["wheels"]
    for target, info in report["targets"].items():
        edition, system = target.split("/")
        label = f"{EDITIONS[edition]} · {SYSTEMS[system]}"
        yield f'<article><h3>{label}</h3>Python 설치 기준 {info["matched_files"]:,}개 파일 일치'
        for key, title in (("application", "서버 의존성"), ("qa_only", "검증 도구 전용")):
            rows = [wheels[sha]["wheel"] for sha in info[key]]
            yield f"<details><summary>{title} {len(rows)}개</summary>"
            for w in sorted(rows, key=lambda x: x["name"]):
                yield (f'<p><strong>{escape(w["name"])} {escape(w["version"])}</strong> · '
                       f'{escape(w["declared"]) or "선언 없음"}<br>{_links(w["notices"])}</p>')
            yield "</details>"
        yield "</article>"


def page(report, files):
    native = []
    for row in report["wheels"].values():
        if n := row.get("native"):
            native.append(f'<article><h3>{escape(row["wheel"]["name"])} · {SYSTEMS[n["platform"]]}</h3>'
                          f'{escape(n["summary"])}<p>{escape(n["remaining"])}</p>{_links(n["files"])}</article>')
    notices = report["cffi"]["upstream_members"]
    libffi = "".join(f'<li><a href="{e["notice"]}">{escape(e["member"])}</a></li>' for e in notices if "notice" in e)
    names = {"required": "필수", "excluded": "제외", "unspecified": "미지정"}
    supplier = json.loads(files[crypto.RECEIPT])
    deps = "".join(f'<li><strong>{escape(c["name"])} {escape(c["version"])}</strong> · '
                   f'{names[c["scope"]]}<br>{_links(c["notices"])}</li>' for c in supplier["components"])
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>Autograde · Python 설치 의존성</title>
<style>
body{{margin:auto;padding:2rem 5vw;max-width:64rem;color:#163141;background:#f4f7fa;line-height:1.65;
font-family:system-ui,sans-serif;overflow-wrap:anywhere;word-break:keep-all}}
h1,h2,h3{{line-height:1.35}}h1,h3{{margin:.25em 0}}h2{{margin:1.5em 0 .5em}}
a,summary{{color:#065b96;text-underline-offset:.21em}}a{{display:inline-block;max-width:100%;margin-right:.75em}}
summary{{cursor:pointer;font-weight:650;padding:.55em 0}}details{{border-top:1px solid #dbe3eb;margin-top:.45rem}}
section{{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,25rem),1fr));gap:1rem}}
article{{padding:1.15em;background:white;border:1px solid #dbe3eb;border-radius:.6rem}}
article p{{margin:.6em 0}}li{{padding:.35em}}ol{{padding-inline-start:2rem}}
aside{{border-left:4px solid #bf7e15;background:#fff7e2;padding:.8rem 1rem;margin:1rem 0}}
</style><main>Autograde · {VERSION}<h1>Python 설치 의존성과 고지 원문</h1>
<p>기관 서버에 포함된 외부 패키지와 검증용 패키지를 구분했습니다. 설치판을 선택해 고지 원문을 여세요.
파일 비교는 배포 기준 파일을 재구성해 수행했습니다. 기관 PC에 설치된 상태는 별도로 점검해야 합니다.</p>
{_links(["report.json", "SHA256SUMS"])}
<h2>설치판별 확인</h2><section>{''.join(_cards(report))}</section>
<h2>추가 검토가 필요한 구성</h2>
<aside>네이티브 모듈 4건의 검토가 남아 있습니다. 이 자료는 재배포 승인서가 아닙니다.</aside>
<section>{''.join(native)}</section>
<h2>출처별 원문</h2><article><h3>cffi · libffi 3.4.6</h3>
저장소 빌드 정의와 Ubuntu 파일에서 같은 함수명 <code>{STATIC}</code>을 확인했습니다.
아래 원문은 빌드 정의가 가리키는 버전에서 수집한 검토 후보입니다. Mac의 시스템 라이브러리 버전은 지정하지 않습니다.
<details><summary>저장소 고지 및 파일별 머리말 18건</summary><ol>{libffi}</ol></details>
<h3>cryptography · OpenSSL 및 Rust</h3>출처 기록의 필수·제외·미지정 구분을 유지했습니다. {_links([crypto.RECEIPT])}
<details><summary>명세에 포함된 구성 41개</summary><ol>{deps}</ol></details></article></main></html>""".encode()


def build(operations, transfer, source, inputs):
    report, files = collect(operations, transfer, source, inputs)
    files["report.json"] = encode(report)
    files["START.html"] = page(report, files)
    files["SHA256SUMS"] = checksums(files)
    return _archive(files)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--inputs", action="store_true")
    parser.add_argument("--check", action="store_true", help="재생성한 결과와 기존 ZIP을 비교합니다.")
    for key in ("operations", "offline", "crypto", "sources", "output"):
        parser.add_argument("--" + key, type=Path)
    args = parser.parse_args(argv)
    if args.inputs:
        print(encode({name: dict(url=url, sha256=pin) for name, (url, pin) in INPUTS.items()}).decode(), end="")
        return
    paths = (args.operations, args.offline, args.crypto, args.sources)
    if not all(paths) or not args.output or args.output.suffix != ".zip":
        parser.error("--operations, --offline, --crypto, --sources, --output FILE.zip 경로를 지정하세요.")
    try:
        payload = build(*paths)
        if args.check:
            require(offline.local(args.output, len(payload)) == payload, "원본으로 재생성한 결과와 ZIP이 다릅니다.")
        else:
            with args.output.open("xb") as out:
                out.write(payload)
        print(digest(payload), args.output.name)
    except (ValueError, OSError, offline.Stop, tarfile.TarError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
