"""Version-specific supplier evidence for the six institutional packages and updater."""
from argparse import ArgumentParser
from base64 import b64encode
from io import BytesIO
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from zipfile import BadZipFile, ZIP_DEFLATED, ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.build_compact_portal import archive, encode, sums
from scripts.build_portal_components import check
from scripts.institution_packages import digest, require
from scripts.institution_receiving import receive
from scripts.portal_followup import arm_node, arm_wheels, dossier, npm_origins, registry, responses
from scripts.portal_intake import catalog, notices
from scripts.portal_followup.releases import BOARDS, for_number

HERE = ROOT / "scripts/portal_followup"
INDEX_PIN = "43d09cb7bdeb5e15b72fe4c71cda9c30ab86da1108e48f278f43e9ddf46b6842"
NAME = "Autograde-Sources-R10.49.53.zip"
INDEX_PIN54 = "39dc058874743dc6f80b80aa7b31d43ca8c74f774374e0a33a6266f7a05f69d6"
INDEX_PIN55 = "a5d5e02729d67b01802fbb40b86640c033e24e024c518366b97d1232d7a295ce"
INDEX_PIN56 = "f73c00db5e9d3050015f9b8b64c4603cb63b3a8f029b69f02c537689d283c588"
INDEX_PIN57 = "6b34efa0996062e8d84956c0850ce715d43ce9e056eafaed506d11a2e1c8260a"
INDEX_PIN58 = "a06ef8e1929b0e6a1eac8f1c6286cea34f47b213aa19413727c97b802910f333"
INDEX_PIN59 = "cf99a7a63454aa786dc43bcd60501b048ce05804dbc57178ff8489594b84df97"
INDEX_PIN60 = "d9e9f404b84e17740fd24784b3a5ad1539a03c5f0d050f3911967c51c27075fe"
INDEX_PIN61 = "981c4068e963757a1ff46d094be79e73b6cbbeab74967dcc2fff4ae5a72b4ac6"


def index_pin(number):
    for_number(number)
    return {53: INDEX_PIN, 54: INDEX_PIN54, 55: INDEX_PIN55, 56: INDEX_PIN56, 57: INDEX_PIN57,
            58: INDEX_PIN58, 59: INDEX_PIN59, 60: INDEX_PIN60, 61: INDEX_PIN61}[number]


def archive_name(number):
    return f"Autograde-Sources-{for_number(number).version}.zip"


def _readme(number):
    note = (HERE / "README.md").read_text(encoding="utf-8").replace("R10.49.53", for_number(number).version)
    if number >= 54:
        note += "\n" + (HERE / "worklist.md").read_text(encoding="utf-8")
    if number in (55, 56, 57, 58, 59, 60, 61):
        old = "변경 파일 두 개와 RECORD"
        require(note.count(old) == 1, "자체 서버 변경 안내를 확인하세요.")
        note = note.replace(old, {55: "변경 파일 5개, 추가 파일 1개와 RECORD",
                                  56: "변경 파일 7개와 RECORD",
                                  57: "변경 파일 11개, 추가 파일 1개와 METADATA의 로그아웃 안내 및 RECORD",
                                  58: "변경 파일 17개, 추가 파일 2개와 RECORD",
                                  59: "변경 파일 3개와 RECORD",
                                  60: "변경 파일 25개, 추가 파일 3개와 RECORD",
                                  61: "변경 파일 22개, 추가 파일 4개와 RECORD"}[number])
    return note.encode()


def render(doc, status, *, number=53, technical=None):
    # The JSON is inert. Only the pinned script can create DOM nodes.
    board = for_number(number)
    template = (HERE / "sources.html").read_text(encoding="utf-8").replace("R10.49.53", board.version)
    sections = {"__WORKLIST__": "worklist.js", "__WORKSTYLE__": "worklist.css"}
    # Omit the extension points entirely in the preserved R10.49.53 HTML.
    hooks = {
        "__CASE_FILTER__": "if(mode==='cases' && workFilters.has(token))return workFilters.get(token)(r);",
        "__EXPORT_ROWS__": "offerExport(rows);" + ("offerMemos(rows);" if technical is not None else ""),
        "__CASE_TOOLS__": "caseFiles(r);",
        "__BRIEF_INTRO__": "if(mode==='cases')" + ("technicalIntro();" if technical is not None else "briefIntro();"),
    }
    for marker, hook in hooks.items():
        require(template.count(marker) == 1, "작업표 연결을 확인하세요.")
        template = template.replace(marker, hook if number >= 54 else "")
    for marker, hook in {
        "__TECH_BIND__": ", technical",
        "__TECH_SEARCH__": ",technical[r.id]?.summary,technical[r.id]?.remaining",
        "__TECH_SUMMARY__": "technical[r.id].summary||",
        "__TECH_DETAIL__": "technicalSection(r);",
    }.items():
        require(template.count(marker) == 1, "기술 근거 표시 위치를 확인하세요.")
        template = template.replace(marker, hook if technical is not None else "")
    if technical is not None:
        template = template.replace("heading('남은 확인 사항');note(extra?.remaining||r.remaining);",
                                    "heading('기존 요청서의 확인 사항');note(extra?.remaining||r.remaining);")
        template = template.replace("새 근거 10건", "이전 추가 조사 10건").replace("?'새 근거':", "?'이전 조사':")
    for marker, path in sections.items():
        require(template.count(marker) == 1, "작업표 화면을 확인하세요.")
        content = (HERE / path).read_text(encoding="utf-8") if number >= 54 else ""
        if number >= 55 and path == "worklist.js":
            # The .54 board has no added members. Preserve its exact verified JS.
            anchor = " const changes=node('ul');"
            require(content.count(anchor) == 1, "자체 서버의 변경 목록 위치를 확인하세요.")
            content = content.replace(anchor, (HERE / "added.js").read_text(encoding="utf-8") + anchor)
        if technical is not None:
            require(number in (56, 57, 58, 59, 60) and digest(doc) == index_pin(number), "기술 자료 대상 판을 확인하세요.")
            suffix = "js" if path == "worklist.js" else "css"
            content += "\n" + (HERE.parent / "portal_provenance" / f"board.{suffix}").read_text(encoding="utf-8")
        template = template.replace(marker, content)
    model = {"index": json.loads(doc), "status": status}
    if technical is not None:
        # Retain the signed response target unchanged. The overlay is presentation data only.
        model["technical"] = technical
    content = encode(model)
    footer = ('<a href="status.json">검토 상태</a>' if status is not None else
              '<a href="README.md">사용 안내</a>')
    require(template.count("__FOOTER__") == 1, "하단 메뉴를 확인하세요.")
    template = template.replace("__FOOTER__", footer)
    for label in ("style", "script"):
        code, = re.findall(f"<{label}>(.*?)</{label}>", template, re.S)
        template = template.replace(f"__{label.upper()}__", b64encode(bytes.fromhex(digest(code.encode()))).decode())
    require(template.count("__DATA__") == 1, "배포 자료 화면을 확인하세요.")
    return template.replace("__DATA__", b64encode(content).decode()).encode()


def data(media, cache, *, number=53):
    files = dossier.collect(media, cache, number=number)
    require(digest(files["index.json"]) == index_pin(number), "실제 출처·대상·시험 근거가 발행 목록과 다릅니다.")
    return files


def publish(output, source, files, verify):
    if verify:
        check(output, files)
        return
    with receive.destination(output, source) as stage:
        for name, body in sorted(files.items()):
            path = stage / name
            require(path.is_relative_to(stage) and ".." not in path.parts, "출력 경로를 확인하세요.")
            path.parent.mkdir(mode=0o700, exist_ok=True, parents=True)
            receive._write(path, body)
        check(stage, files)


def build(media, cache, output, verify=False, *, number=53):
    board, name = for_number(number), archive_name(number)
    root, inp = media.resolve(strict=True), cache.resolve(strict=True)
    output = output.absolute()
    inputs = {number, max(53, number - 1)}
    sources = {catalog.source(root, filename, n).parent for n in inputs for filename in catalog.names(n)}
    sources.update(root / for_number(n).review for n in inputs)
    review = root / board.review
    require(not any(output.resolve().is_relative_to(path) for path in sources | {inp, review}),
            "출처 원본과 다른 폴더를 선택하세요.")
    files = data(root, inp, number=number)
    raw = files["index.json"]
    doc = json.loads(raw)
    files["START.html"] = render(raw, None, number=number)
    files["README.md"] = _readme(number)
    files["SHA256SUMS"] = sums({name: digest(value) for name, value in files.items()})
    files[name] = archive(files)
    publish(output, review, files, verify)
    return dict(release=board.version, archive=name, sha256=digest(files[name]), size=len(files[name]),
                index_sha256=index_pin(number), checked=verify, summary=doc["summary"], **notices.FLAGS)


def contents(raw, *, number=53):
    """Read a bounded ZIP into memory. Its entries never determine local paths."""
    with ZipFile(BytesIO(raw)) as z:
        entries = z.infolist()
        require(len(entries) <= 1024 and len(entries) == len(set(z.namelist()))
                and all(f.compress_type == ZIP_DEFLATED and not f.flag_bits & 1
                        and f.external_attr >> 16 == 0o100600 for f in entries)
                and sum(f.file_size for f in entries) <= 24 << 20, "검토 ZIP 구조가 다릅니다.")
        index = z.read("index.json")
        require(digest(index) == index_pin(number), "검토 목록이 다릅니다.")
        pins = json.loads(index)["files"]
        require(set(z.namelist()) == set(pins) | {"index.json", "START.html", "README.md", "SHA256SUMS"},
                "검토 ZIP 목록이 다릅니다.")
        files = {name: z.read(name) for name in pins}
        require(all(digest(v) == pins[k] for k, v in files.items()), "근거 원문이 다릅니다.")
        files["index.json"] = index
        files["README.md"] = _readme(number)
        files["START.html"] = render(index, None, number=number)
        files["SHA256SUMS"] = sums({k: digest(v) for k, v in files.items()})
        for name in ("README.md", "START.html", "SHA256SUMS"):
            require(z.read(name) == files[name], f"검토 화면·안내·지문이 다릅니다. {name}")
        return files


def audit(media, kit, sha256, unpacked=None, *, number=53):
    """Run the distributor check without a build cache or any network fetch."""
    require(re.fullmatch("[0-9a-f]{64}", sha256), "별도 경로로 확인한 검토 ZIP의 SHA-256을 지정하세요.")
    raw = notices._checked(kit.absolute(), sha256, 8 << 20)
    board, name = for_number(number), archive_name(number)
    files = contents(raw, number=number)
    if unpacked is not None:
        folder = unpacked.absolute()
        with_zip = {name: raw} if kit.absolute() == folder / name else {}
        check(folder, {**files, **with_zip})

    def read_record(name, pin, limit):
        data = files["registry/" + name]
        require(len(data) <= limit and digest(data) == pin, "배포처 기록이 고정한 원본과 다릅니다.")
        return data

    root = media.resolve(strict=True)
    doc = json.loads(files["index.json"])
    packages, _ = registry.audit_records(root, read_record, number=number)
    require(encode(packages) == encode(doc["packages"]), "실제 패키지 대조 결과가 다릅니다.")
    # Recheck the seventh delivery as well. It does not contain the package archives.
    update = catalog.update(number)
    notices._checked(catalog.source(root, update, number), catalog.expected(number)[update], 32 << 20)
    return dict(release=board.version, archive=name, sha256=sha256, index_sha256=index_pin(number),
                checked=True, unpacked_checked=unpacked is not None, records=len(doc["files"]),
                deliveries=len(doc["profiles"]), summary=doc["summary"], **notices.FLAGS)


def report(kit, output, batches, *, number=53):
    """Render a private status snapshot separate from the archival evidence.

    Only pre-validated filenames and bytes from the immutable index are included.
    No correspondence, keys, local paths or supplier-chosen names are copied.
    """
    root = kit.resolve(strict=True)
    require(root == kit.absolute() and batches and not output.resolve().is_relative_to(root)
            and not any(output.resolve().is_relative_to(Path(folder).resolve()) for folder, _, _ in batches),
            "확인할 서명 묶음과 검토 키트 밖의 새 출력 경로를 선택하세요.")
    index = root / "index.json"
    status = responses.status(index, index_pin(number), batches)
    raw = notices._checked(index, index_pin(number), 4 << 20)
    files = {key: notices._checked(root / key, pin, 16 << 20)
             for key, pin in json.loads(raw)["files"].items()}
    files.update({"index.json": raw, "status.json": encode(status), "START.html": render(raw, status, number=number)})
    files["SHA256SUMS"] = sums({k: digest(v) for k, v in files.items()})
    publish(output.absolute(), root, files, False)
    return dict(release=for_number(number).version, index_sha256=index_pin(number), verified_batches=status["verified_batches"],
                pending=len(status["pending"]), status_sha256=digest(files["status.json"]), **notices.FLAGS)


def acquire(media, cache, node, sigstore, *, number=53):
    """Explicit online step, always in an empty private staging area."""
    with receive.destination(cache.absolute(), media.resolve(strict=True)) as stage:
        registry.fetch(media.resolve(strict=True), stage / "registry", number=number)
        directory = stage / "arm-wheels"
        directory.mkdir(mode=0o700)
        for file, (url, pin) in arm_wheels.INPUTS.items():
            raw = registry._download(url)
            require(digest(raw) == pin, "원본 파일이 달라졌습니다. " + file)
            receive._write(directory / file, raw)
        npm_origins.acquire(stage / "npm-origins")
        arm_node.fetch(stage / "arm-node", node, sigstore)
        data(media.resolve(strict=True), stage, number=number)
    return dict(release=for_number(number).version, input_verified=True, index_sha256=index_pin(number), **notices.FLAGS)


def main(argv=None):
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    for action in ("fetch", "build", "report", "audit"):
        cmd = actions.add_parser(action, allow_abbrev=False)
        cmd.add_argument("--release", dest="number", type=int, choices=sorted(BOARDS), default=53,
                         help="Select the pinned review board (default: 53)")
        if action == "audit":
            cmd.add_argument("--media", required=True, type=Path)
            cmd.add_argument("--kit", required=True, type=Path, help="Original sources ZIP")
            cmd.add_argument("--sha256", required=True, help="Separately obtained ZIP digest")
            cmd.add_argument("--unpacked", type=Path, help="Also verify this unpacked directory")
            continue
        if action == "report":
            cmd.add_argument("--kit", required=True, type=Path)
            cmd.add_argument("--batch", nargs=3, metavar=("DIR", "PUBLIC_KEY", "FINGERPRINT"),
                             required=True, action="append")
        else:
            cmd.add_argument("--media", required=True, type=Path)
            cmd.add_argument("--cache", required=True, type=Path)
        if action == "fetch":
            cmd.add_argument("--node", required=True, type=Path)
            cmd.add_argument("--sigstore", required=True, type=Path)
        else:
            cmd.add_argument("--output", required=True, type=Path)
        if action == "build":
            cmd.add_argument("--check", action="store_true", dest="verify")
    options = vars(parser.parse_args(argv))
    action = options.pop("command")
    if action == "report":
        options["batches"] = options.pop("batch")
    os.umask(0o077)
    try:
        result = {"fetch": acquire, "build": build, "report": report, "audit": audit}[action](**options)
    except ImportError:
        parser.exit(1, "검증 도구용 가상환경과 의존성을 확인하세요.\n")
    except (ValueError, OSError, RuntimeError, TypeError, KeyError, BadZipFile, subprocess.SubprocessError) as exc:
        reason = str(exc) if type(exc) is ValueError else type(exc).__name__
        parser.exit(1, f"출처 자료 검사 중단 · {reason}\n")
    except Exception as exc:
        # Optional verification libraries may include request data in their errors.
        parser.exit(1, f"증명 검증 실패 · {type(exc).__name__}\n")
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
