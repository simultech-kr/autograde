"""Package a pinned single-step portal upgrade for both institution editions."""
from argparse import ArgumentParser
from dataclasses import dataclass
from hashlib import sha256
from types import ModuleType
from io import BytesIO
import os
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_fast_update as base
from scripts.build_web_maintenance import replace_once
from scripts.classroom_maintenance import checked, read_file
from scripts.portal_update import guide, release, next_guide, next_release, lab_guide, lab_release, ux_guide, ux_release

ARCHIVE = guide.ARCHIVE
TEMPLATES = {
    "classroom.py": "498498bbac33e29b55a6e57a05653c8620405be22309765846176dd594f1320c",
    "maintain.py": "a7c60ce54197c86e2f83749ca9a77d1a93699def0e66c39878b848e63843946d",
}


@dataclass(frozen=True)
class PortalUpdate:
    release: ModuleType
    guide: ModuleType
    start: int
    end: int

    def __post_init__(self):
        pairs = {(edition, version) for edition in ("standard", "google") for version in (self.start, self.end)}
        if (self.end != self.start + 1 or self.release.VERSION != f"R10.49.{self.end}"
                or self.release.TRANSITION != f"portal-r10.49.{self.start}-r10.49.{self.end}"
                or self.guide.ARCHIVE != f"Autograde-Portal-Update-{self.release.VERSION}.zip"
                or set(self.release.RELEASES.values()) != pairs or set(self.release.PAYLOADS) != pairs):
            raise ValueError("갱신 대상과 복구 정책이 일치하지 않습니다.")

    def _versions(self, text):
        return text.replace("R10.49.46", self.release.VERSION).replace("R10.49.45", f"R10.49.{self.start}")

    def _policy(self, text):
        release = self.release
        # Replace the complete allowlist, never extend the old transition in place.
        body = text[text.index("import json\n"):text.index("TRANSITION = ")]
        body += (f"TRANSITION = {release.TRANSITION!r}\nRELEASES = {release.RELEASES!r}\n"
                 f"PAYLOADS = {release.PAYLOADS!r}\n\n\n")
        rules = self._versions(text[text.index("def transition(start)") :])
        rules = replace_once(rules, "start != 45", f"start != {self.start}")
        rules = replace_once(rules, "end != 46", f"end != {self.end}")
        return f'"""Only the reviewed .{self.start} and .{self.end} portal snapshots of the same edition."""\n' + body + rules

    def _switcher(self, text):
        label = "TRANSITION: ('R10.49.45 → R10.49.46', 'R10.49.45 기동과 스키마 28 확인'),"
        text = replace_once(text, label, self._versions(label))
        guard = read_file(ROOT / "scripts/portal_update/recovery.py").decode()
        guard = replace_once(guard, "before[1] != 46", f"before[1] != {self.start}")
        guard = replace_once(guard, "(before[0], 47)", f"(before[0], {self.end})")
        # The internal error path already holds an authenticated upgrade plan.
        # For an independent recovery invocation bind the journal to both releases.
        text = replace_once(text, "def _recover(tool, root, profile):",
                            guard + "\n\ndef _recover(tool, root, profile, *, expected_source=None):")
        text = replace_once(text, "    active = _read(root / RECORD)\n    if active.get('last_switch')",
                            "    if expected_source is not None:\n"
                            "        from upgrade_web import RELEASES\n"
                            "        target = tool.source_files(_folder(expected_source.absolute()))\n"
                            "        verify_pending(tool, profile, log, prior.get('source_manifest'), target, RELEASES)\n"
                            "    active = _read(root / RECORD)\n"
                            "    if active.get('last_switch')")
        return replace_once(text, "            return _recover(tool, root, profile)",
                            "            return _recover(tool, root, profile, expected_source=args.source_root)")

    def _render(self, name, text):
        if name == "upgrade_backup.py":
            return text
        if name == "handoff.html":
            return self.guide.render(name)
        if name == "upgrade_release.py":
            return self._switcher(text)
        if name == "upgrade_web.py":
            return self._policy(text)
        if sha256(text.encode()).hexdigest() != TEMPLATES[name]:
            raise ValueError(f"갱신 도구 원본을 확인하세요. {name}")
        text = self._versions(text)
        if name == "classroom.py":
            return replace_once(text, base.TRANSITION, self.release.TRANSITION)
        # Change only reviewed numeric branches. Never rewrite arbitrary numbers
        # inside checksums, schema versions, policies, or the embedded recovery tool.
        for branch in (
            "if version != 45:", "return 46\n", "version not in (45, 46) or target != 46:",
            "if target != 46:", "'upgraded': 46, 'up-to-date': 46, 'upgrade-available': 45",
            "'previous-restored': 45, 'switch-completed': 46",
        ):
            new = branch.replace("46", str(self.end)).replace("45", str(self.start))
            text = replace_once(text, branch, new)
        return text

    def install_tool(self, folder):
        release = self.release
        base.install_tool(folder, releases=release.RELEASES, targets=release.ARCHIVES, render=self._render)
        (folder / "START.html").write_text(self.guide.render("START.html"), encoding="utf-8")

    def build(self, server, output, *, operators=False):
        release = self.release
        with TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            if operators:
                # The already issued trial ZIPs contain the exact two target archives.
                for edition, pin in release.OPERATORS.items():
                    data = checked(server / f"Autograde-Portal-{edition}.zip", pin, 16 << 20)
                    with ZipFile(BytesIO(data)) as archive:
                        name = edition + ".tar.gz"
                        (work / name).write_bytes(archive.read(name))
                server = work
            notes = work / "README.md"
            notes.write_text(self.guide.render("README.md"), encoding="utf-8")
            return base.bundle(server, output, installer=self.install_tool, targets=release.ARCHIVES, filename=self.guide.ARCHIVE,
                               guide=notes)


# The historical command and library interface still produce the issued .47 bytes.
PORTAL_47 = PortalUpdate(release, guide, 46, 47)
PORTAL_48 = PortalUpdate(next_release, next_guide, 47, 48)
PORTAL_49 = PortalUpdate(lab_release, lab_guide, 48, 49)
PORTAL_50 = UX = PortalUpdate(ux_release, ux_guide, 49, 50)
TARGETS = {tool.release.VERSION: tool for tool in (PORTAL_47, PORTAL_48, PORTAL_49, PORTAL_50)}
install_tool = PORTAL_47.install_tool
build = PORTAL_47.build


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--server", type=Path, help="Directory with both raw server archives")
    source.add_argument("--portal", type=Path, help="Directory with both issued portal operator ZIPs")
    parser.add_argument("--target", choices=tuple(TARGETS), default=release.VERSION,
                        help="Pinned target release. The default rebuilds the original .47 ZIP.")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        pin = TARGETS[args.target].build(args.portal or args.server, args.output, operators=bool(args.portal))
        print(pin, args.output.name, sep="  ")
    except (OSError, ValueError) as error:
        parser.error(str(error))
