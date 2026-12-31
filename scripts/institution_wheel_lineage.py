"""Static evidence for the four server wheels marked for native review.

Do not import a wheel, load a library or execute a tool from a distribution.
Only inspect bytes covered by the pinned report, ZIP, wheel and RECORD.
Loader entries are direct dependencies, not a recursive or runtime inventory.
"""
from __future__ import annotations

from base64 import urlsafe_b64encode
from collections import Counter
import csv
from email.parser import BytesHeaderParser
from hashlib import sha256
from io import BytesIO, StringIO
import json
from pathlib import Path
import re
from struct import unpack_from
from zipfile import ZipFile

from . import institution_evidence_pins as pins
from . import delivery_wheels as wheels
from . import prepare_offline_classroom as transfer
from .institution_packages import EDITIONS, MIB, SYSTEMS, _inspect_wheel, digest, require

SAMPLES = {"ffi_prep_cif", "ffi_prep_closure_loc", "ffi_closure_alloc"}


def _string(table, pos):
    end = table.find(b"\0", pos, pos + 513)
    require(0 <= pos < end, "라이브러리 이름의 범위를 확인하세요.")
    return table[pos:end].decode("ascii")


def _mach(data):
    """Thin little-endian arm64 Mach-O. LC_ID_DYLIB is the object itself."""
    require(len(data) >= 32 and data[:8] == bytes.fromhex("cffaedfe0c000001"), "Mac arm64 형식을 확인하세요.")
    count, size = unpack_from("<II", data, 16)
    pos, end, names = 32, 32 + size, []
    require(end <= len(data) and 0 < count <= 512, "Mach-O 명령 수와 크기를 확인하세요.")
    for _ in range(count):
        require(pos + 8 <= end, "Mach-O 명령이 누락되었습니다.")
        kind, width = unpack_from("<II", data, pos)
        require(width >= 8 and width % 8 == 0 and pos + width <= end, "Mach-O 명령의 길이가 다릅니다.")
        if kind == 0xC:  # LC_LOAD_DYLIB
            require(width >= 24, "Mach-O 라이브러리 정보가 누락되었습니다.")
            start, = unpack_from("<I", data, pos + 8)
            require(start >= 24, "Mach-O 라이브러리 이름을 확인하세요.")
            names.append(_string(data[pos:pos + width], start))
        pos += width
    require(pos == end and names, "Mach-O 라이브러리 목록을 확인하세요.")
    return dict(format="Mach-O arm64", source="LC_LOAD_DYLIB", direct=sorted(names))


def _elf(data, *, samples=SAMPLES):
    """Read ELF64 dynamic entries and defined global symbols, not filename guesses."""
    require(len(data) >= 64 and data[:7] == b"\x7fELF\x02\x01\x01" and data[16:20] == b"\x03\0\x3e\0",
            "Ubuntu x86-64 ELF 형식을 확인하세요.")
    offset, = unpack_from("<Q", data, 40)
    width, count = unpack_from("<HH", data, 58)
    require(width == 64 and 0 < count <= 4096 and offset + width * count <= len(data),
            "ELF 섹션 목록을 확인하세요.")
    sections = [unpack_from("<IIQQQQIIQQ", data, offset + i * width) for i in range(count)]
    names, defined = [], []
    symbols = tuple(name.encode("ascii") + b"\0" for name in samples)
    for kind, step in ((6, 16), (11, 24)):  # SHT_DYNAMIC / SHT_DYNSYM
        parts = [s for s in sections if s[1] == kind]
        require(len(parts) == 1 and parts[0][6] < count, "ELF 동적 섹션과 문자열 표를 확인하세요.")
        section = parts[0]
        linked = sections[section[6]]
        start, length = section[4:6]
        base, size = linked[4:6]
        require(linked[1] == 3 and base + size <= len(data) and start + length <= len(data)
                and section[9] == step and length % step == 0, "ELF 동적 항목 범위를 확인하세요.")
        strings = data[base:base + size]
        for pos in range(start, start + length, step):
            if kind == 6:
                tag, value = unpack_from("<qQ", data, pos)
                if tag == 0:
                    break
                if tag == 1:  # DT_NEEDED
                    names.append(_string(strings, value))
            else:
                index, info, _, location, _, size = unpack_from("<IBBHQQ", data, pos)
                if info == 0x12 and 0 < location < count and size:  # global function with a body
                    if strings.startswith(symbols, index):
                        defined.append(_string(strings, index))
    require(names, "ELF 의존 목록이 비어 있습니다.")
    return dict(format="ELF64 x86-64", source="DT_NEEDED", direct=sorted(names),
                defined_ffi_samples=sorted(defined))


def _contents(raw, prefix):
    """Verify every file's hash and length, including SBOMs and empty Python modules."""
    record = prefix + "RECORD"
    with ZipFile(BytesIO(raw)) as archive:
        files = wheels._members(archive)
        require(record in files and sum(f.file_size for f in files.values()) <= 32 * MIB,
                "wheel RECORD와 파일 크기를 확인하세요.")
        data = {name: archive.read(item) for name, item in files.items()}
    remaining = set(data)
    for name, pin, size in csv.reader(StringIO(data[record].decode("utf-8"))):
        require(name in remaining, "wheel RECORD의 중복 또는 추가 파일을 확인하세요.")
        remaining.remove(name)
        expected = "sha256=" + urlsafe_b64encode(sha256(data[name]).digest()).decode().rstrip("=")
        pair = ("", "") if name == record else (expected, str(len(data[name])))
        require((pin, size) == pair, "wheel RECORD와 원본이 다릅니다.")
    require(not remaining, "wheel RECORD에서 누락된 파일이 있습니다.")
    return data


def _sboms(contents, prefix, system, binary):
    def read(name):
        raw = contents[prefix + "sboms/" + name]
        obj = json.loads(raw, object_pairs_hook=wheels._unique)
        require(obj["bomFormat"] == "CycloneDX" and obj["specVersion"] == "1.5", "wheel 명세 형식을 확인하세요.")
        return obj["components"], digest(raw)

    (ssl,), ssl_pin = read("sbom.json")
    props = {p["name"]: p["value"] for p in ssl["properties"]}
    target = ("macos", "arm64") if system == "macos-arm64" else ("linux", "x86_64")
    versions = sorted(set(re.findall(rb"OpenSSL (\d+\.\d+\.\d+) ", binary)))
    require(ssl["name"] == "openssl" and versions == [ssl["version"].encode()]
            and (props["build:operating-system"], props["build:architecture"]) == target
            and "no-shared" in props["build:flags"].split(), "OpenSSL 빌드 명세와 파일 표시를 대조하세요.")
    components, rust_pin = read("cryptography-rust.cyclonedx.json")
    # Retain declared versions, checksums and expressions, not machine paths,
    # author contacts or the host's local source URIs.
    rows = [dict(name=c["name"], version=c["version"], scope=c["scope"],
                 licenses=c["licenses"], hashes=c.get("hashes", [])) for c in components]
    counts = dict(Counter(c["scope"] for c in rows))
    require(counts == {"required": 32, "excluded": 7}, "Rust 구성 명세의 범위를 확인하세요.")
    details = dict(openssl=dict(sbom_sha256=ssl_pin, version=ssl["version"], build=props,
                               source=ssl["externalReferences"], hashes=ssl["hashes"],
                               source_verified=False, binary_version_marker=True),
                   rust=dict(sbom_sha256=rust_pin, declared=counts))
    receipt = dict(schema="autograde.wheel-rust-declarations.v1", source_sha256=rust_pin,
                   platform=system, components=rows)
    return details, (json.dumps(receipt, indent=2, sort_keys=True) + "\n").encode()


def _row(item, system, raw, bundles, extra):
    name = item["name"]
    (component,), notices = _inspect_wheel(item["origin"], raw)
    require(all(item[k] == component[k] for k in ("name", "version", "evidence", "declared"))
            and sorted("notices/" + digest(t) + ".txt" for t in notices.values()) == item["notices"],
            "wheel과 검토 자료의 이름, 버전 또는 고지가 다릅니다.")
    prefix = f"{name}-{item['version']}.dist-info/"
    data = _contents(raw, prefix)
    (module,) = [key for key in data if key.endswith((".so", ".dylib", ".dll"))]
    binary = data[module]
    mac = system == "macos-arm64"
    native = _mach(binary) if mac else _elf(binary)
    native.update(member=module, sha256=digest(binary))
    info = BytesHeaderParser().parsebytes(data[prefix + "WHEEL"])
    meta = BytesHeaderParser().parsebytes(data[prefix + "METADATA"])
    sources = [s.split(", ", 1)[1] for s in meta.get_all("Project-URL") if s.lower().startswith("source")]
    record = dict(evidence=item["evidence"], files=[], bundles=bundles, platform=system,
                  record_sha256=digest(data[prefix + "RECORD"]), verified_files=len(data) - 1,
                  source_urls=sources, tags=info.get_all("Tag"), generators=info.get_all("Generator"),
                  native=native)
    if name == "cryptography":
        facts, document = _sboms(data, prefix, system, binary)
        key = f"rust-{system}.json"
        extra[key] = document
        record["files"].append(key)
        record.update(facts)
        record["summary"] = (f"{SYSTEMS[system]}에서 OpenSSL {facts['openssl']['version']}의 명세와 파일 속 버전 표시가 일치합니다. "
                             "Rust 명세에 필수 32개, 제외 7개가 선언됐습니다.")
        record["remaining"] = ("OpenSSL 원본 해시와 정적 링크 범위, Rust 구성별 배포 대상과 고지 원문을 확인하세요. "
                               "명세에 적힌 해시는 소스 파일과 대조하지 않았습니다.")
    elif mac:
        require("/usr/lib/libffi.dylib" in native["direct"], "Mac의 libffi 참조를 확인하세요.")
        record["summary"] = "Mac arm64에서 cffi 모듈이 시스템의 /usr/lib/libffi.dylib를 직접 참조합니다."
        record["remaining"] = "설치한 Mac의 실제 라이브러리 버전 및 모듈에 별도로 포함한 코드를 확인하세요."
    else:
        require(set(native["defined_ffi_samples"]) == SAMPLES and not any("libffi" in n for n in native["direct"]),
                "Ubuntu의 ffi 함수와 직접 참조를 확인하세요.")
        record["summary"] = ("Ubuntu x86-64에서 cffi 모듈 안에 ffi 함수 3개의 정의를 확인했습니다. "
                             "직접 참조 목록에는 libffi가 없습니다.")
        record["remaining"] = "제작자가 사용한 libffi 소스 버전과 파일별 고지 원문을 확인하세요."
    return record


def collect(review: Path, offline: Path, source: Path, *, release=pins.DEFAULT) -> tuple[list[dict], dict[str, bytes]]:
    """Recheck the eight occurrences before collapsing identical wheels across editions."""
    del source  # All evidence comes from the pinned transfer set.
    raw = transfer.local(review / "report.json", 2 * MIB)
    require(digest(raw) == pins.report_pin(release), f"{release} 검토 원본을 확인하세요.")
    report = json.loads(raw, object_pairs_hook=wheels._unique)
    items = [r for r in report["components"] if r["group"] == "python" and r["name"] in {"cffi", "cryptography"}]
    require(report["release"] == release and len(items) == 4, "네 가지 서버 wheel을 확인하세요.")
    rows, extra = [], {}
    for system, label in SYSTEMS.items():
        group = [r for r in items if sorted(r["targets"]) == sorted(f"{e} · {label}" for e in EDITIONS.values())]
        require(len(group) == 2 and {r["name"] for r in group} == {"cffi", "cryptography"}, "wheel 설치 범위를 확인하세요.")
        bundles, payloads = {}, {}
        for edition in EDITIONS:
            path = f"{edition}/{system}.zip"
            payload = transfer.local(offline / path, 128 * MIB)
            require(digest(payload) == report["dependency_archives"][path], "의존성 ZIP이 검토 원본과 다릅니다.")
            bundles[path] = digest(payload)
            with ZipFile(BytesIO(payload)) as archive:
                for item in group:
                    key = "wheels/" + item["origin"]
                    require(archive.namelist().count(key) == 1, "wheel 누락 또는 중복을 확인하세요.")
                    wheel = wheels._read(archive, archive.getinfo(key), 16 * MIB)
                    require(digest(wheel) == item["evidence"], "설치판의 wheel 해시를 확인하세요.")
                    payloads[item["name"]] = wheel
            del payload
        for item in group:
            rows.append(_row(item, system, payloads[item["name"]], bundles, extra))
    return rows, extra
