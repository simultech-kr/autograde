"""Offline Ubuntu checkers for the Python 08ca712571a0 recovery release."""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_field_check as previous
from scripts.portal_update import retry_release
from scripts.qa_files import _read, _require

RELEASE = retry_release.COMMITS[2][:12]
FOLDER = "Autograde-Portal-Python-" + RELEASE
PINS = {"arm64": "a0742e828db33c5b10cef6d21c62449676186bf54b49c2cf9305e86b462abda6",
        "amd64": "136a60cd5c5bde4b1d9d2a100276ca62b9d6d3070709e4791d94718627dae409"}
WHEEL = "36162376565246adf73be929d889c98c27b87b146c8b37650d7233ed6a9b98f6"
REPORT = "scripts/portal_installer/field_report.py"
CACHE = "scripts/portal_installer/field_cache.py"
TEMPLATES = {
    "__main__.py": ("scripts/portal_installer/field_check.py",
                    "5d84b05a99ed55843c3a5b9ee5df00d98611f2af0cc1c86f7b3933957b9cc291"),
    REPORT: (REPORT, "868bba89293f3cfd0a381a5a6c8694d8565b0898365f1025668bb618cfbfa94a"),
    CACHE: (CACHE, "57f9ca4fd43083dda1f258db0780cb702b378ab553c08c735a59bf76d3f226e0"),
}


def _bind(name):
    """The report on the workstation and in the checker must use the same closed schema."""
    path, expected = TEMPLATES[name]
    raw = _read(ROOT / path, 1 << 20)
    _require(sha256(raw).hexdigest() == expected, "Review the frozen Ubuntu field template")
    if name == REPORT:
        old = previous.app.report
        pairs = {old._SOURCE: retry_release.COMMITS[2], old._WHEEL: WHEEL,
                 old._RELEASE["standard"]: "classroom-727d4f8070ea4308",
                 old._RELEASE["google"]: "classroom-5e01533c797da985",
                 "source_files=459": "source_files=461"}
        for ed, digest in old.PINS.items():
            _require(retry_release.INSTALLERS[ed, 1] == digest, "Review the previous installer release")
            pairs[digest] = retry_release.INSTALLERS[ed, 2]
        for key, value in pairs.items():
            _require(raw.count(key.encode()) == 1, "Check Ubuntu field release bindings")
            raw = raw.replace(key.encode(), value.encode())
    return raw.replace(previous.RELEASE.encode(), RELEASE.encode())


# Load only the pinned, local report template. No code is imported from user media.
report = ModuleType("retry_field_report")
exec(compile(_bind(REPORT), REPORT, "exec"), report.__dict__)
app = SimpleNamespace(report=report, PINS=report.PINS, LIMIT=previous.app.LIMIT,
                      PACKAGE=previous.app.PACKAGE, payload=previous.app.payload)


def build(media, arch):
    """Reuse the old CPU-specific cache and grader without unpacking either to disk."""
    _require(arch in PINS, "Unsupported architecture")
    source = media / ("Autograde-Ubuntu-Check-" + previous.RELEASE) / app.PACKAGE.format(arch)
    raw = _read(source, app.LIMIT)
    _require(sha256(raw).hexdigest() == previous.PINS[arch], "Review the original Ubuntu checker")
    output = BytesIO()
    with ZipFile(BytesIO(raw)) as old, ZipFile(output, "w") as new:
        changes = {}
        hashes = {}
        for key in old.namelist():
            if key.endswith(".py"):
                body = old.read(key)
                if key in TEMPLATES:
                    _require(sha256(body).hexdigest() == TEMPLATES[key][1], "Review original checker sources")
                    body = changes[key] = _bind(key)
                    compile(body, key, "exec")
                hashes[key] = sha256(body).hexdigest()
        _require(changes.keys() == TEMPLATES.keys(), "Missing checker source")
        changes["code.json"] = previous.app.trial._encode(hashes)
        for item in old.infolist():
            name = item.filename
            new.writestr(item, changes[name] if name in changes else old.read(name))
    result = output.getvalue()
    _require(len(result) <= app.LIMIT and app.payload(result)[0] == arch, "Review checker assets")
    return result


def metadata():
    return previous.metadata(version=RELEASE, pins=PINS, installers=app.PINS)


def check(media, directory):
    previous.check(media, directory, pins=PINS, folder=FOLDER, installers=app.PINS, description=metadata)


def publish(media, directory):
    previous.publish(media, directory, pins=PINS, assemble=build, description=metadata, verify=check)


if __name__ == "__main__":
    previous.main(verify=check, release=publish, description=__doc__)
