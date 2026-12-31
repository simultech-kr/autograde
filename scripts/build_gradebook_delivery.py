"""Prepare reviewed gradebook intake media. Signing and actual installation are separate steps."""
from importlib.util import module_from_spec
from pathlib import Path
import sys
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_assisted_delivery as previous, build_gradebook_update as kit
from scripts.assisted_delivery import guide, intake as old
from scripts.build_publication_install import _bundle
from scripts.build_web_maintenance import replace_once
from scripts.portal_update.gradebook_release import ARCHIVES, INSTALLERS
from scripts.qa_files import _read, _require

FOLDER = "Autograde-Portal-Intake-" + kit.LABEL
TOOL = previous.TOOL
ERROR = previous.ERROR
digest = previous.digest
maintenance = SimpleNamespace(kit=kit, pack=kit.pack)
CATALOG = "bacb1509a998bec4e0a9f67fcdfb4b7a1ab9916f787ab1d33e019c88495ae329"
SUMS = "e657a74c571b8690ad94a81806ad6e4b3070075c70f9d50ad9d1779a8bb3da97"
FILES = {
    kit.NAME: kit.PIN,
    "START.html": "1bfa94014b4813ee447a7ca028dd27092d00bdf449da2f00e98d6e10a86afbe9",
    "Mac.html": "7241742740675e514c57adf0c24868f4f449255ba6a06cee62144838c13736ae",
    "SHA256SUMS": "2c18e2e0c9e8e40c1c700b4ab596ad22798be1ad3097c71e0c47755cfccb2e5e",
}


def _private(module, pin):
    """Reuse the frozen implementation with private globals, even when serving both versions."""
    _require(digest(_read(Path(module.__file__), 64 << 10)) == pin, ERROR)
    instance = module_from_spec(module.__spec__)
    module.__spec__.loader.exec_module(instance)
    return instance


# No edits to either original release or its imported modules. Never import from delivery media.
intake = _private(old, "be22528ba8d026dea50e9035b91ae7008fe11f8cb0d20b14ae758c4b7f05d4e1")
intake.RELEASE = kit.LABEL
intake.REVIEW = "Autograde-Portal-Review-" + kit.LABEL
intake.PORTAL = Path(intake.REVIEW, "candidate", "portal")
intake.MAINTENANCE = kit.FOLDER
intake.ARCHIVE = kit.FOLDER + ".zip"
intake.SERVER_PINS = dict(ARCHIVES)
intake.CATALOG = CATALOG
intake.FILES = dict(FILES)

_engine = _private(previous, "0e7b51ff4ecc23555e226fa391670e9bc923a2a4972e6a2322174f2def8e7c09")
_engine.intake = intake
_engine.INSTALLERS = INSTALLERS
_engine.maintenance = maintenance
_engine.FOLDER = FOLDER


def _receiver():
    """Pin the independent receiver to these two server payloads and four maintenance files."""
    source = _read(Path(old.__file__), 64 << 10).decode()
    source = replace_once(source, old.RELEASE, intake.RELEASE)
    source = replace_once(source, old.CATALOG, intake.CATALOG)
    for edition in intake.EDITIONS:
        source = replace_once(source, old.SERVER_PINS[edition], intake.SERVER_PINS[edition])
    for key, pin in old.FILES.items():
        source = replace_once(source, pin, intake.FILES[key.replace(old.RELEASE, kit.LABEL)])
    return source.encode()


def _guide(tool_pin, manifest_pin):
    page = kit.versions(guide.render(tool_pin, manifest_pin))
    warning = "갱신 전에 새 백업과 복원 연습이 필요합니다."
    _require(page.count(warning) == 2, ERROR)
    return page.replace(warning, warning + " 성적표 복원 초안이 남으면 이전 프로그램으로 돌아갈 수 없습니다. "
                        "교수자가 불필요한 초안을 정리하세요. 복귀를 위해 점수를 공개하지 마세요.").encode()


def handout(media):
    raw = catalog(media)
    sources = {"guided_receive.py": "portal_installer/guided_receive.py",
               "verifier.py": "delivery_signature/verify.py", "receipt_io.py": "institution_receiving/receive.py",
               "installer_reader.py": "portal_installer/prepare.py"}
    modules = {key: _read(ROOT / "scripts" / path, 64 << 10) for key, path in sources.items()}
    modules["intake.py"] = _receiver()
    modules["__main__.py"] = f"from intake import main\nraise SystemExit(main({raw!r}))\n".encode()
    for name, data in modules.items():
        compile(data, name, "exec", dont_inherit=True)
    tool = _bundle(modules)
    files = {TOOL: tool, "delivery.json": raw, "START.html": _guide(digest(tool), digest(raw))}
    files["SHA256SUMS"] = "".join(f"{digest(files[name])}  {name}\n" for name in sorted(files)).encode()
    _require(digest(files["SHA256SUMS"]) == SUMS, ERROR)
    return files


_engine.handout = handout
artifact = _engine.artifact
catalog = _engine.catalog
compare = _engine.compare
publish = _engine.publish
bundle = _engine.bundle
issue = _engine.issue
main = _engine.main


if __name__ == "__main__":
    raise SystemExit(main())
