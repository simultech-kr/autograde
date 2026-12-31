"""Build one reviewed, reversible update from unmodified institutional server kits."""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import os
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from scripts import build_fast_update as base
from scripts.build_portal_update import PortalUpdate
from scripts.build_web_maintenance import replace_once
from scripts.classroom_maintenance import checked, read_file
from scripts.portal_update import (
    access_guide, access_release, account_guide, account_release, fit_guide, fit_release,
    menu_guide, menu_release, ops_guide, ops_release, start_guide, start_release,
    session_guide, session_release, board_guide, board_release, refresh_guide, refresh_release,
    field_guide, field_release, ide_guide, ide_release, receipt_guide, receipt_release,
    lookup_guide, lookup_release,
)


TEMPLATES = {
    "guard": "11f0d13be1bc3ad77ed42373f1c4df1c0f16f6147f4eea203fb77de8aa40fe6b",
    "policy": "ce8ded0066241051249ad930716accee4eee544fab0cf84da59db3587880c51e",
    "preflight": "817dee4e4b98e8861c65c47dc74325d6971a7801aef0655bba00f09a7a58c0c8",
    "route": "b9bbb2dd4846e4498976cc84fcdd9fdfaa617906a56e8155896d27222082ed3d",
}


def asset(name):
    return read_file(ROOT / "scripts/portal_update" / f"ops_{name}.py").decode()


def section(text, start, end, body):
    """The base builder verifies the complete frozen template before dispatch."""
    i = text.index(start)
    j = text.index(end, i)
    return replace_once(text, text[i:j], body.rstrip() + "\n\n")


# Bind each newer updater to its independently reviewed predecessor. Do not
# accept a predecessor supplied by the target package or the installation.
PREDECESSORS = {56: account_release, 57: start_release, 58: session_release, 59: board_release, 60: refresh_release,
                61: field_release, 62: ide_release, 63: receipt_release}


# Whole fixed-stdio recipes accepted in addition to the frozen R10.47 reader's
# six recipes. Pin the rollback target independently of the incoming writer.
# A future pair needs an explicit review even if its database schema is unchanged.
ROLLBACK_RECIPES = {
    60: (
        "342894e7bb40739f40b86843330e28b7667d5f62585b53e6162c0f2f3258313b",
        "530429255b869ab0bf6e553c5fd6ef236254150585da8a9b6458e490fefdfb0f",
        "edad265a4c9e059036f5ed3178e28f9b3232a74f04438834131875cb4cd6f6d1",
        "19fb0b668394001f4e390bc6f029b4a2f1cc7afd7261f1bc2367350fc8721e25",
        "78ec6068a9e80730640eb41ed2fa89cec70054b6ee12edf0b01895d447237105",
        "ad9e4f2fd11e1f2eeeb4d9a8727680c0a5fc5dd26daac2144d3e7de0f6da91d2",
        "d2a9597413af7b7bb03bda3f407fc1e5810e327cedca34cb1e515e63b51dbb80",
    ),
}


# The .61 and .62 wheels have the same evaluator, container driver and grader.
# Only .61 and later can read the single syntax check recipe.
ROLLBACK_RECIPES[61] = ROLLBACK_RECIPES[60] + (
    "960f466e1070ac9bd5445a9cb91c620c1e555d646572c22b13a44d06bcf2193b",
)
# The .63 receipt lookup adds no grading recipes to the .62 evaluator.
ROLLBACK_RECIPES[62] = ROLLBACK_RECIPES[61]


class OperationsUpdate(PortalUpdate):
    def __post_init__(self):
        super().__post_init__()
        # PortalUpdate has already checked that start and end are consecutive.
        if ((self.end not in (51, 52, 53, 54, 55) and self.end not in PREDECESSORS)
                or self.release.REVERSE != f"portal-r10.49.{self.end}-r10.49.{self.start}"
                or set(self.release.EXAMPLES) != set(self.release.PAYLOADS)):
            raise ValueError("복귀 정책과 원본 목록을 확인하세요.")
        if self.end >= 56:
            # A transition and its reversal share exactly one predecessor per edition.
            previous = PREDECESSORS[self.end]
            if (getattr(self.release, "previous", None) is not previous
                    or len(self.release.RELEASES) != 4 or set(self.release.ARCHIVES) != {"standard", "google"}):
                raise ValueError("표준판과 Google 연동판의 갱신 원본을 확인하세요.")
            for pin, pair in previous.RELEASES.items():
                if pair[1] == self.start and (
                    self.release.RELEASES.get(pin) != pair
                    or self.release.PAYLOADS[pair] != previous.PAYLOADS[pair]
                    or self.release.EXAMPLES[pair] != previous.EXAMPLES[pair]
                ):
                    raise ValueError("직전 설치본의 원본 목록과 일치하지 않습니다.")

    def _bind_sources(self, guard):
        # A change to the Next.js sources can leave both Python payloads
        # identical. Require each side's exact manifest, edition, direction
        # and payload instead of treating a wheel change as evidence.
        checks = f'''    from upgrade_web import PAYLOADS, RELEASES
    edition = info.get("edition")
    if edition not in ("standard", "google") or args.command not in (
            "upgrade", "upgrade-plan", "rollback", "rollback-plan"):
        raise ValueError("확인된 설치판과 전환 명령이 필요합니다.")
    before, after = ({self.end}, {self.start}) if reverse else ({self.start}, {self.end})
    source_pair, target_pair = (edition, before), (edition, after)
    source_pin = _manifest_digest(state["source_manifest"])
    target_pin = _manifest_digest(manifest)
    if (same or source_pin == target_pin
            or RELEASES.get(source_pin) != source_pair or RELEASES.get(target_pin) != target_pair
            or info.get("storage_sha256") != PAYLOADS[source_pair]
            or info.get("target_sha256") != PAYLOADS[target_pair]
            or info.get("reviewed_transition") != (REVERSE if reverse else TRANSITION)'''
        guard = replace_once(guard, '    if (same or info.get("reviewed_transition") != (REVERSE if reverse else TRANSITION)',
                             checks)
        return section(guard, '            or info.get("source_manifest_sha256")', '            or not all(isinstance(',
                       '            or info.get("source_manifest_sha256") != source_pin\n'
                       '            or info.get("target_manifest_sha256") != target_pin')

    def _asset(self, name):
        text = asset(name)
        if sha256(text.encode()).hexdigest() != TEMPLATES[name]:
            raise ValueError(f"갱신 도구 원본을 확인하세요. ops_{name}.py")
        if self.end == 51:
            return text
        # Every release since .51 backs up student files with lock-like names.
        # Keep the file/link checks, but do not apply .50's name restriction.
        if name == "guard":
            text = section(text, "        for name in files:", "def verify_plan(",
                           "        for name in files:\n            _regular(base / name)\n")
        elif name == "route":
            text = text[:text.index("    if actual == 50:")]
            if self.end in (61, 62, 63):
                # The older engine suggests starting services immediately.
                # Keep the installation offline until the new backup is checked.
                text = text[:text.index('    steps = result.setdefault("next_steps"')] + '''    if status in (
            "upgraded", "rolled-back", "previous-restored", "switch-completed"):
        result["next_steps"] = [
            "서버 중지 상태를 유지하고 START.html에서 현재 설치 버전을 확인하세요.",
            ("복귀한 .50에서 새 보호 폴더로 classroom.py prepare를 실행하세요. "
             "prepared를 확인하고 멈추세요. apply는 다시 갱신합니다."
             if actual == 50 else
             ".51에서 새 보호 폴더로 classroom.py backup을 실행하고 복원 연습 결과를 확인하세요."),
            "대조에 성공한 뒤에만 시험망에서 기동하고 제출 이력과 점수를 확인하세요.",
        ]
'''
        elif name == "preflight":
            text = replace_once(text, "이전 판의 잠금 파일 제외 규칙을", "백업 후 변경된 파일이 있는지")
        elif name == "policy" and self.end >= 56:
            text = replace_once(text, "R10.49.50을 .51로 갱신하거나 직전 .50으로",
                                "R10.49.50 버전을 .51 버전으로 갱신하거나 직전 .50 버전으로")
        # Only these four hash-pinned fragments contain bare release numbers.
        # Bind them before inserting any hashes, code from the engine or allowlists.
        versions = {"50": str(self.start), "51": str(self.end)}
        text = re.sub(r"(?<![a-zA-Z0-9_])(50|51)(?![a-zA-Z0-9_])", lambda m: versions[m[0]], text)
        return self._bind_sources(text) if name == "guard" and self.end >= 53 else text

    def _policy(self, text):
        code = self._asset("policy")
        for name in ("TRANSITION", "REVERSE", "RELEASES", "PAYLOADS", "EXAMPLES"):
            empty = '""' if name in ("TRANSITION", "REVERSE") else "{}"
            code = replace_once(code, f"{name} = {empty}", f"{name} = {getattr(self.release, name)!r}")
        return code

    def _bind_rollback_recipes(self, text):
        # The pinned engine already checks referenced assignments and receipts
        # under the supervisor lock in _plan and again before committing _apply.
        # Reuse those exact checks without touching old updater bytes.
        target = f"R10.49.{self.start}"
        if self.start not in ROLLBACK_RECIPES:
            raise ValueError(f"{target} 복귀 시 허용할 채점 규칙을 먼저 확인하세요.")
        text = replace_once(text, "_FIXED_ENTRYPOINT = ",
                            f"_RECIPES_BY_TARGET[{target!r}] = _RECIPES_BY_TARGET['R10.47'] | "
                            f"frozenset({ROLLBACK_RECIPES[self.start]!r})\n_FIXED_ENTRYPOINT = ")
        return replace_once(text, "def _recipe_target(compatibility):",
                            "def _recipe_target(compatibility):\n"
                            "    if compatibility.get('reviewed_transition') == REVERSE:\n"
                            f"        return {target!r}")

    def _switcher(self, text):
        # Start from the pinned transaction engine, retain the release lock,
        # pre/post backup verification, schema checks and atomic commit point.
        text = super()._switcher(text)
        text = replace_once(text, "from upgrade_web import TRANSITION, check_compatibility",
                            "from upgrade_web import REVERSE, TRANSITION, check_compatibility")
        text = replace_once(text, "_SCHEMA_28_STEPS = {", "_SCHEMA_28_STEPS = {\n"
                            f"    REVERSE: ('R10.49.{self.end} → R10.49.{self.start}', '직전 설치본 확인'),")
        text = section(text, "    if transition in _SCHEMA_28_STEPS:", "    if compatibility.get('migration_required'):",
                       """    if transition in (TRANSITION, REVERSE):
        verify_plan(args, state, manifest, compatibility, target_id == current)
        if transition == REVERSE:
            verify_backup_names(root / 'data')
        report['rollback_supported'] = transition == TRANSITION
        report['next_steps'] = ['서버 중지', '현재 판으로 백업', 'rollback' if transition == REVERSE else 'upgrade']
    elif target_id != current:
        raise ValueError('확인되지 않은 기관용 전환입니다.')""")
        text = section(text, "def verify_pending(", "def _recover(", self._asset("guard"))
        text = section(text, "        from upgrade_web import RELEASES", "    active = _read(root / RECORD)",
                       """        staged = tool.source_files(_folder(expected_source.absolute()))
        verify_pending(tool, profile, log, prior, staged, incoming)""")
        text = replace_once(text, "rollback_supported=False, schema_verification=dict(",
                            "rollback_supported=not undo, schema_verification=dict(")
        text = replace_once(text, "        previous = dict(slot=outgoing.name,",
                            "        if undo:\n            verify_backup_names(root / 'data')\n"
                            "        previous = dict(slot=outgoing.name,")
        text = replace_once(text, "스키마 28을 유지했습니다. 자동 복귀는 지원하지 않습니다. ",
                            "스키마 28과 현재 수업 데이터를 유지했습니다. ")
        return self._bind_rollback_recipes(text) if self.start >= 60 else text

    def _render(self, name, text):
        text = super()._render(name, text)
        if name == "upgrade_backup.py" and self.end in (61, 62, 63):
            # Both runtimes must agree on the shared receipt. The .61 reader
            # also has to verify IDE histories, regardless of switch direction.
            guard = checked(ROOT / "scripts/portal_update/ide_preservation.py",
                            "90399ac6f3c800b6a3e325535c9805d27300f4b4688a1c1e786187d8cda24957").decode()
            if self.end in (62, 63):
                # Both readers must compare IDE checkpoints and extensions. A .60
                # reader is never a valid way to verify either side of this pair.
                guard = replace_once(guard, "    if digest == PREVIOUS_READER:\n        return\n", "")
                guard = section(guard, "PREVIOUS_READER = ", "CURRENT_READER = ", "")
                guard = replace_once(guard, ".60 and .61", f".{self.start} and .{self.end}")
            text = replace_once(text, "class CheckFailed(ValueError):", guard + "\n\nclass CheckFailed(ValueError):")
            return replace_once(text, "            summary = preservation(checks)",
                                "            summary = preservation(checks)\n"
                                "            verify_ide_history(checks, Path(snapshots.__file__))")
        if name == "classroom.py":
            backup = base._backup(checked(ROOT / "scripts/deploy/upgrade_backup.py",
                                          base.PINS["deploy/upgrade_backup.py"]).decode())
            backup = self._render("upgrade_backup.py", backup)
            inner = f"CHECKER_DIGEST = {sha256(backup.encode()).hexdigest()!r}\n" + self._asset("preflight")
            text = replace_once(text, "def prepare(root, vault, version):", inner + "\n\ndef prepare(root, vault, version):")
            text = replace_once(text, '    info.update(preservation=counts, schema=',
                                '    compare_before_plan(root, path, info, counts)\n    info.update(preservation=counts, schema=')
            return replace_once(text, "RecursionError, KeyboardInterrupt)", "RecursionError, subprocess.TimeoutExpired, KeyboardInterrupt)")
        if name != "maintain.py":
            return text
        text = section(text, f"        if version != {self.start}:", "        return edition, version", "")
        text = section(text, "def check_route(", "def stage(", self._asset("route"))
        text = replace_once(text, "'rollback-plan', 'recover-upgrade'", "'rollback-plan', 'rollback', 'recover-upgrade'")
        text = replace_once(text, "args.action != 'upgrade'", "args.action not in ('upgrade', 'rollback')")
        text = replace_once(text, "upgrade에 --backup", "upgrade 또는 rollback에 --backup")
        return section(text, "            expected = {'upgraded':", "            print(json.dumps(reply, ensure_ascii=False))",
                       """            if actual_edition != edition:
                raise ValueError('전환 결과와 설치판이 다릅니다.')
            verify_result(args.action, result, version, actual)""")

    def build_from_compact(self, kits, output, *, target):
        """Reproduce the same updater from two already-issued compact ZIPs."""
        if not hasattr(self.release, "SUMS_PIN") or self.end < 52 or target not in ("macos-arm64", "ubuntu-arm64", "ubuntu-amd64"):
            raise ValueError(f"{self.release.VERSION} 설치본의 서버 종류를 확인하세요.")
        sums = checked(kits / "SHA256SUMS", self.release.SUMS_PIN, 4096)
        pins = {n: h for h, n in (line.split("  ") for line in sums.decode("ascii").splitlines())}
        with TemporaryDirectory() as tmp:
            raw = Path(tmp).resolve()
            for edition in self.release.ARCHIVES:
                name = f"Autograde-Compact-{edition}-{target}.zip"
                with ZipFile(BytesIO(checked(kits / name, pins[name], 160 << 20))) as issued:
                    (raw / f"Autograde-Operations-{edition}-trial.tar.gz").write_bytes(issued.read("server.tar.gz"))
            return self.build(raw, output)

    def build(self, server, output, *, operators=False):
        if operators:
            raise ValueError(f"기관 시험판 .{self.end}의 원본 서버 압축 파일 두 개가 필요합니다.")
        with TemporaryDirectory() as tmp:
            raw = Path(tmp).resolve()
            for edition, digest in self.release.ARCHIVES.items():
                name = f"Autograde-Operations-{edition}-trial.tar.gz"
                (raw / (edition + ".tar.gz")).write_bytes(checked(server / name, digest, 16 << 20))
            return super().build(raw, output)


PORTAL_51 = OperationsUpdate(ops_release, ops_guide, 50, 51)
PORTAL_52 = OperationsUpdate(menu_release, menu_guide, 51, 52)
PORTAL_53 = OperationsUpdate(access_release, access_guide, 52, 53)
PORTAL_54 = OperationsUpdate(fit_release, fit_guide, 53, 54)
PORTAL_55 = OperationsUpdate(account_release, account_guide, 54, 55)
PORTAL_56 = OperationsUpdate(start_release, start_guide, 55, 56)
PORTAL_57 = OperationsUpdate(session_release, session_guide, 56, 57)
PORTAL_58 = OperationsUpdate(board_release, board_guide, 57, 58)
PORTAL_59 = OperationsUpdate(refresh_release, refresh_guide, 58, 59)
PORTAL_60 = OperationsUpdate(field_release, field_guide, 59, 60)
PORTAL_61 = OperationsUpdate(ide_release, ide_guide, 60, 61)
PORTAL_62 = OperationsUpdate(receipt_release, receipt_guide, 61, 62)
PORTAL_63 = OperationsUpdate(lookup_release, lookup_guide, 62, 63)
UPDATES = {tool.end: tool for tool in (
    PORTAL_51, PORTAL_52, PORTAL_53, PORTAL_54, PORTAL_55, PORTAL_56, PORTAL_57, PORTAL_58, PORTAL_59, PORTAL_60,
    PORTAL_61, PORTAL_62, PORTAL_63,
)}


def _cli_path(value):
    # Permit e.g. ../output from the working directory. Never resolve a
    # supplied link or collapse "link/..": the file checks must see them.
    path = Path(value)
    if path.is_absolute():
        return path
    base, parts = Path.cwd(), path.parts
    while parts and parts[0] == "..":
        base, parts = base.parent, parts[1:]
    return base.joinpath(*parts)


if __name__ == "__main__":
    os.umask(0o077)
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    inputs = parser.add_mutually_exclusive_group(required=True)
    inputs.add_argument("--preview", type=_cli_path)
    inputs.add_argument("--compact", type=_cli_path)
    parser.add_argument("--target", choices=("macos-arm64", "ubuntu-arm64", "ubuntu-amd64"))
    parser.add_argument("--release", type=int, choices=tuple(UPDATES), default=51)
    parser.add_argument("--output", type=_cli_path, required=True)
    args = parser.parse_args()
    if bool(args.compact) != bool(args.target):
        parser.error("--compact requires --target, --preview does not accept it")
    try:
        builder = UPDATES[args.release]
        digest = (builder.build_from_compact(args.compact, args.output, target=args.target)
                  if args.compact else builder.build(args.preview, args.output))
        print(digest, args.output.name, sep="  ")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
