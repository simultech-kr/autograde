"""Read-only inputs for the standard 6e6e9655ee88 x86-64 two-boot trial.

Keep the ARM trial reproducible. Bind its two reviewed guest programs to
the AMD64 images in memory, leaving the portal and its installer unchanged.
The caller supplies the controller and seals the resulting input disk.
"""
from hashlib import sha256
from io import BytesIO
from pathlib import Path
import sys
from zipfile import ZipFile, ZipInfo

HERE = Path(__file__).resolve().parent
_paths = sys.path[:]
try:
    sys.path[:0] = [str(HERE), str(HERE.parents[2])]
    import check_boot_service as boot
    from scripts.build_ubuntu_boot import MEDIA
    from scripts.classroom_trial import GRADERS, IMAGES
    from scripts.portal_installer import arm_cache, field_cache
    from scripts.qa_files import _read, _require
finally:
    sys.path[:] = _paths

ARCH = "amd64"
CHECK = "Review the approved AMD64 boot inputs"
CACHE = "7f97682ceb27e27ca5369989b4536eb16cfd3ba28ebf22f79e409d3082428b3a"
TEMPLATES = {
    "boot_candidate.py": "be50812d4d15da0524a14163c448660c2d65d6ff80d33352b6d9877994e50280",
    "boot_lesson.py": "89051852b0418641279b6f15b2ec176bf5877f0372f497a3754a94f10f7d38f1",
    "offline_install_guest.py": "b11a6c3887192911338c65ec4c7159b4be482441d7901f3d7ca81c954c9841fc",
}


def _replace(text, old, new):
    _require(text.count(old) == 1, CHECK)
    return text.replace(old, new)


def _extractor():
    # Keep the guest filename for the shared controller. Omit the host-only
    # media reader. The extractor needs only the portable wheel layout and
    # the exact package digests, and verifies every file before extraction.
    source = boot.vm.checked(Path(arm_cache.__file__), CACHE).decode()
    headers = source[source.index("from contextlib"):source.index("PINS =")]
    check = source[source.index("def _check("):source.index("def payload(")]
    extract = source[source.index("def _members("):]
    pins = field_cache.PINS[ARCH]
    return (headers + f"PINS = {pins!r}\n\n\n" + check.replace("ARM64", "AMD64") + extract).encode()


def _guest(name, cache):
    source = boot.vm.checked(HERE / name, TEMPLATES[name]).decode()
    source = _replace(source, '"aarch64"', '"x86_64"')
    source = _replace(source, "ARM64", "AMD64")
    source = _replace(source, IMAGES["arm64"][:16] + "@sha256:", IMAGES[ARCH][:16] + "@sha256:")
    source = _replace(source, IMAGES["arm64"], IMAGES[ARCH])
    if name == "boot_candidate.py":
        source = _replace(source, GRADERS["arm64"], GRADERS[ARCH])
        source = _replace(source, CACHE, sha256(cache).hexdigest())
        # Only this disposable test driver gets a longer TCG time budget.
        source = _replace(source, "timeout=760", "timeout=3600")
        # Do not emit argv, captured output, passwords, or the profile.
        for command, label in (
            ('run(sys.executable, "-ISB", PORTAL, "--prepare", SETUP)', '"prepare"'),
            ('dependencies(temp / "cache")', '"dependencies"'),
            ('run(sys.executable, "-ISB", GRADER, operation)', '"grader " + operation'),
            ('answer = json.loads(run(*command, action, *options).splitlines()[-1])', 'action'),
            ('run(ROOT / ".venv/bin/python", "-IB", "-m", "pip", "check")', '"pip check"'),
            ('admin = runpy.run_path(str(HOME / "offline_install_guest.py"))["admin"]', '"init-admin"'),
        ):
            indent = " " * (8 if label in ('"grader " + operation', 'action') else 4)
            marker = f'print("[setup]", {label}, file=sys.stderr, flush=True)'
            source = _replace(source, command, marker + "\n" + indent + command)
    return source.encode()


def inputs(media: Path) -> dict[str, bytes]:
    """Return the verified payload except controller.py. Never execute media."""
    folder, pin, _ = MEDIA["6e6e9655ee88"]
    portal = "Autograde-Portal-standard.zip"
    kit = boot.installer.kit
    checker = media / ("Autograde-Ubuntu-Check-" + kit.RELEASE) / kit.app.PACKAGE.format(ARCH)
    with ZipFile(BytesIO(boot.vm.checked(checker, kit.PINS[ARCH], 160 << 20))) as bundle:
        grader = bundle.read("grader.pyz")
    _require(sha256(grader).hexdigest() == GRADERS[ARCH], CHECK)
    data = BytesIO()
    with ZipFile(data, "w") as archive:
        for name, body in sorted(field_cache.payload(media, ARCH).items()):
            archive.writestr(ZipInfo(name), body)
    cache = _extractor()
    payload = {
        portal: boot.vm.checked(media / folder / portal, pin, 16 << 20),
        "portal_boot.py": _read(boot.TOOLS / "portal_boot.py", 64 << 10),
        boot.SERVICE: _read(boot.TOOLS / boot.SERVICE, 4096),
        "offline_install_guest.py": boot.vm.checked(HERE / "offline_install_guest.py",
                                                   TEMPLATES["offline_install_guest.py"]),
        "arm_cache.py": cache, "grader.pyz": grader, "wheels-cache.zip": data.getvalue(),
        "boot_candidate.py": _guest("boot_candidate.py", cache),
        "boot_lesson.py": _guest("boot_lesson.py", cache),
    }
    for name, body in payload.items():
        if name.endswith(".py"):
            compile(body, name, "exec")
    return payload
