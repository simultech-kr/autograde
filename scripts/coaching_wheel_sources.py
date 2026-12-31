"""Reconcile the four .32 native wheels with the offline .29 notice collection.

All binary inspection follows authentication of the containing archive and
wheel. Never load a library, execute the comparison tool or fetch a source.
"""
from __future__ import annotations

from html import escape
from io import BytesIO
import json
import os
from pathlib import Path
from struct import unpack_from
from zipfile import ZipFile

from scripts import institution_wheel_lineage as lineage
from scripts import receipt_python_notices as prior
from scripts import school_comparison as comparison
from scripts.build_coaching_classroom import COMPARISON, RELEASE
from scripts.institution_inventory import encode
from scripts.institution_packages import EDITIONS, SYSTEMS, MIB, _inspect_wheel, digest, require

SUPPLEMENT = "9217a9e94af3a24835f0590985fe30d5818383b1c95faaf1785792aa0727754c"
TARGETS = "review-targets.json"
TOOL = "Autograde-Compare.pyz"


def _installed(data, name, reference):
    # pip regenerates RECORD. _contents has already checked its complete contents.
    observed = {k: [name, len(v), digest(v)] for k, v in data.items() if not k.endswith(".dist-info/RECORD")}
    expected = {k: v for k, v in reference.items() if v[0] == name}
    require(observed and observed == expected, f"{name} 설치 기준 파일과 wheel 원본이 다릅니다.")
    return len(observed)


def _wheels(classroom, deps, report):
    tool = prior.checked(classroom / TOOL, COMPARISON[TOOL], 2 * MIB)
    rows = [r for r in report["components"] if r["group"] == "python"]
    require(len(rows) == 4 and report["release"] == RELEASE, "네 가지 Python 검토 대상을 확인하세요.")
    wheels, transfers = {}, {}
    for system in SYSTEMS:
        targets = sorted(f"{ed}/{system}" for ed in EDITIONS)
        pair = [r for r in rows if r["targets"] == targets]
        require(len(pair) == 2 and {r["name"] for r in pair} == {"cffi", "cryptography"},
                "검토할 wheel의 설치판을 확인하세요.")
        for target in targets:
            edition = target.split("/")[0]
            ref = comparison.reference(BytesIO(tool), edition, system)
            require(ref["release"] == RELEASE and ref["kit"] == report["kits"][edition]
                    and ref["report_sha256"] == COMPARISON[TARGETS], "설치 기준과 검토 대상이 다릅니다.")
            transfers[target] = ref["transfer"]
            payload = prior.checked(deps / (target + ".zip"), ref["transfer"], 112 * MIB)
            with ZipFile(BytesIO(payload)) as archive:
                for r in pair:
                    name, key = r["name"], "wheels/" + r["origin"]
                    (entry,) = [x for x in ref["review"] if x["group"] == "python" and x["name"] == name]
                    require(r["status"] == entry["status"] == "pending" and r["review_required"] is True
                            and archive.namelist().count(key) == 1, "wheel 검토 상태와 파일 개수를 확인하세요.")
                    raw = archive.read(key)
                    require(digest(raw) == entry["evidence"] == r["evidence"], "wheel 지문이 다릅니다.")
                    data = lineage._contents(raw, f"{name}-{r['version']}.dist-info/")
                    count = _installed(data, name, ref["roots"][comparison.PYTHON])
                    wheels[name, system] = (r, raw, count)
            del payload
    return wheels, transfers


def _mac_imports(binary):
    """Associate undefined external symbols with the Mach-O library ordinal."""
    # _mach validates command bounds before this walk of the pinned arm64 module.
    count, = unpack_from("<I", binary, 16)
    pos, libraries, tables = 32, [], []
    for _ in range(count):
        kind, width = unpack_from("<II", binary, pos)
        if kind == 12:  # LC_LOAD_DYLIB
            offset, = unpack_from("<I", binary, pos + 8)
            libraries.append(lineage._string(binary, pos + offset))
        elif kind == 2:  # LC_SYMTAB
            tables.append(unpack_from("<IIII", binary, pos + 8))
        pos += width
    (start, entries, base, size), = tables
    require(start + entries * 16 <= len(binary) and base + size <= len(binary), "Mac 심볼 표의 범위를 확인하세요.")
    strings = binary[base:base + size]
    ordinal = libraries.index("/usr/lib/libffi.dylib") + 1
    symbols = []
    for i in range(entries):
        index, kind, section, desc, _ = unpack_from("<IBBHQ", binary, start + i * 16)
        if kind == 1 and not section and desc >> 8 == ordinal:  # N_EXT | N_UNDF
            symbols.append(lineage._string(strings, index))
    require(len(symbols) == 18 and all(s.startswith("_ffi_") for s in symbols),
            "Mac 시스템 libffi 심볼을 확인하세요.")
    return sorted(symbols)


def _elf_files(binary):
    """Read ELF STT_FILE basenames, avoiding arbitrary substrings in the binary."""
    offset, = unpack_from("<Q", binary, 40)
    count, = unpack_from("<H", binary, 60)
    sections = [unpack_from("<IIQQQQIIQQ", binary, offset + i * 64) for i in range(count)]
    table, = [s for s in sections if s[1] == 2]  # SHT_SYMTAB
    require(table[6] < count and table[9] == 24 and table[5] % 24 == 0 and table[4] + table[5] <= len(binary),
            "Ubuntu 심볼 표의 범위를 확인하세요.")
    base, size = sections[table[6]][4:6]
    require(sections[table[6]][1] == 3 and base + size <= len(binary), "Ubuntu 문자열 표의 범위를 확인하세요.")
    strings = binary[base:base + size]
    names = set()
    for pos in range(table[4], table[4] + table[5], table[9]):
        index, kind = unpack_from("<IB", binary, pos)
        if kind == 4 and index:
            names.add(lineage._string(strings, index))
    return names


def _cffi(row, data, binary, receipt):
    hashes = {"src/" + k: digest(v) for k, v in data.items() if k.startswith("cffi/")}
    hashes["LICENSE"] = digest(data["cffi-2.1.1.dist-info/licenses/LICENSE"])
    require(hashes == receipt["source_members"] and receipt["producer_build_attested"] is False,
            "cffi 소스 대조 기록을 확인하세요.")
    if row["platform"] == "macos-arm64":
        row.update(libffi_imports=_mac_imports(binary),
                   finding="Mac 모듈이 시스템의 /usr/lib/libffi.dylib에서 가져오는 심볼 18개를 확인했습니다.",
                   remaining="설치할 Mac의 시스템 libffi 버전과 별도로 포함된 코드가 있는지 확인하세요.")
        return
    names = _elf_files(binary)
    candidates = [m for m in receipt["upstream_members"] if "notice" in m]
    matches = [m["notice"] for m in candidates if Path(m["member"]).name in names]
    functions = lineage._elf(binary, samples={prior.STATIC})["defined_ffi_samples"]
    require(functions == [receipt["linux_defined_function"]] and len(matches) == 6 and len(candidates) == 18
            and not any("libffi" in s for s in row["native"]["direct"]), "Ubuntu libffi 빌드 표시를 확인하세요.")
    row.update(defined_build_symbol=functions[0], matching_file_notices=matches,
               candidate_notices=[m["notice"] for m in candidates],
               finding="Ubuntu 모듈에 cffistatic_ffi_call 함수가 정의돼 있습니다. 심볼 표의 소스 파일명 6개가 "
                       "빌드 설정에 기록된 libffi 3.4.6의 고지 후보와 일치합니다.",
               remaining="제작자에게 실제 사용한 libffi 버전과 포함 파일을 확인하고 고지 후보 18건의 적용 범위를 검토하세요.")


def _crypto(row, data, binary, supplier):
    # Persist only counts for exact name-version source path segments. Never
    # publish the build machine's local paths or infer exclusion from absence.
    facts, _ = lineage._sboms(data, "cryptography-50.0.2.dist-info/", row["platform"], binary)
    markers = {}
    for c in supplier["components"]:
        if c["ecosystem"] == "cargo":
            key = f"{c['name']}-{c['version']}"
            count = binary.count(f"/{key}/src/".encode())
            if count:
                markers[key] = count
    require(len(markers) == 9 and facts["openssl"]["version"] == "4.0.3", "패키지의 버전 표시를 확인하세요.")
    row.update(openssl=facts["openssl"], rust_source_markers=markers, sboms=supplier["wheel_bindings"][row["platform"]]["sboms"],
               notices=sorted(supplier["documents"]),
               finding=f"{SYSTEMS[row['platform']]} 모듈에서 OpenSSL 4.0.3 표시와 Rust 패키지 9개의 이름·버전이 "
                       "담긴 소스 경로를 확인했습니다. 공급자 명세 41개 항목과 고지 원문 65건을 대조했습니다.",
               remaining="소스 경로 표시만으로 포함 여부를 판정할 수 없습니다. 실제 링크 범위와 구성별 고지 조건을 확인하세요.")


def collect(classroom: Path, previous: Path, deps: Path) -> dict[str, bytes]:
    """Return a self-contained, offline evidence tree relative to wheels/."""
    classroom, previous, deps = (Path(os.path.abspath(p)) for p in (classroom, previous, deps))
    report = json.loads(prior.checked(classroom / TARGETS, COMPARISON[TARGETS]))
    wheels, transfers = _wheels(classroom, deps, report)
    server = previous / "server"
    raw = prior.checked(server / "supplements/python-notices.zip", SUPPLEMENT, 2 * MIB)
    files, items = {}, []
    sources = prior._supplier({s: wheels["cryptography", s][1] for s in SYSTEMS}, server / "native/sources", files)
    supplier = json.loads(files[sources["receipt"]])
    with ZipFile(BytesIO(raw)) as supplement:
        receipt = json.loads(supplement.read("report.json"))
        require(sources == receipt["supplier"] and receipt["release"] == "R10.49.28",
                "이전 Python 공급자 자료를 확인하세요.")
        for m in receipt["cffi"]["upstream_members"]:
            if "notice" in m:
                files[m["notice"]] = supplement.read(m["notice"])
                require(digest(files[m["notice"]]) == m["notice_sha256"], "libffi 고지 원문을 확인하세요.")
        for (name, system), (target, wheel, count) in sorted(wheels.items()):
            (component,), texts = _inspect_wheel(target["origin"], wheel)
            old = receipt["wheels"][target["evidence"]]
            require(all(target[k] == component[k] == old["wheel"][k] for k in ("name", "version", "origin", "evidence"))
                    and sorted(old["targets"]) == target["targets"] and old["wheel"]["record_files"] == count,
                    "현재 설치판과 이전 검토 대상이 다릅니다.")
            files.update(texts)
            prefix = f"{name}-{target['version']}.dist-info/"
            data = lineage._contents(wheel, prefix)
            module, = [k for k in data if k.endswith(".so")]
            binary = data[module]
            native = lineage._mach(binary) if system == "macos-arm64" else lineage._elf(binary)
            native.update(member=module, sha256=digest(binary))
            require(native == old["native"]["native"], "네이티브 모듈과 기존 지문을 확인하세요.")
            row = dict(target, platform=system, page=f"START.html#{name}-{system}", native=native,
                       declared=component["declared"], notices=sorted(texts), wheel_notices=sorted(texts),
                       files_per_target=count, record_sha256=digest(data[prefix + "RECORD"]))
            if name == "cffi":
                _cffi(row, data, binary, receipt["cffi"])
            else:
                _crypto(row, data, binary, supplier)
            items.append(row)
        require(all(supplement.read(k) == v and digest(v) == receipt["documents"][k] for k, v in files.items()),
                "검토 원문과 공급자 기록이 다릅니다.")
    index = dict(schema="autograde.coaching-wheel-sources.v1", release=RELEASE, items=items,
                 comparison=COMPARISON, transfers=transfers, supplement_sha256=SUPPLEMENT,
                 cffi=receipt["cffi"], cffi_inputs=receipt["sources"], supplier=sources,
                 redistribution_approved=False, production_approved=False, license_review_complete=False,
                 documents={k: digest(v) for k, v in files.items()})
    files["index.json"] = encode(index)
    files["START.html"] = _page(items, supplier)
    return files


def _links(paths):
    return " ".join(f'<a href="{escape(p)}">{escape(Path(p).name)}</a>' for p in paths)


def _page(items, supplier):
    cards = []
    for row in items:
        details = ""
        if "libffi_imports" in row:
            details = "<p>" + escape(", ".join(row["libffi_imports"])) + "</p>"
        if "matching_file_notices" in row:
            details = "<p>파일명이 일치한 고지 후보<br>" + _links(row["matching_file_notices"]) + "</p>"
            details += "<p>전체 후보는 저장소 고지와 파일별 머리말을 포함합니다.</p>" + _links(row["candidate_notices"])
        if "rust_source_markers" in row:
            details = "<p>버전이 표시된 Rust 패키지<br>" + escape(", ".join(row["rust_source_markers"])) + "</p>"
            details += '<a href="#sources">구성별 고지 원문 열기</a>'
        cards.append(f"""<article id="{row['page'].split('#')[1]}">
<h2>{row['name']} {row['version']} · {SYSTEMS[row['platform']]}</h2>
<p>{row['finding']}</p><aside><strong>남은 검토</strong><br>{row['remaining']}</aside>
<p>{escape(row['declared'])} · {_links(row['wheel_notices'])}</p>
<p>설치판별 대조 파일 {row['files_per_target']}개 · 직접 참조 라이브러리<br>
<code>{escape(', '.join(row['native']['direct']))}</code></p>{details}</article>""")
    labels = {"required": "필수", "excluded": "제외", "unspecified": "미지정"}
    rows = "".join(f'<li>{escape(r["name"])} {escape(r["version"])} · {labels[r["scope"]]}<br>'
                   f'{_links(r["notices"])}</li>' for r in supplier["components"])
    return f"""<!doctype html><html lang="ko"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'">
<title>Python 서버 설치 파일 검토 · Autograde</title>
<style>body{{margin:auto;padding:2rem 5vw;max-width:58rem;font:1rem/1.65 system-ui,sans-serif;
color:#173541;background:#f4f7fa;overflow-wrap:anywhere;word-break:keep-all}}
h1,h2{{line-height:1.35}}h2{{font-size:1.3rem;margin-top:0}}article,section{{background:white;padding:1.4rem;
border:1px solid #d6e3e7;border-radius:.7rem;margin:1.4rem 0}}article:target{{border-color:#007975}}
aside{{background:#fff7e5;border-left:4px solid #b5701c;padding:.7rem 1rem}}li{{margin-bottom:.7rem}}
a{{color:#055b91;text-underline-offset:.2em;display:inline-block;max-width:100%;margin-right:.6rem}}</style>
<main>Autograde · {RELEASE}<h1>Python 서버 설치 파일 검토</h1>
<p>표준판과 Google 선택판의 설치 기준을 오프라인 ZIP의 파일과 대조했습니다.
기관 PC의 설치 상태와 재배포 조건은 별도로 확인하세요. 네 건 모두 검토 중입니다.</p>
<a href="index.json">파일별 근거와 SHA-256</a>{''.join(cards)}
<section id="sources"><h2>cryptography 구성별 고지 원문</h2>
<p>공급자 명세의 필수 33건, 제외 7건, 미지정 1건을 구분했습니다. 두 운영체제에서 같은 원문을 사용합니다.
기존 소스 배포본 34개의 대조 기록과 고지 파일을 확인했습니다. 소스 압축 파일은 이번에 다시 검사하지 않았습니다.</p>
<a href="native-sources.json">공급자 명세와 소스 대조 기록</a><ol>{rows}</ol></section></main></html>""".encode()
