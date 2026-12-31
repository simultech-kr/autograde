"""Assemble the external R10.49.45 → R10.49.46 updater without modifying either issued server."""
from argparse import ArgumentParser
from hashlib import sha256
import os
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts.build_fast_classroom import ARCHIVES
from scripts.classroom_fast_upgrade import RELEASES, TRANSITION
from scripts.classroom_update_legacy import checked_source as checked, read_file
from scripts.build_transfer_update import bundle
from scripts.build_web_maintenance import replace_once

ARCHIVE = "Autograde-Python-Update-R10.49.46.zip"
ASSETS = ROOT / "scripts/fast_update"
# Reviewed, unmodified sources. Older packages and the issued .45/.46 servers
# keep their original bytes and their own independent compatibility policies.
PINS = {
    "deploy/upgrade_compatibility.py": "f4b1298ec568fc084ca83e695bd240cfa6ead55a241f522762d9200b46e13938",
    "deploy/upgrade_backup.py": "43cf5a607ce1602cc9aca29d9148f7e2866fd6a9594dd0446be0c974cda6b6ae",
    "deploy/upgrade_release.py": "5cfdf36cea86de4412c2795166ebabac0fd3e9eef58ea33a850f430fd6efcb4d",
    "classroom_bicycle_policy.py": "fbfade14b6e9f3f66e7f693a5c6312cb2984bfe18c6f7f871d96d00e1294eec0",
    "classroom_fast_upgrade.py": "8dafb812089f942788b1c8e319f39a7c78f5560501aa2a23a36f2869caf446f2",
}


def _backup(text):
    # The frozen checker runs in isolated Python with no adjacent imports.
    # Embed the reviewed, pure summary function before it enters main().
    guard = read_file(ASSETS / "preservation.py").decode()
    text = replace_once(text, "class CheckFailed(ValueError):", guard + "\n\nclass CheckFailed(ValueError):")
    text = replace_once(text, "        _compare(root, stage, manifest, *before[2])", """        _compare(root, stage, manifest, *before[2])
        try:
            summary = preservation(checks)
        except ValueError as exc:
            raise CheckFailed("backup_incomplete", str(exc)) from exc""")
    return replace_once(text, 'return {"verified": True, "snapshot_id":',
                        'return {"verified": True, "preservation": summary, "snapshot_id":')


def _switcher(text):
    # Retain all existing locks, pre/post backup checks, runtime checks and
    # crash-recovery ordering. Compare both receipts before the commit point.
    text = replace_once(text, "_server as _wheel_payload, check_compatibility,\n)",
                        "_server as _wheel_payload,\n)\nfrom upgrade_web import TRANSITION, check_compatibility")
    text = replace_once(text, "_SCHEMA_28_STEPS = {", """_SCHEMA_28_STEPS = {
    TRANSITION: ('R10.49.45 → R10.49.46', 'R10.49.45 기동과 스키마 28 확인'),""")
    text = replace_once(text, "return report['snapshot_id']", "return report['snapshot_id'], report['preservation']")
    return replace_once(text, "snapshot_id=snapshot, started=False,",
                        "snapshot_id=snapshot[0], preservation=snapshot[1], backup_checks=2, started=False,")


def install_tool(folder, *, releases=RELEASES, targets=ARCHIVES, render=None):
    """Share packaging and nested checksums while leaving the issued kit byte-identical."""
    def content(name, original):
        return original if render is None else render(name, original)

    if os.path.lexists(folder) or folder.absolute().parent != folder.parent.resolve(strict=True):
        raise ValueError("갱신 도구를 작성할 새 폴더가 필요합니다.")
    inputs = {key: checked(ROOT / "scripts" / key, digest).decode() for key, digest in PINS.items()}
    assets = {
        "upgrade_release.py": content("upgrade_release.py", _switcher(inputs["deploy/upgrade_release.py"])),
        "upgrade_backup.py": content("upgrade_backup.py", _backup(inputs["deploy/upgrade_backup.py"])),
        "upgrade_compatibility.py": inputs["deploy/upgrade_compatibility.py"],
        "upgrade_tree.py": inputs["classroom_bicycle_policy.py"],
        "upgrade_web.py": content("upgrade_web.py", inputs["classroom_fast_upgrade.py"]),
    }
    pins = {key: sha256(value.encode()).hexdigest() for key, value in sorted(assets.items())}
    launcher = content("maintain.py", read_file(ASSETS / "maintain.py").decode())
    for key, value in (("TOOLS", pins), ("MANIFESTS", releases), ("TARGET", targets)):
        launcher = replace_once(launcher, f"{key} = {{}}", f"{key} = {value!r}")
    contents = {f"scripts/deploy/{name}": text for name, text in assets.items()}
    contents["maintain.py"] = launcher
    guided = content("classroom.py", read_file(ASSETS / "classroom.py").decode())
    guided = replace_once(guided, "PINNED = {}", "PINNED = " + repr({"maintain.py": sha256(launcher.encode()).hexdigest()}))
    template = content("handoff.html", read_file(ASSETS / "handoff.html").decode())
    guided = replace_once(guided, 'TEMPLATE = ""', "TEMPLATE = " + repr(template))
    guard = read_file(ASSETS / "preservation.py").decode()
    contents["classroom.py"] = replace_once(guided, "class Stop(Exception):", guard + "\n\nclass Stop(Exception):")
    for name, text in contents.items():
        compile(text, name, "exec")
    folder.mkdir(mode=0o700)
    for name, text in contents.items():
        path = folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(text.encode())


def build(server, output):
    def assemble(folder):
        install_tool(folder)
        (folder / "START.html").write_bytes(read_file(ASSETS / "START.html"))

    return bundle(server, output, installer=assemble, targets=ARCHIVES, filename=ARCHIVE,
                  guide=ASSETS / "README.md")


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--server", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        print(build(args.server, args.output), args.output.name, sep="  ")
    except (OSError, ValueError) as error:
        parser.error(str(error))
