"""Build a standalone, single-transition updater for a reviewed pair of classroom snapshots."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import sys
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_fast_update as base
from scripts.build_operations_update import OperationsUpdate, section
from scripts.build_portal_update import TEMPLATES
from scripts.build_web_maintenance import replace_once
from scripts.classroom_maintenance import checked as exact_source
from scripts.classroom_update_legacy import checked_source as checked, read_file
from scripts.portal_update import connection_release, login_release, progress_release as release, retry_release, seat_release

ASSETS = ROOT / "scripts/portal_update"
NAME = "Autograde-Update-98d4db2c0858.pyz"
PROFILES = {release: "progress", login_release: "login", retry_release: "retry", seat_release: "seat",
            connection_release: "connection"}
# Older issuances must reproduce their original switcher. For the two
# first-admin installations, recovery cannot create a service lock on
# an untouched installation and interfere with setup-status.
FIRST_ADMIN_SWITCHER = "c00ac47502cae1711fb4b869ac921ec6f49a1d231dd293df942502d4e05d8929"
PREVIOUS = {login_release: release, retry_release: login_release}


class SnapshotEngine(OperationsUpdate):
    """Reuse only the reversible, hash-pinned transaction and offline checks.

    Internal 1/2 keys select manifests, never installed version strings.
    Recipes, storage, backup readers and dependencies are identical within
    a pair. The installed proxy is operator-owned, even if its sample changes.
    """

    def __post_init__(self):
        profile = self.release
        pairs = {(e, n) for e in ("standard", "google") for n in (1, 2)}
        if (profile not in PROFILES or self.guide is not None or (self.start, self.end) != (1, 2)
                or set(profile.COMMITS) != {1, 2}
                or any(not re.fullmatch("[a-f0-9]{40}", v) for v in profile.COMMITS.values())
                or set(profile.ARCHIVES) != {"standard", "google"}
                or len(profile.RELEASES) != 4 or set(profile.RELEASES.values()) != pairs
                or any(set(d) != pairs for d in (profile.PAYLOADS, profile.EXAMPLES, profile.INSTALLERS))
                or any(not re.fullmatch("[a-f0-9]{64}", value) for value in (
                    *profile.RELEASES, *profile.ARCHIVES.values(), *profile.PAYLOADS.values(),
                    *profile.EXAMPLES.values(), *profile.INSTALLERS.values()))):
            raise ValueError("검토된 표준판과 Google 연동판의 전환 목록을 확인하세요.")
        first, last = self.labels
        if (first == last or profile.TRANSITION != f"{PROFILES[profile]}-{first}-{last}"
                or profile.REVERSE != f"{PROFILES[profile]}-{last}-{first}"):
            raise ValueError("갱신·복귀 방향과 버전이 다릅니다.")
        if profile in PREVIOUS:
            previous = PREVIOUS[profile]
            for pin, (edition, version) in previous.RELEASES.items():
                if version == 2 and (
                    profile.COMMITS[1] != previous.COMMITS[2]
                    or profile.RELEASES.get(pin) != (edition, 1)
                    or any(getattr(profile, key)[edition, 1] != getattr(previous, key)[edition, 2]
                           for key in ("PAYLOADS", "EXAMPLES", "INSTALLERS"))
                ):
                    raise ValueError("직전 설치판의 원본 지문이 다릅니다.")

    @property
    def labels(self):
        return self.release.COMMITS[1][:12], self.release.COMMITS[2][:12]

    def _versions(self, text):
        first, last = self.labels
        return text.replace("R10.49.45", first).replace("R10.49.46", last)

    def _asset(self, name):
        text = super()._asset(name)
        if name == "guard":
            text = self._bind_sources(text)
        elif name == "route":
            text = replace_once(text, 'f"R10.49.{actual}"', 'COMMITS[actual][:12]')
            text = replace_once(text, 'f"R10.49.{target}"', 'COMMITS[target][:12]')
        first, last = self.labels
        return text.replace("R10.49.1 ", first + " ").replace("R10.49.1을 .2로", f"{first}을 {last}로").replace(
            "R10.49.2 ", last + " ").replace("직전 .1", "직전 " + first).replace("→ .2", "→ " + last)

    def engine(self):
        inputs = {}
        for name, pin in base.PINS.items():
            path = ROOT / "scripts" / name
            if self.release is connection_release and name == "deploy/upgrade_release.py":
                inputs[name] = exact_source(path, FIRST_ADMIN_SWITCHER).decode()
            else:
                inputs[name] = checked(path, pin).decode()
        switch = super()._switcher(base._switcher(inputs["deploy/upgrade_release.py"]))
        first, last = self.labels
        switch = replace_once(switch, "R10.49.2 → R10.49.1", f"{last} → {first}")
        checker = base._backup(inputs["deploy/upgrade_backup.py"])
        checker = replace_once(checker, read_file(base.ASSETS / "preservation.py").decode(),
                               read_file(ASSETS / "progress_preservation.py").decode())
        if self.release in (seat_release, connection_release):
            # material_objects measures course content objects only. The
            # backup also verifies personal handouts and exam documents.
            checker = replace_once(checker, "            summary = preservation(checks)",
                                   """            summary = preservation(checks)
            files = manifest["files"]
            summary["individual_material_files"] = sum(n.startswith("data/student-materials/") for n in files)
            summary["exam_paper_files"] = sum(n.startswith("data/exam-papers/") for n in files)""")
        return {
            "upgrade_release.py": switch,
            "upgrade_backup.py": checker,
            "upgrade_compatibility.py": inputs["deploy/upgrade_compatibility.py"],
            "upgrade_tree.py": inputs["classroom_bicycle_policy.py"],
            "upgrade_web.py": self._policy(""),
        }

    def helpers(self):
        # Preserve the checked journal reader, route guards and mixed npm/JSON
        # output decoder. The old tar installer and main are not shipped.
        text = checked(base.ASSETS / "maintain.py", TEMPLATES["maintain.py"]).decode()
        text = section(text, "        if version != 45:", "        return edition, version", "")
        text = section(text, "def target_version(", "def result_line(", self._asset("route"))
        text = section(text, "# Filled once", "def read_file(",
                       "from progress_release import RELEASES as MANIFESTS, COMMITS")
        return self._versions(text[:text.index("def main(")])


def package(release=release):
    builder = SnapshotEngine(release, None, 1, 2)
    engine = builder.engine()
    pins = {k: sha256(v.encode()).hexdigest() for k, v in sorted(engine.items())}
    contents = {"engine/" + name: code for name, code in engine.items()}
    main = read_file(ASSETS / "progress_main.py").decode()
    if release is connection_release:
        main = replace_once(main, '"supervisor.py", "upgrade_schema.py"',
                            '"supervisor.py", "first_admin.py", "upgrade_schema.py"')
    if release in (seat_release, connection_release):
        steps = read_file(ASSETS / (PROFILES[release] + "_steps.py.txt"))
        main = replace_once(main, '    return reply\n\n\ndef main():',
                            steps.decode().rstrip() + '\n\n\ndef main():')
    main = replace_once(main, "98d4db2c0858 설치 ZIP", builder.labels[1] + " 설치 ZIP")
    contents.update({
        "__main__.py": replace_once(main, "TOOLS = {}", f"TOOLS = {pins!r}"),
        "progress_release.py": read_file(ASSETS / (PROFILES[release] + "_release.py")).decode(),
        "operator_checks.py": builder.helpers(),
        "prepare.py": checked(ROOT / "scripts/portal_installer/prepare.py",
                              "1f61484d792f45c227fd205f433d241e8c5d2c4b0620b5e609e8fdfaa3f6f31a").decode(),
    })
    buf = BytesIO()
    with ZipFile(buf, "w") as output:
        for name, code in sorted(contents.items()):
            compile(code, name, "exec")
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100600 << 16
            output.writestr(info, code.encode())
    return buf.getvalue()


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        raw = package()
        with args.output.open("xb") as stream:
            stream.write(raw)
        print(sha256(raw).hexdigest(), args.output.name, sep="  ")
    except (OSError, ValueError) as error:
        parser.error(str(error))
