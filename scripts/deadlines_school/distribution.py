"""One offline school handoff for the deadline release, without an intermediate receiver."""
from hashlib import sha256
from io import BytesIO
import json
from pathlib import Path
from zipfile import ZipFile

from scripts import build_deadlines_order as order, build_deadlines_opening as school
from scripts import build_offline_disclosure, build_school_dispatch, deadlines_components, deadlines_match
from scripts.build_gradebook_delivery import _private
from scripts.build_publication_install import _bundle
from scripts.build_web_maintenance import replace_once
from scripts.qa_files import _read, _require
from scripts.school_dispatch import receipt as original
from scripts.school_intake import desk
from scripts.school_ledger import gate

ROOT = Path(__file__).resolve().parents[2]
INDEX = ROOT / "docs/testing/assets/grade212/school.json"
VERSION = order.intake.RELEASE
PREVIOUS = original.VERSION
FOLDER = "Autograde-School-Intake-" + VERSION
ZIP = FOLDER + ".zip"
TOOL = "School-Intake.pyz"
ERROR = "학교용 수령 도구와 해당 버전의 설치본, 채점기, 기종별 고지를 확인하세요."
digest = order.digest

# Keep frozen suppliers usable for historical shipments in this interpreter.
receipt = _private(original, "f156a95f140518cacdf7f21a9693b6ecad1c9d3a27c3c1e8fbf8f4488edb61df")
receipt.VERSION, receipt.DESK, receipt.offline = VERSION, school.FOLDER, order.offline
receipt.io, receipt.trust, receipt.need = order.io, order.trust, order.offline.need
disclosure = _private(build_offline_disclosure, "2b23bf1d17e9feb16b21c88ff4035c5f82d37578f63844c8c3951483fde1c94f")
disclosure.history, disclosure.history_components, disclosure.order = deadlines_match, deadlines_components, order
disclosure.inventory, disclosure.installed_reference = deadlines_components.inventory, deadlines_match.installed_reference
disclosure.vips_inventory = deadlines_match.vips_inventory
disclosure.VERSION, disclosure.ERROR = VERSION, ERROR
kit = _private(build_school_dispatch, "fe7ccd514db8d8057d1ef1ea80e31079bd3f47eee9727e380d62b3cc9dbe358e")
kit.disclosure, kit.receipt, kit.order, kit.school = disclosure, receipt, order, school
kit.offline, kit.FOLDER, kit.TOOL, kit.ERROR = order.offline, FOLDER, TOOL, ERROR
_require(VERSION == school.RELEASE == deadlines_match.VERSION == deadlines_components.VERSION == "3d1ca87cd4ba"
         and PREVIOUS == "3405e7cc80d5" and receipt.DESK == "Autograde-School-" + VERSION, ERROR)


def review_pages(media):
    """Compute reviewed HTML from the installers alone. Never read school workspaces."""
    data = disclosure.inputs(media)
    pages = {}
    for edition in order.offline.LABELS:
        for target in order.offline.TARGETS:
            name = edition + "-" + target
            parts = disclosure.files(media, data, edition, target)
            expected = disclosure.installed_reference.reference(media, data["inv"], name)
            page = disclosure.render(parts, expected)
            pages[name] = receipt.item(page)
    _require(len(pages) == 6 and set(pages) == set(order.profiles()), ERROR)
    return pages


def review_sources(media):
    result = school.build(media, media / school.FOLDER, check=True)
    archive = _read(media / (school.FOLDER + ".zip"), 512 << 10)
    _require(result["zip_sha256"] == digest(archive) and result["production_approved"] is False, ERROR)
    graders = {}
    for arch in ("arm64", "amd64"):
        data = kit.school_grader.files(media, "ubuntu-" + arch)
        graders[arch] = {name: receipt.item(value) for name, value in data.items()}
        del data
    return dict(school=receipt.item(archive), entries=result["entries"], pages=review_pages(media),
                graders=graders, images=kit.school_grader.IMAGES)


def _templates():
    handoff = _read(kit.SOURCES / "start.html", 64 << 10).decode()
    handoff = replace_once(handoff, "수령 시 서버 목록, 오프라인 목록, 기관별 발급 명세의 서명과 파일을 대조했습니다.",
                           "학생별 마감판 " + VERSION + " · 서명 4개와 파일 11개를 확인했습니다. "
                           "상태 응답 이후 변경 통지를 받았다면 설치를 중지하세요.")
    welcome = _read(Path(desk.__file__).with_name("START.html"), 128 << 10).decode()
    welcome = replace_once(welcome, "학교 전산 담당자가 발급 상태를 확인하고 시험 서버에 설치할 자료를 준비합니다.",
                           "학생별 마감판 " + VERSION + " · 발급 상태를 확인하고 새 시험 서버에 설치할 자료를 준비합니다. "
                           "기존 수업이 있으면 여기서 멈추고 서버 갱신 절차를 확인하세요.")
    return handoff, welcome


def _contents(media, config):
    _require(media.is_absolute() and media.resolve(strict=True) == media, ERROR)
    config = json.loads(receipt.encode(config))
    body = order.handout(media)
    order.original.compare(media / order.FOLDER, body)
    base = _read(media / order.original.FOLDER / "delivery.json", 1 << 20)
    extra = body["offline.json"]
    _require(digest(base) == order.original.CATALOG and digest(extra) == order.CATALOG, ERROR)
    handoff, guide = _templates()
    with ZipFile(BytesIO(body[order.TOOL])) as source:
        modules = {name: source.read(name) for name in (
            "guided_receive.py", "installer_reader.py", "intake.py", "receipt_io.py", "verifier.py", "offline.py")}
    for name, path in (("dispatch.py", kit.SOURCES / "receipt.py"), ("gate.py", Path(gate.__file__)),
                       ("status.py", Path(gate.__file__).with_name("status.py")), ("desk.py", Path(desk.__file__))):
        modules[name] = _read(path, 64 << 10)
    # The shipment binds the actual PYZ the school executes. Repackaging even
    # identical code changes the digest and requires a newly signed shipment.
    modules["__main__.py"] = (
        "import sys\ntry:\n    from desk import main\n    from dispatch import read\n"
        "    from hashlib import sha256\n    from pathlib import Path\nexcept ImportError:\n"
        "    sys.exit('Python 3.12 전체 패키지와 학교용 확인 도구를 확인하세요.')\n"
        "try:\n    tool = sha256(read(Path(sys.argv[0]).absolute(), 512 << 10)).hexdigest()\n"
        "except (ValueError, OSError):\n    sys.exit('학교용 확인 도구의 경로와 권한을 확인하세요.')\n"
        f"raise SystemExit(main({base!r}, {extra!r}, {config!r}, {handoff!r}, tool))\n").encode()
    for name, raw in modules.items():
        compile(raw, name, "exec", dont_inherit=True)
    tool = _bundle(modules)
    _require(len(tool) <= 512 << 10, ERROR)
    files = {TOOL: tool, "START.html": replace_once(guide, "{{TOOL_SHA256}}", digest(tool)).encode()}
    files["SHA256SUMS"] = "".join(f"{digest(v)}  {k}\n" for k, v in sorted(files.items())).encode()
    return files, base, extra


def _archive(files):
    return _bundle({"tool/" + name: raw for name, raw in files.items()})


def reviewed(media, config):
    files, base, extra = _contents(media, config)
    raw = _archive(files)
    return dict(release=VERSION, profile=config, zip_sha256=digest(raw), zip_bytes=len(raw),
                catalog_sha256=digest(base), offline_sha256=digest(extra), guide_sha256=digest(files["START.html"]),
                tool_sha256=digest(files[TOOL]), includes_ledger=False, includes_order=False, **receipt.FLAGS)


INDEX_SHA = "42b6182a57fd4d5eba01d316da738cb7bf19f3ab7838fd0ed8b663b7b8fb1154"


def _index():
    raw = _read(INDEX, 32 << 10)
    _require(digest(raw) == INDEX_SHA, ERROR)
    return json.loads(raw, object_pairs_hook=order.trust._unique)


PIN = _index()["tool_sha256"]
RELEASE = VERSION


def payload(media):
    """Validate the actual local intake executable and the two unmodified catalogs."""
    index = _index()
    config = index["profile"]
    files, base, extra = _contents(media, config)
    raw = _archive(files)
    _require(index["zip_sha256"] == digest(raw) and index["zip_bytes"] == len(raw)
             and index["tool_sha256"] == digest(files[TOOL]) and index["guide_sha256"] == digest(files["START.html"])
             and config["school"]["sha256"] == school.ARCHIVE, ERROR)
    return files, raw, base, extra, config


def build(media, output, *, check=False, review=False):
    from tempfile import TemporaryDirectory
    import os

    _require(output.is_absolute() and output.resolve() == output and output.name == ZIP
             and not media.is_relative_to(output) and (not output.is_relative_to(media) or output.parent == media), ERROR)
    folder = output.with_suffix("")
    if review:
        config = review_sources(media)
        _require(receipt.encode(reviewed(media, config)) == _read(INDEX, 32 << 10), ERROR)
    files, raw, _, _, _ = payload(media)
    if not check:
        _require(not os.path.lexists(output) and not os.path.lexists(folder), ERROR)
        with TemporaryDirectory(dir=output.parent, prefix=".school-intake-") as tmp:
            work = Path(tmp)
            candidate = work / FOLDER
            candidate.mkdir(mode=0o700)
            for name, body in files.items():
                order.io._write(candidate / name, body)
            order.original.compare(candidate, files)
            order.io._write(work / ZIP, raw)
            _require(_read(work / ZIP, 1 << 20) == raw, ERROR)
            order.io._publish(candidate, folder)
            order.io._publish(work / ZIP, output)
    order.original.compare(folder, files)
    _require(_read(output, 1 << 20) == raw, ERROR)
    index = _index()
    return dict(ok=True, reviewed_sources=review, orders_created=0, **{k: v for k, v in index.items() if k != "profile"})


def _resolve(media):
    files, raw, base, extra, config = payload(media)
    order.original.compare(media / FOLDER, files)
    _require(_read(media / ZIP, 1 << 20) == raw, ERROR)
    return files[TOOL], config, base, extra


def inputs(media):
    tool, config, base, extra = _resolve(media)
    return base, extra, config, _templates()[0], digest(tool)


kit.inputs = _resolve
