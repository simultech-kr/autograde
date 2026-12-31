"""Match one release's ARM64 wheels to pinned source distributions and supplier records.

Run offline. No installer, build hook or vendor module is loaded. The four
INPUTS belong in cache/arm-wheels/. Only comparison notices are reproduced.
"""
from collections import Counter
from email.parser import BytesHeaderParser
from io import BytesIO
import json
from pathlib import Path
from struct import unpack_from
import tomllib
from zipfile import ZipFile

from scripts import institution_crypto_notices as declarations
from scripts import institution_wheel_lineage as lineage
from scripts import mac_trial_native_evidence as native
from scripts import receipt_python_notices as reference
from scripts.build_cohort_receiving import _read
from scripts.build_compact_portal import encode
from scripts.institution_packages import _inspect_wheel, digest, require
from scripts.portal_components.evidence import original, pinned
from scripts.portal_followup.releases import for_number
from scripts.portal_intake import catalog


INPUTS = {**reference.INPUTS, "cryptography-50.0.2.tar.gz": (native._SOURCE_URL, native._SOURCE_PIN)}
# Legacy callers read these defaults. Collection always resolves its own release.
REVIEW = for_number(53).review
REVIEW_SHA256 = for_number(53).review_sha256
EXPECTED = {
    "cffi": ("2.1.1", "68e62fe11f30d5ca8289242866f0a5291402d8529ca2178ab8afc5c9694ae890", 24),
    "cryptography": ("50.0.2", "87e9ce85beb6b328ba370cc6e6aea483c92617b4c95b1d33a49297eb662bfb04", 111),
}
TARGETS = ["standard/ubuntu-arm64", "google/ubuntu-arm64"]


def _shipped(media, review, release):
    """Validate both outer installers before reading members or copying notices."""
    pins = catalog.expected(release.number)
    index = json.loads(review.read("index.json"))
    require(index["release"] == release.version, "ARM64 검토 목록의 판을 확인하세요.")
    cases = {row["title"]: row for row in index["rows"]
             if row["topic"] == "extra" and row["title"] in EXPECTED}
    require(cases.keys() == EXPECTED.keys(), "ARM64 검토 항목이 다릅니다.")
    wheels, archives = {}, {}
    for target in TARGETS:
        edition, platform = target.split("/")
        name = catalog.install(edition, platform, release=release.number)
        inner = f"Autograde-Compact-{edition}-{platform}.zip"
        with original(media, name, pins, release.number) as outer:
            compact = outer.read(inner)
            notices = outer.read("NOTICES.txt")
        with ZipFile(BytesIO(compact)) as z:
            meta = json.loads(z.read("manifest.json"))
            packages = z.read("packages.zip")
            require((meta["release"], meta["edition"], meta["target"]) == (release.version, edition, platform)
                    and meta["files"]["packages.zip"] == {"sha256": digest(packages), "size": len(packages)}
                    and z.read("NOTICES.txt") == notices, "ARM64 내부 ZIP 또는 고지 원문을 확인하세요.")
        archives[name] = {"sha256": pins[name], "inner_sha256": digest(compact), "packages_sha256": digest(packages)}
        del compact
        with ZipFile(BytesIO(packages)) as deps:
            for package, (version, expected, _) in EXPECTED.items():
                entry, = (e for e in meta["packages"] if e["name"] == package)
                row = cases[package]
                member = entry["member"]
                raw = deps.read(member)
                require(row["targets"] == TARGETS and row["id"] == "file-" + expected
                        and row["version"] == version == entry["version"] and entry["kind"] == "wheel"
                        and member.startswith(f"wheels/{package}-") and member.endswith("_aarch64.whl")
                        and row["sha256"] == entry["sha256"] == digest(raw) == expected
                        and len(raw) == entry["size"] and wheels.setdefault(package, (member, raw)) == (member, raw),
                        "표준판과 Google 연동판의 ARM64 wheel을 확인하세요.")
                for path in row["notices"]:
                    body = review.read(path)
                    require(path == "prior/notices/" + digest(body) + ".txt"
                            and path.removeprefix("prior/").encode() + b"\n" + body in notices,
                            "설치본과 참고 원문의 고지 지문이 다릅니다.")
        del packages
    return cases, archives, wheels


def _elf(binary):
    """Read dynamic library declarations and the cffi build label, not executable code."""
    require(len(binary) >= 64 and binary[:7] == b"\x7fELF\x02\x01\x01" and binary[16:20] == b"\x03\0\xb7\0",
            "Linux ARM64 공유 모듈을 확인하세요.")
    start, = unpack_from("<Q", binary, 40)
    width, count = unpack_from("<HH", binary, 58)
    require(width == 64 and 0 < count <= 4096 and start + width * count <= len(binary),
            "ELF 섹션 범위를 확인하세요.")
    sections = [unpack_from("<IIQQQQIIQQ", binary, start + i * width) for i in range(count)]
    direct, defined = [], False
    for kind, step in ((6, 16), (11, 24)):  # SHT_DYNAMIC, SHT_DYNSYM
        table, = [s for s in sections if s[1] == kind]
        base, size, link = table[4:7]
        require(link < count and table[9] == step and size % step == 0 and base + size <= len(binary),
                "ELF 동적 항목 범위를 확인하세요.")
        strings = sections[link]
        require(strings[1] == 3 and sum(strings[4:6]) <= len(binary), "ELF 문자열 표를 확인하세요.")
        text = binary[strings[4]:sum(strings[4:6])]
        for offset in range(base, base + size, step):
            if kind == 6:
                tag, index = unpack_from("<qQ", binary, offset)
                if tag == 0:
                    break
                if tag == 1:  # DT_NEEDED
                    direct.append(lineage._string(text, index))
            else:
                index, info, _, section, _, length = unpack_from("<IBBHQQ", binary, offset)
                if info == 0x12 and 0 < section < count and length and text.startswith(b"cffistatic_ffi_call\0", index):
                    defined = True
    require(direct, "직접 의존성 목록이 비어 있습니다.")
    return {"format": "ELF64 AArch64", "dt_needed": sorted(direct), "defined_cffi_workflow_label": defined}


def _compare(package, entry, raw, source, notices):
    version, expected, count = EXPECTED[package]
    root = f"{package}-{version}"
    prefix = root + ".dist-info/"
    data = lineage._contents(raw, prefix)
    tags = BytesHeaderParser().parsebytes(data[prefix + "WHEEL"]).get_all("Tag")
    require(tags and all(tag.endswith("_aarch64") for tag in tags), "ARM64 wheel 태그를 확인하세요.")
    lib, = (name for name in data if name.endswith(".so"))
    static = _elf(data[lib])
    static.update(member=lib, sha256=digest(data[lib]))
    matched = {"src/" + k: body for k, body in data.items() if k.startswith(package + "/") and k != lib}
    require(len(matched) == count, "배포된 모듈의 파일 수를 확인하세요.")
    matched["PKG-INFO"] = data[prefix + "METADATA"]
    matched.update({name.removeprefix(prefix + "licenses/"): body for name, body in data.items()
                    if name.startswith(prefix + "licenses/")})
    require(reference._source(source, root, matched) == matched, "소스 배포본과 wheel 원문이 다릅니다.")
    (row,), actual = _inspect_wheel(Path(entry).name, raw)
    require((row["name"], row["version"], row["evidence"]) == (package, version, expected),
            "패키지 메타데이터를 확인하세요.")
    notices.update(actual)
    details = dict(member=entry, sha256=expected, tags=tags, declared=row["declared"],
                   record_sha256=digest(data[prefix + "RECORD"]), record_verified_files=len(data) - 1,
                   native=static, matched_sdist_members={path: digest(text) for path, text in sorted(matched.items())},
                   bundled_notices=sorted(actual))
    return data, details


def _cffi(inputs, static, notices):
    lines = inputs["ci.yaml"].decode().splitlines()
    markers = {109: "cp312-manylinux_aarch64", 167: "-Dffi_call=" + reference.STATIC,
               173: "libffi/archive/v3.4.6.tar.gz", 177: "--enable-shared=no", 184: "CIBW_MANYLINUX_AARCH64_IMAGE"}
    require(all(word in lines[n - 1] for n, word in markers.items()) and static["defined_cffi_workflow_label"],
            "ARM64 빌드 정의와 wheel의 표시를 대조하세요.")
    candidates = {name for name in reference.HEADERS if not name.startswith("src/x86/")}
    candidates |= {"src/aarch64/" + name for name in ("ffi.c", "ffitarget.h", "internal.h", "sysv.S")}
    source = reference._source(inputs["libffi-3.4.6.tar.gz"], "libffi-3.4.6",
                               candidates | {"configure.host", "src/dlmalloc.c", "LICENSE", "LICENSE-BUILDTOOLS"})
    require(b'TARGET=AARCH64; TARGETDIR=aarch64\n\tSOURCES="ffi.c sysv.S"' in source["configure.host"],
            "libffi의 ARM64 대상 구성이 다릅니다.")
    for path in sorted(candidates):
        head, end, _ = source[path].partition(b"*/")
        require(head.startswith(b"/*") and end and b"Permission is hereby granted" in head,
                "libffi 고지 머리말을 확인하세요.")
        notices[f"libffi-3.4.6/{path}"] = head + end
    for path in ("LICENSE", "LICENSE-BUILDTOOLS"):
        notices["libffi-3.4.6/" + path] = source[path]
    intro, end, _ = source["src/dlmalloc.c"].partition(b"   Note:")
    require(end and b"Doug Lea" in intro, "dlmalloc 고지 머리말을 확인하세요.")
    notices["libffi-3.4.6/src/dlmalloc.c"] = intro
    return dict(workflow_commit=reference.COMMIT, workflow_labels=markers, comparison_version="3.4.6",
                actual_libffi_version=None, source_candidates={k: digest(v) for k, v in sorted(source.items())})


def _supplier(files, review, source, notices):
    docs = {path: files[path] for path in (declarations.supplier.RUST, declarations.supplier.SSL)}
    rust, ssl = (json.loads(raw) for raw in docs.values())
    require(all(d["bomFormat"] == "CycloneDX" and d["specVersion"] == "1.5" for d in (rust, ssl)),
            "공급자 구성 명세 형식을 확인하세요.")
    rows = [rust["metadata"]["component"], *rust["components"], *ssl["components"]]
    projections = {(r["name"], r["version"]): declarations._projection(r) for r in rows}
    props = {p["name"]: p["value"] for p in ssl["components"][0]["properties"]}
    require(len(projections) == len(rows) == 41 and dict(Counter(r["scope"] for r in projections.values()))
            == declarations.SCOPE and (props["build:operating-system"], props["build:architecture"]) == ("linux", "aarch64"),
            "공급자 명세의 대상 기종과 구성 수량을 확인하세요.")
    # Bind the ARM supplier declarations independently. The comparison archive's
    # wheel_bindings refer only to the older Mac and x86-64 comparison binaries.
    base = "prior/reference/wheels/"
    receipt = review.read(base + declarations.RECEIPT)
    require(digest(receipt) == declarations.PIN, "공급자 소스 대조표 지문을 확인하세요.")
    prior = json.loads(receipt)
    require(len(prior["components"]) == len(rows) and len(prior["documents"]) == 65,
            "고지 대조 목록을 확인하세요.")
    source_files = {"Cargo.lock", *(row["workspace_path"] for row in prior["components"] if "workspace_path" in row)}
    contents = reference._source(source, "cryptography-50.0.2", source_files)
    packages = tomllib.loads(contents["Cargo.lock"].decode())["package"]
    lock = {(r["name"], r["version"]): r for r in packages}
    require(len(packages) == len(lock) == 40 and set(lock) == {k for k, v in projections.items() if v["ecosystem"] == "cargo"},
            "Cargo.lock의 패키지 이름과 버전을 확인하세요.")
    for row in prior["components"]:
        key = (row["name"], row["version"])
        require(all(row.get(k) == v for k, v in projections[key].items()),
                "ARM64 공급자 선언과 소스 대조 기록이 다릅니다.")
        if key in lock:
            require(lock[key].get("checksum") == row.get("source_sha256"), "Cargo.lock의 소스 지문이 다릅니다.")
            if "workspace_path" in row:
                package = tomllib.loads(contents[row["workspace_path"]].decode())["package"]
                require(row["workspace_sha256"] == digest(source) and package["name"] == row["name"],
                        "Rust 프로젝트 원본과 공급자 명세를 확인하세요.")
    for path, pin in prior["documents"].items():
        text = review.read(base + path)
        require(digest(text) == pin and notices.setdefault(path, text) == text, "원문 지문을 확인하세요.")
    return dict(supplier_sboms={k: digest(v) for k, v in docs.items()}, declared_build=props, scope=declarations.SCOPE,
                cargo_lock_sha256=digest(contents["Cargo.lock"]), cargo_lock_entries=len(lock),
                reference_sha256=declarations.PIN, declarations=prior["components"])


def _text(notices, bundled):
    chunks = ["기관 내부 검토용 · wheel 동봉 원문과 비교용 고지 후보를 구분합니다.\n".encode()]
    for path, body in sorted(notices.items()):
        body.decode("utf-8")
        label = "wheel 동봉" if path in bundled else "원문 대조용"
        chunks.extend((f"\n=== {label} · {path} · SHA-256 {digest(body)} ===\n".encode(), body, b"\n"))
    return b"".join(chunks)


def collect(media: Path, cache: Path, *, number=53) -> tuple[list[dict], dict[str, bytes]]:
    release = for_number(number)
    inputs = {}
    for key, (_, pin) in INPUTS.items():
        inputs[key] = _read(cache / "arm-wheels" / key, 2 << 20)
        require(digest(inputs[key]) == pin, f"{key} 원본 지문을 확인하세요.")
    records, files = [], {}
    with pinned(media / release.review / (release.review + ".zip"), release.review_sha256, 4 << 20) as review:
        cases, shipped, wheels = _shipped(media, review, release)
        for name, (version, pin, count) in EXPECTED.items():
            sdist = f"{name}-{version}.tar.gz"
            notices = {}
            data, details = _compare(name, *wheels[name], inputs[sdist], notices)
            row = cases[name]
            require(row["declared"] == details["declared"] and sorted(row["notices"]) ==
                    sorted(f"prior/notices/{digest(v)}.txt" for v in notices.values()),
                    "ARM64 wheel의 고지 경로와 선언을 대조하세요.")
            if name == "cffi":
                supplement = _cffi(inputs, details["native"], notices)
                summary = "Ubuntu ARM64에서 cffi 빌드 설정과 libffi 3.4.6의 ARM64용 고지 후보를 대조했습니다."
                checks = ["cp312-manylinux_aarch64 빌드 정의와 wheel의 함수 표기를 확인했습니다.",
                          f"동봉 고지 1건과 libffi 고지 후보 {len(notices) - 1}건을 구분했습니다."]
                remaining = "공급자에게 실제 사용한 libffi 버전과 변경 파일을 확인하고 ARM64용 고지 적용 범위를 검토하세요."
                keys = reference.INPUTS
            else:
                supplement = _supplier(data, review, inputs[sdist], notices)
                summary = "Ubuntu ARM64 공급자 명세 41건을 대조하고 Cargo.lock 40개 항목의 이름과 버전을 확인했습니다."
                checks = ["공급자 명세는 필수 33건, 제외 7건, 범위 미지정 1건입니다.",
                          "대조한 고지 65건 중 cryptography 자체 고지 3건은 wheel에 동봉됐습니다."]
                remaining = "공급자에게 실제 링크 구성과 변경 내역을 확인하고 제외·범위 미지정 항목의 처리와 고지 제공 범위를 검토하세요."
                keys = [sdist]
            base = f"arm-wheels/{name}"
            proof = [base + ".json", base + ".txt"]
            payload = dict(release=release.version, id=row["id"], name=name, version=version, wheel_sha256=pin,
                           installer_archives=shipped, review_sha256=release.review_sha256, details=details,
                           sources={k: dict(url=INPUTS[k][0], sha256=INPUTS[k][1]) for k in keys},
                           comparison=supplement, notice_sha256={k: digest(v) for k, v in sorted(notices.items())},
                           linked_set_confirmed=False, producer_build_attested=False,
                           license_review_complete=False, redistribution_approved=False)
            files[proof[0]] = encode(payload)
            files[proof[1]] = _text(notices, details["bundled_notices"])
            records.append(dict(id=row["id"], title=name, summary=summary, remaining=remaining, proof=proof,
                                checks=[f"표준판과 Google 연동판의 wheel이 같습니다. 파일 {details['record_verified_files']}개를 RECORD와 대조했습니다.",
                                        f"설치 소스 {count}개와 메타데이터·동봉 고지가 소스 배포본과 일치합니다.", *checks]))
    return records, files
