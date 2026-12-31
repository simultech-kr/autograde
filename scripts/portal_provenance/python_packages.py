"""Compare the seven Python cases with the actual installation payloads, without loading wheels.

Build with Python 3.12. --inputs lists six pinned comparisons. Only --fetch
uses the network. The default command prints the offline report on stdout.
--probe-mac separately reads only the system's libffi load commands, never a wheel.
"""
import argparse
from hashlib import file_digest
from io import BytesIO
import json
from pathlib import Path
import re
from struct import iter_unpack, unpack_from
import subprocess
import sys
import tomllib
from zipfile import ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from scripts import institution_crypto_notices as supplier
from scripts import institution_wheel_lineage as lineage
from scripts import receipt_python_notices as reference
from scripts.build_classroom55_receipt import manifests
from scripts.delivery_signature.verify import _regular
from scripts.institution_receiving import receive
from scripts.institution_packages import digest, require
from scripts.portal_components.evidence import original, wheel
from scripts.portal_followup import arm_wheels
from scripts.portal_provenance import scope
from scripts.portal_update.start_release import VERSION
from scripts.qa_files import _cli_path, _read

INDEX = "f73c00db5e9d3050015f9b8b64c4603cb63b3a8f029b69f02c537689d283c588"
BSD = "BSD-2-Clause.txt"
INPUTS = {
    **arm_wheels.INPUTS,
    BSD: ("https://raw.githubusercontent.com/spdx/license-list-data/v3.26.0/text/BSD-2-Clause.txt",
          "f32fb3b417a194167cfad068223fc975ba96c5960513a10f66a3c28720aec1df"),
    "pyasn1_modules-0.4.2.tar.gz": (
        "https://files.pythonhosted.org/packages/e9/e6/78ebbb10a8c8e4b61a59249394a4a594c1a7af95593dc933a349c8d00964/"
        "pyasn1_modules-0.4.2.tar.gz", "677091de870a80aae844b1ca6134f54652fa2c8c5a52aa396440ac3106e941e6"),
}
SPEC = {"cffi": 26, "cryptography": 115, "pyasn1-modules": 134}
LIBFFI = "/usr/lib/libffi.dylib"
FFI_CALLS = {"ffi_call", "ffi_prep_cif", "ffi_prep_cif_var", "ffi_prep_closure_loc",
             "ffi_closure_alloc", "ffi_closure_free"}
VERSION_API = {"OpenSSL_version", "OpenSSL_version_num", "OPENSSL_info"}


def _sources(names):
    return [dict(name=name, url=INPUTS[name][0], sha256=INPUTS[name][1]) for name in names]


def _source(path, pin, limit=2 << 20):
    data = _read(path, limit)
    require(digest(data) == pin, f"지문이 다른 근거 파일입니다. {path.name}")
    return data


def fetch(target):
    """Use only documented public sources. Never download a URL from a supplied index."""
    with receive.destination(target, Path(__file__).parent) as stage:
        for name, (url, pin) in sorted(INPUTS.items()):
            data = subprocess.check_output(
                ["/usr/bin/curl", "--disable", "--proto", "=https", "--fail", "--silent", "--show-error",
                 "--max-filesize", str(2 << 20), "--max-time", "45", url], timeout=50)
            require(0 < len(data) <= 2 << 20 and digest(data) == pin, f"{name} 원본 지문을 확인하세요.")
            receive._write(stage / name, data)
    return _sources(sorted(INPUTS))


def _label(table, offset):
    end = table.find(b"\0", offset, offset + 65536)
    require(0 <= offset <= end, "심벌 이름 범위 오류")
    return table[offset:end].decode("ascii")


def _mach(binary):
    direct = lineage._mach(binary)["direct"]
    load, sym, text = [], [], []
    n, _, flags = unpack_from("<III", binary, 16)
    require(flags & 0x80, "Mac 라이브러리의 두 단계 이름 공간을 확인하세요.")
    pos = 32
    for _ in range(n):
        tag, width = unpack_from("<II", binary, pos)
        if tag == 2:
            require(width == 24, "Mac 심벌 표 오류")
            sym.append(unpack_from("<IIII", binary, pos + 8))
        if tag == 12:
            start, _, current, compat = unpack_from("<IIII", binary, pos + 8)
            load.append((_label(binary[pos:pos + width], start), current, compat))
        require(tag not in {0x80000018, 0x8000001f, 0x80000023, 0x20}, "추가 로드 순서 검토 필요")
        if tag == 0x19:
            require(width >= 72 and width == 72 + 80 * unpack_from("<I", binary, pos + 64)[0],
                    "Mac 섹션 범위 오류")
            for start in range(pos + 72, pos + width, 80):
                text.append(binary[start:start + 32] == b"__text".ljust(16, b"\0") + b"__TEXT".ljust(16, b"\0"))
        pos += width
    require(len(sym) == 1 and sorted(x[0] for x in load) == direct and any(text), "Mac 참조 범위 오류")
    start, count, offset, size = sym[0]
    require(start + count * 16 <= len(binary) and offset + size <= len(binary), "Mac 문자열 범위 오류")
    table = binary[offset:offset + size]
    defined, ffi = set(), {}
    for name, info, section, descriptor, _ in iter_unpack("<IBBHQ", binary[start:start + count * 16]):
        if info & 0xe0:
            continue
        label = _label(table, name).removeprefix("_")
        if (info & 14) == 14 and 0 < section <= len(text) and text[section - 1]:
            defined.add(label)
        if (info & 15) == 1 and label.startswith("ffi_"):
            ordinal = descriptor >> 8
            require(0 < ordinal <= len(load), "libffi 참조 순서 오류")
            ffi[label] = load[ordinal - 1]
    return direct, defined, ffi, set()


def _elf(binary, target):
    direct = (arm_wheels._elf(binary)["dt_needed"] if target == "ubuntu-arm64"
              else lineage._elf(binary)["direct"])
    offset, = unpack_from("<Q", binary, 40)
    width, count = unpack_from("<HH", binary, 58)
    sections = [unpack_from("<IIQQQQIIQQ", binary, offset + i * width) for i in range(count)]
    tables = [s for s in sections if s[1] == 2]  # SHT_SYMTAB, including local labels
    require(len(tables) == 1 and tables[0][9] == 24, "ELF 심벌 표 오류")
    base, length, link = tables[0][4:7]
    require(link < count and sections[link][1] == 3 and length % 24 == 0, "ELF 문자열 표 오류")
    start, size = sections[link][4:6]
    require(start + size <= len(binary) and base + length <= len(binary), "ELF 심벌 범위 오류")
    labels = binary[start:start + size]
    defined, references, files = set(), {}, set()
    for index, info, _, section, _, span in iter_unpack("<IBBHQQ", binary[base:base + length]):
        label = _label(labels, index)
        if info & 15 == 4:  # STT_FILE
            files.add(label)
        if info & 15 == 2 and 0 < section < count and sections[section][2] & 4 and span:
            defined.add(label)
        if section == 0 and label.startswith("ffi_"):
            references[label] = None
    return direct, defined, references, files


def _ffi(target, lib, direct, defined, imports, files, inputs):
    if target == "macos-arm64":
        require(LIBFFI in direct and FFI_CALLS <= imports.keys() and not FFI_CALLS.intersection(defined)
                and set(imports.values()) == {(LIBFFI, 40 << 16, 1 << 16)}, "Mac libffi 참조와 버전 오류")
        lib.update(libffi_imports=sorted(imports), linked_dylib=LIBFFI,
                   linked_current="40.0", linked_compatibility="1.0", upstream_libffi_version=None)
        return (f"Mac 모듈의 libffi 참조 {len(imports)}개가 시스템 라이브러리로 연결됩니다.",
                ["Mach-O의 라이브러리 순서와 심벌 참조가 일치합니다.",
                 "연결 시 기록한 dylib 버전은 40.0, 호환 버전은 1.0입니다. 별도 dylib 파일은 없습니다."],
                "설치 Mac의 현재 참조 버전을 별도 확인하고 공급자에게 추가 정적 코드 포함 범위를 확인하세요.", [])
    expected = (FFI_CALLS - {"ffi_call"}) | {reference.STATIC}
    require(not imports and not any("libffi" in x for x in direct) and expected <= defined,
            "Linux libffi 연결 근거 오류")
    arm = target == "ubuntu-arm64"
    cpu = "aarch64" if arm else "x86_64"
    ci = inputs["ci.yaml"]
    require(all(word.encode() in ci for word in [f"cp312-manylinux_{cpu}", "libffi/archive/v3.4.6.tar.gz",
                                                "-Dffi_call=" + reference.STATIC, "--enable-shared=no"]),
            "libffi 빌드 기준을 확인하세요.")
    names = ["src/prep_cif.c", "src/types.c", "src/closures.c", "src/tramp.c"]
    names += ["src/aarch64/ffi.c"] if arm else ["src/x86/ffi64.c", "src/x86/ffiw64.c"]
    archive = "libffi-3.4.6.tar.gz"
    records = reference._source(inputs[archive], "libffi-3.4.6", names)
    require({Path(x).name for x in records} <= files, "ELF 원본 이름 대조 오류")
    lib.update(definitions=sorted(expected), libffi_comparison="3.4.6", upstream_libffi_version=None,
               stt_file_basename_matches={k: digest(v) for k, v in sorted(records.items())})
    return (f"Ubuntu {cpu} 모듈에서 libffi API 6개 정의와 참조 소스 파일명 {len(names)}개를 대조했습니다.",
            ["직접 참조 목록에는 libffi가 없으며 빌드 정의의 별칭을 내부에서 확인했습니다.",
             "ELF의 STT_FILE 표기와 libffi 3.4.6 원본의 파일 이름을 대조했습니다. 파일명만으로 버전은 확정하지 않습니다."],
            "실제 버전과 변경 파일, 함께 제공할 고지는 공급자의 빌드 기록과 대조하세요.", ["ci.yaml", archive])


def _ssl(target, lib, direct, defined, contents, source):
    rust_name, ssl_name = supplier.supplier.RUST, supplier.supplier.SSL
    rust, ssl = [json.loads(contents[name]) for name in (rust_name, ssl_name)]
    props = {k["name"]: k["value"] for k in ssl["components"][0]["properties"]}
    build = {"macos-arm64": ("macos", "arm64"), "ubuntu-amd64": ("linux", "x86_64"),
             "ubuntu-arm64": ("linux", "aarch64")}[target]
    require((props["build:operating-system"], props["build:architecture"]) == build
            and "no-shared" in props["build:flags"].split()
            and VERSION_API <= defined and not any(re.search(r"lib(ssl|crypto)", item) for item in direct),
            "공급자 명세와 버전 API 표기를 확인하세요.")
    cargo = reference._source(source, "cryptography-50.0.2", {"Cargo.lock"})["Cargo.lock"]
    packages = tomllib.loads(cargo.decode())["package"]
    lock = {(p["name"], p["version"]): p.get("checksum") for p in packages}
    rows = [supplier._projection(item) for item in (rust["metadata"]["component"], *rust["components"])]
    require(len(lock) == len(rows) == len(packages) == 40 and
            {(r["name"], r["version"]): r.get("source_sha256") for r in rows} == lock,
            "Rust 공급자 구성 목록과 Cargo.lock이 다릅니다.")
    # Count crate-name markers in defined Rust v0 text labels only. A marker may be a type
    # reference. No conclusion about retained crate code can be drawn from absence either.
    crates = set()
    for label in defined:
        if label.startswith("_R"):
            for m in re.finditer(r"Cs[0-9A-Za-z]+_([1-9][0-9]{0,2})", label):
                n = int(m[1])
                crates.add(label[m.end():m.end() + n])
    by_scope = {}
    for row in rows:
        state = by_scope.setdefault(row["scope"], {"marker": [], "no_marker": []})
        key = "marker" if row["name"].replace("-", "_") in crates else "no_marker"
        state[key].append(row["name"])
    for values in by_scope.values():
        for group in values.values():
            group.sort()
    lib.update(version_api_labels=sorted(VERSION_API), no_shared_build_declared=True,
               supplier_openssl_version=ssl["components"][0]["version"], cargo_lock_sha256=digest(cargo),
               rust_name_evidence=by_scope, sbom_sha256={k: digest(contents[k]) for k in (rust_name, ssl_name)})
    matches = len(by_scope["required"]["marker"])
    return (f"{target} 모듈 내부에서 OpenSSL 버전 API 3개를 확인했습니다.",
            ["공급자 명세는 no-shared이며 직접 의존성에서 libssl·libcrypto를 찾지 못했습니다.",
             f"Rust 명세와 Cargo.lock 40개 항목을 대조했습니다. 필수로 표기된 {matches}개 이름을 정의된 심벌에서 찾았습니다.",
             "이름 표시는 형식 참조에도 남을 수 있고 최적화 과정에서 사라질 수 있습니다."],
            "실제 구성별 포함·제외와 빌드 변경, 추가 고지는 공급자의 링크 기록으로 확인하세요.", [])


def _bsd(body, template):
    def clauses(raw, bullets):
        intro, sep, rest = raw.decode().partition("Redistribution and use in source")
        require(sep and intro.startswith("Copyright (c) ") and len(intro) < 128, "저작권 표기를 확인하세요.")
        text, count = re.subn(bullets, "", rest, flags=re.M)
        require(count == 2, "조항 수가 다릅니다.")
        return " ".join((sep + text).split())

    compared = clauses(body, r"^  \* ")
    require(compared == clauses(template, r"^[12]\. "), "BSD-2-Clause 대조 본문이 다릅니다.")
    return digest(compared.encode())


def inspect(row, raw, inputs, evidence):
    package, version, _ = wheel(raw)
    require(digest(raw) == row["sha256"] == row["archive_sha256"] and
            (package, version) == (row["title"], row["version"]), "wheel 지문과 배포 목록을 대조하세요.")
    root = package.replace("-", "_") + "-" + version
    source = root + ".tar.gz"
    prefix = root + ".dist-info/"
    data = lineage._contents(raw, prefix)
    libs = [name for name in data if name.endswith((".so", ".pyd", ".dylib", ".dll"))]
    require(len(libs) == (0 if package == "pyasn1-modules" else 1), "공유 모듈 구성이 다릅니다.")
    subdir = "" if package == "pyasn1-modules" else "src/"
    original_files = {subdir + k: v for k, v in data.items() if not k.startswith(prefix) and k not in libs}
    original_files["PKG-INFO"] = data[prefix + "METADATA"]
    notices = {k.removeprefix(prefix + "licenses/"): v for k, v in data.items() if k.startswith(prefix + "licenses/")}
    original_files.update(notices)
    require(len(original_files) == SPEC[package] and
            reference._source(inputs[source], root, original_files) == original_files,
            "공개 소스 배포본과 wheel 원문이 다릅니다.")
    require(sorted("prior/notices/" + digest(body) + ".txt" for body in notices.values()) == sorted(row["notices"]),
            "고지 목록이 다릅니다.")
    body = {
        "wheel": row["basis"]["path"], "sha256": digest(raw), "targets": sorted(row["targets"]),
        "source": source, "matched_files": len(original_files), "record_verified_files": len(data) - 1,
        "record_sha256": digest(data[prefix + "RECORD"]), "delivery_notices": evidence,
        "source_matches_sha256": digest(json.dumps({k: digest(v) for k, v in original_files.items()},
                                                    sort_keys=True).encode()),
        "license_files": {k: digest(v) for k, v in sorted(notices.items())},
    }
    if libs:
        target, = {t.split("/")[1] for t in row["targets"]}
        binary = data[libs[0]]
        direct, defined, imports, files = _mach(binary) if target == "macos-arm64" else _elf(binary, target)
        lib = dict(member=libs[0], sha256=digest(binary), direct=direct)
        body["native"] = lib
        if package == "cffi":
            result = _ffi(target, lib, direct, defined, imports, files, inputs)
        else:
            result = _ssl(target, lib, direct, defined, data, inputs[source])
    else:
        modules = {k for k in original_files if k.endswith(".py")}
        labeled = {k for k in modules if b"# License:" in original_files[k]}
        require(len(modules) == 132 and modules - labeled == {"pyasn1_modules/__init__.py"},
                "모듈 원문의 고지 머리말을 확인하세요.")
        body["preserved_module_notice_headers"] = len(labeled)
        body.update(spdx_comparison="BSD-2-Clause", normalized_body_sha256=_bsd(notices["LICENSE.txt"], inputs[BSD]))
        result = ("공개 소스와 wheel 고지 본문이 같고 BSD-2-Clause 기준 본문과 일치합니다.",
                  ["저작권자 머리말과 목록 기호를 별도 처리하고 공백을 통일한 뒤 두 조건과 면책 문구를 대조했습니다.",
                   "Google 연동판 3종에서 서버 전용판과 채점기 포함판, 내부 ZIP의 고지 원문이 일치합니다.",
                   "Python 파일 132개 중 131개의 고지 머리말이 보존됩니다. __init__.py에는 원래 머리말이 없습니다."],
                  "고지 분류와 실제 납품물에서 이용자가 확인할 위치는 배포 담당자가 최종 확인하세요.", [BSD])
    summary, checks, remaining, extras = result
    checks.append(f"소스 배포본과 wheel에서 모듈·고지·메타데이터 {len(original_files)}개가 바이트 단위로 일치합니다.")
    return dict(id=row["id"], summary=summary, checks=checks, remaining=remaining,
                sources=_sources([source, *extras]), evidence=body)


def _carrier(media, receipt, inner, inner_pin, notices, *, version=VERSION):
    """Tie the classroom receipt to the exact inner server, not just its platform label."""
    name = receipt["name"]
    with _regular(media / f"Autograde-Classroom-{version}" / name) as (raw, size):
        require(size == receipt["size"] and file_digest(raw, "sha256").hexdigest() == receipt["sha256"],
                "채점기 포함 설치판의 원본 지문을 확인하세요.")
        raw.seek(0)
        with ZipFile(raw) as z, z.open("server/" + inner) as compact:
            require(z.read("server/NOTICES.txt") == notices and file_digest(compact, "sha256").hexdigest() == inner_pin,
                    "통합판의 서버 ZIP이나 고지 원문을 확인하세요.")
    return dict(file=name, sha256=receipt["sha256"], path="server/NOTICES.txt")


def _notice_lines(payload, notices):
    lines = {}
    with ZipFile(BytesIO(payload)) as pkg:
        for item in pkg.namelist():
            if ".dist-info/licenses/" in item and not item.endswith("/"):
                text = pkg.read(item)
                require(text and notices.count(text) == 1, "설치판 고지에서 원문을 확인하세요.")
                start = notices.index(text)
                require(notices[:start].endswith(("notices/" + digest(text) + ".txt\n").encode()),
                        "설치판의 원문 경로와 지문이 다릅니다.")
                lines[item] = 1 + notices.count(b"\n", 0, start)
    require(lines, "대조할 고지 원문이 없습니다.")
    return lines


def compare(media, cache, *, number=56):
    spec, index_pin = scope.selected(number)
    index = json.loads(_source(media / f"Autograde-Sources-{spec.VERSION}" / "index.json", index_pin))
    rows = {row["id"]: row for row in index["cases"] if row["group"] == "Python"}
    require(spec.VERSION == index["release"] and len(rows) == 7, "검토 항목과 판을 확인하세요.")
    inputs = {k: _source(cache / k, pin) for k, (_, pin) in INPUTS.items()}
    classroom = json.loads(manifests(number)["classroom"])["artifacts"]
    receipts = {r["name"].replace("-Classroom-", "-Server-"): r for r in classroom}
    packages = {}
    carriers = {key: {} for key in rows}
    for filename, pin in sorted(spec.DELIVERIES.items()):
        if not filename.startswith("Autograde-Server-"):
            continue
        inner = filename.replace(f"Server-{spec.VERSION}", "Compact")
        with original(media, filename, spec.DELIVERIES, number=number) as z:
            raw, notices = z.read(inner), z.read("NOTICES.txt")
        classroom_file = _carrier(media, receipts[filename], inner, digest(raw), notices, version=spec.VERSION)
        with ZipFile(BytesIO(raw)) as z:
            require(z.read("NOTICES.txt") == notices, "내부 ZIP 고지와 설치판 고지가 다릅니다.")
            manifest = json.loads(z.read("manifest.json"))
            key = manifest["edition"] + "/" + manifest["target"]
            archive = z.read("packages.zip")
        del raw
        require(manifest["release"] == spec.VERSION and manifest["files"]["packages.zip"]["sha256"] == digest(archive),
                "내부 ZIP의 패키지 지문을 대조하세요.")
        with ZipFile(BytesIO(archive)) as deps:
            for id_, row in rows.items():
                path = row["basis"]["path"]
                expected = key in row["targets"]
                require(deps.namelist().count(path) == int(expected), "배포 파일의 Python 구성 범위가 다릅니다.")
                if not expected:
                    continue
                payload = deps.read(path)
                require(packages.setdefault(id_, payload) == payload, "같은 대상의 패키지가 다릅니다.")
                carriers[id_][key] = dict(file=filename, sha256=pin, notices_sha256=digest(notices),
                                           classroom=classroom_file, paths=["NOTICES.txt", inner + "/NOTICES.txt"],
                                           notice_first_line=_notice_lines(payload, notices))
        del archive
    require(all(sorted(carriers[key]) == sorted(row["targets"]) for key, row in rows.items()),
            "설치판에 필요한 고지가 빠졌습니다.")
    cases = [inspect(row, packages[key], inputs, carriers[key]) for key, row in sorted(rows.items())]
    return dict(release=spec.VERSION, index_sha256=index_pin, cases=cases,
                production_approved=False, redistribution_approved=False, license_review_complete=False)


def mac_probe():
    """A separate installation-time check. Do not include paths from the host environment."""
    require(sys.platform == "darwin", "Apple Silicon Mac에서 실행하세요.")

    def system(*command):
        return subprocess.check_output(command, timeout=20, text=True,
                                       env={"PATH": "/usr/bin:/bin", "LANG": "C"}).strip()

    commands = system("/usr/bin/xcrun", "dyld_info", "-load_commands", LIBFFI)
    found = re.search(r'cmd: LC_ID_DYLIB\s+cmdsize: \S+\s+name: "/usr/lib/libffi\.dylib"\s+'
                      r'cur-vers: ([\d.]+)\s+compat-vers: ([\d.]+)', commands)
    require(found and re.search(r"\[arm64e?\]", commands), "Apple Silicon의 시스템 libffi 정보를 확인하세요.")
    return dict(target="macos-arm64", platform_version=system("/usr/bin/sw_vers", "-productVersion"),
                system_load_command="LC_ID_DYLIB", library=LIBFFI, dylib_current=found[1],
                dylib_compatibility=found[2], upstream_version=None, wheel_executed=False)


def main():
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--media", type=_cli_path)
    parser.add_argument("--cache", type=_cli_path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--inputs", action="store_true")
    mode.add_argument("--fetch", type=_cli_path, metavar="NEW_CACHE")
    mode.add_argument("--probe-mac", action="store_true")
    scope.option(parser)
    args = parser.parse_args()
    if args.inputs or args.probe_mac or args.fetch:
        if args.media or args.cache:
            parser.error("조회와 배포 자료 검증을 각각 실행하세요.")
        if args.fetch:
            data = fetch(args.fetch)
        else:
            data = _sources(sorted(INPUTS)) if args.inputs else mac_probe()
    else:
        if not args.media or not args.cache:
            parser.error("--media 및 --cache를 지정하세요.")
        data = compare(args.media, args.cache, number=args.release)
    print(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False))


if __name__ == "__main__":
    main()
