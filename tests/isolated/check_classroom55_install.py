"""Exercise a reviewed all-in-one Mac classroom ZIP using a private synthetic installation.

Run with the Mac QA account's Python 3.12 -IB and a preloaded local ARM64
grader. Never use this runner to provision a missing grader. The two seat
checks use the same Mac before and after restore, not two physical LAN PCs.
"""

import json
import os
import subprocess
import sys
from functools import partial
from hashlib import file_digest, sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZIP_STORED, ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
original = sys.path[:]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]
try:
    import check_site55_install as site

    from scripts.build_server_delivery import Pages
    from scripts.check_portal_classroom import image_for
    from scripts.classroom55 import guide, pages
    from scripts.classroom55.check import ERRORS, GRADER_ERRORS
    from scripts.classroom_trial import GRADERS
    from scripts.delivery_signature.verify import _regular, _unique
    from scripts.portal_setup import page
    from scripts.portal_update import start_release
    from scripts.qa_files import _cli_path, _read, _require
finally:
    sys.path[:] = original

app = site.app
base = site.acceptance.base
VERSION = "R10.49.55"
TARGET = "macos-arm64"
GRADER = "grader/Autograde-Python-Grader-linux-arm64.pyz"
SEAT = "seats/" + site.APPLICATION
SEAT_PIN = "2bf7d3c89de9a17206fe8bf5b6f9975193eef7f11f08c4bd6092d1ecf8b344f7"
SEAT_GUIDE_PIN = "b67e859be08e4e2a231dd90638bdb85c627cf412eac8233db7af6086c2091adc"
CLASS_GUIDE_PIN = "32a2ff5f5c49fbcf3c6a1cf6f72bad5cc7fe97e9359214025154363c121e25ae"
CATALOG_PIN = "35d91205c7481e9078222e804eb104c7dacd47372f372533b64f0265bfb77267"
RUNNER = image_for("arm64")
MODES = (
    ("--verify-only", "verified"),
    ("--check", "ready"),
    ("--install-grader", "ready"),
)


def _compact(edition):
    return f"Autograde-Compact-{edition}-{TARGET}.zip"


def _release(number):
    version, cli = site.identify(number)
    if number == 55:
        return SimpleNamespace(version=version, seat=SEAT, pin=SEAT_PIN, release=app.current,
                               guide=SEAT_GUIDE_PIN, handout=CLASS_GUIDE_PIN, catalog=CATALOG_PIN)
    if number == 59:
        from scripts.portal_update import refresh_release
        _require(refresh_release.VERSION == version, "Unsupported classroom release")
        return SimpleNamespace(
            version=version, seat="seats/" + cli, release=refresh_release,
            pin="31aae2241606effbf923d9720d9528645a7bd14fa4e92e172686bb1a55084d79",
            guide="a684e06ec6d06fadefa401cea86b67bda4d5d67075cbcc736c1b2a6731bf7394",
            handout="4bf52c643c8de8ea8c9803f6bae3e26aedec4f914e55979a5e24d77eff4e0de1",
            catalog="f825b88132a8ef1e2bbc45e33b7a71b496b2ba4f820f25c62c59bf7e3f647c51",
        )
    if number == 58:
        from scripts.portal_update import board_release
        _require(board_release.VERSION == version, "Unsupported classroom release")
        return SimpleNamespace(
            version=version, seat="seats/" + cli, release=board_release,
            pin="9dd42fa2389f392df2d14a1eae4364f6505043664ac6875bfc3e6d1d268fc723",
            guide="650ef5ebb31f6bb3d0de928d947f10eb08458f45a4b53eace2c42c7d814f3d16",
            handout="742e8766e4f9ed3a9a4226a2ec917e3a411af9e9a5488a6ae0254b8369a7a7fc",
            catalog="688a4a303abd5097ba3f7cf24966ecab549528ad6e9e1f2afb54d2df79fa5df7",
        )
    if number == 57:
        from scripts.portal_update import session_release
        _require(session_release.VERSION == version, "Unsupported classroom release")
        return SimpleNamespace(
            version=version, seat="seats/" + cli, release=session_release,
            pin="722267878c5b0cf22c34323fa5b1898f8807e2c92efbb2e5201c55afa38ed8f5",
            guide="6ee5f1816ee4e84c9d9db48ac8a8e49d2ca2a15b71adf5f4b60eafe87be7c929",
            handout="1c899fa7e054a9216480d7cceecfd3337b33253449a729235bb9b7671da156bf",
            catalog="11e45bfa04eb9232a89a64c5a8a63e86f21f9c90def4e8e8c89be3b5258678ce",
        )
    _require(number == 56 and start_release.VERSION == version, "Unsupported classroom release")
    return SimpleNamespace(
        version=version, seat="seats/" + cli, release=start_release,
        pin="3e0a69f386d8dc8c4354089cae90c3a89ffbeee97239eb0db0e2037f8be1e21b",
        guide="67f7251a5891394c4913019ccca51d2f86e9255225fa68f78b0d963ae1c67648",
        handout="72e20a1bc0d01c3d445cf13355f017bc8f54cebee649bcee85d683ad05e7e249",
        catalog="023170f274933f6013c1ec290da036cf7fd61ff2869cc7ef62e867571b5df466",
    )


def evidence(number):
    folder = {58: "operations58", 59: "refresh59"}.get(number, f"portal{number}")
    return ROOT / "docs/testing/assets" / folder


def _approved(edition, number=55):
    """Bind unchanged binaries to the selected catalog and reproduce the guidance pages."""
    selected = _release(number)
    source = _read(evidence(number) / "delivery-checked.json", 64 << 10)
    _require(sha256(source).hexdigest() == selected.catalog, "Unreviewed catalog")
    release = selected.release
    name = f"Autograde-Server-{selected.version}-{edition}-{TARGET}.zip"
    row = json.loads(source, object_pairs_hook=_unique)["results"][name]
    entries = row["files"]
    compact = _compact(edition)
    _require(
        release.VERSION == selected.version
        and row["sha256"] == release.DELIVERIES[name]
        and entries["Autograde-Setup.pyz"] == release.SETUP_PIN
        and entries["Autograde-Operate.pyz"] == release.OPERATIONS_PIN
        and entries[compact] == base._compact(release)[compact],
        "Unreviewed installer",
    )
    old = page.render(selected.version, package=Pages(edition, TARGET))
    handout = _read(ROOT / f"docs/guide/first-class-{number}.html", 64 << 10)
    _require(
        sha256(old).hexdigest() == entries["START.html"]
        and sha256(handout).hexdigest() == selected.handout,
        "Different source pages",
    )
    approved = {"server/" + k: v for k, v in entries.items()}
    return {
        **approved,
        selected.seat: selected.pin,
        GRADER: GRADERS["arm64"],
        "seats/START.html": selected.guide,
        "server/START.html": sha256(pages.setup(old, RUNNER)).hexdigest(),
        "classroom/START.html": sha256(pages.first_class(handout, edition, number=number)).hexdigest(),
        "START.html": sha256(guide.render(TARGET, edition, RUNNER, number=number)).hexdigest(),
    }


def _checksums(pins, prefix):
    return "".join(
        f"{pin}  {name.removeprefix(prefix)}\n"
        for name, pin in sorted(pins.items())
        if name.startswith(prefix) and name != prefix + "SHA256SUMS"
    ).encode("ascii")


def _verify_command(dest, pins, edition, number=55):
    """No code from the ZIP executes until it matches the local source and exact reviewed payload."""
    inventory = {
        name: [(dest / name).stat().st_size, pin]
        for name, pin in sorted(pins.items())
        if name not in ("check.py", "SHA256SUMS")
    }
    spec = {
        "target": TARGET,
        "edition": edition,
        "release": _release(number).version,
        "grader": GRADER,
        "runner_image": RUNNER,
        "files": inventory,
    }
    template = _read(ROOT / "scripts/classroom55/check.py", 64 << 10).decode()
    template = template.replace(VERSION, spec["release"]).replace("ag55-", f"ag{number}-")
    expected = pages.once(template, "SPEC = None", "SPEC = " + repr(spec)).encode()
    _require(
        sha256(expected).hexdigest() == pins["check.py"], "Unexpected check program"
    )


def _unpack(args, dest):
    """Read an independently pinned ZIP, with an exact file list and bounded expansion."""
    number = getattr(args, "release", 55)
    expected = f"Autograde-Classroom-{_release(number).version}-{args.edition}-{TARGET}.zip"
    _require(
        args.kit.is_absolute()
        and args.kit.name == expected
        and base._digest(args.sha256),
        "Kit identity",
    )
    approved = _approved(args.edition) if number == 55 else _approved(args.edition, number)
    names = approved.keys() | {
        "check.py",
        "SHA256SUMS",
        "seats/SHA256SUMS",
        "server/SHA256SUMS",
    }
    _require(len(names) == 18, "Kit inventory")
    pins = {}
    with _regular(args.kit) as (source, size):
        _require(
            0 < size <= 200 << 20
            and file_digest(source, "sha256").hexdigest() == args.sha256,
            "Kit fingerprint",
        )
        source.seek(0)
        with ZipFile(source) as archive:
            members = archive.infolist()
            _require(
                archive.namelist() == sorted(names)
                and not archive.comment
                and sum(item.file_size for item in members) <= 200 << 20,
                "Kit entries",
            )
            dest.mkdir(mode=0o700)
            for item in members:
                name = item.filename
                limit = (
                    160
                    if name == "server/" + _compact(args.edition)
                    else 64
                    if name == GRADER
                    else 8
                )
                _require(
                    item.orig_filename == name
                    and not item.flag_bits & 1
                    and item.external_attr == 0o100600 << 16
                    and item.compress_type == ZIP_STORED
                    and item.compress_size == item.file_size
                    and 0 < item.file_size <= limit << 20,
                    "Kit file",
                )
                path = dest / name
                path.parent.mkdir(mode=0o700, exist_ok=True)
                digest = sha256()
                with archive.open(item) as stream, path.open("xb") as out:
                    while block := stream.read(1 << 20):
                        digest.update(block)
                        out.write(block)
                    _require(out.tell() == item.file_size, "Incomplete file")
                pins[name] = digest.hexdigest()
    _require(
        all(pins[name] == pin for name, pin in approved.items()), "Different component"
    )
    for prefix in ("server/", "seats/", ""):
        _require(
            _read(dest / prefix / "SHA256SUMS", 4096) == _checksums(pins, prefix),
            "Checksum list",
        )
    _verify_command(dest, pins, args.edition, number)
    return pins


def _integrity(path, pin):
    with _regular(path) as (stream, size):
        _require(
            0 < size <= 160 << 20 and file_digest(stream, "sha256").hexdigest() == pin,
            "Changed input",
        )


class CheckError(ValueError):
    """Fixed local command and diagnostic names only."""


def _commands(media, work, edition, pins, number=55):
    return _kit_commands(media, work, edition, pins, _release(number).version)


def _kit_commands(media, work, edition, pins, version):
    """The check command must actually find a ready, matching, local image before reuse."""
    _require(app.install.grader_for(TARGET) == RUNNER, "Different Mac QA grader")
    env = {
        "HOME": str(work),
        "TMPDIR": str(work),
        "LANG": "en_US.UTF-8",
        "PATH": os.pathsep.join(
            p for p in os.environ["PATH"].split(os.pathsep) if p.startswith("/")
        ),
    }
    results = {}
    for flag, code in MODES:
        if flag == "--check":
            env["DOCKER_HOST"] = app.install.local_docker()
        if flag == "--install-grader":
            _require(results.get("check") == "ready", "Missing preloaded grader")
            app.install.verify_grader(TARGET, env, work)
        _integrity(media / "check.py", pins["check.py"])
        _integrity(media / GRADER, pins[GRADER])
        try:
            proc = subprocess.run(
                [sys.executable, "-ISB", media / "check.py", flag, "--json"],
                cwd=media,
                env=dict(env),
                check=False,
                timeout=750,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
            )
        except subprocess.TimeoutExpired:
            raise CheckError(flag, "timeout") from None
        _require(0 < len(proc.stdout) <= 4096, "Classroom command failed")
        response = json.loads(proc.stdout, object_pairs_hook=_unique)
        if proc.returncode:
            failure = response.get("code") if isinstance(response, dict) else None
            raise CheckError(
                flag,
                failure
                if type(failure) is str and failure in (ERRORS | GRADER_ERRORS)
                else "invalid_response",
            )
        base._exact(
            response,
            {
                "ok": True,
                "release": version,
                "edition": edition,
                "target": TARGET,
                "code": code,
                "runner_image": RUNNER,
                "production_approved": False,
            },
            "Classroom command",
        )
        results[flag[2:]] = response["code"]
    return results


def _fill(page, settings, edition):
    """Test the delivered form as an operator. Never supply or override its image field."""
    for key, value in (("target", TARGET), ("edition", edition)):
        field = page.locator("#" + key)
        _require(
            field.is_disabled() and field.input_value() == value,
            "Edition or platform not locked",
        )
    runner = page.locator("#runner_image")
    _require(
        runner.get_attribute("readonly") is not None
        and not runner.is_editable()
        and runner.input_value() == settings["runner_image"] == RUNNER,
        "Grader not locked",
    )
    for key in (
        "install_dir",
        "installation_id",
        "web_url",
        "api_url",
        "tls_certificate",
        "tls_key",
        "worker_count",
        "allowed_cidrs",
    ):
        value = settings[key]
        page.locator("#" + key).fill(
            "\n".join(value) if isinstance(value, list) else str(value)
        )


def _browser(page_path, settings, target, edition, profile, version, *, expected=VERSION):
    from playwright.sync_api import sync_playwright

    _require(
        target == TARGET and version == expected and not os.path.lexists(profile),
        "Unexpected installer profile",
    )
    raw = _read(page_path, 8 << 20)
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(channel="chrome", chromium_sandbox=True)
        try:
            with browser.new_context(
                offline=True, accept_downloads=True, locale="ko-KR"
            ) as context:
                page = context.new_page()
                page.goto(page_path.as_uri())
                _fill(page, settings, edition)
                with page.expect_download(timeout=5000) as event:
                    page.locator("#save").click()
                _require(
                    event.value.suggested_filename == profile.name == "classroom.json",
                    "Profile name",
                )
                event.value.save_as(profile)
                base._exact(
                    json.loads(_read(profile, 64 << 10), object_pairs_hook=_unique),
                    settings,
                    "Profile",
                )
        finally:
            browser.close()
    return sha256(raw).hexdigest()


def _inputs(media, work, number, edition, target, *, expected=55):
    """The real setup and operation commands read their compact ZIP directly from server/."""
    _require(number == expected and target == TARGET, "Wrong installer")
    selected = _release(number)
    server = media / "server"
    page = server / "START.html"
    # The shared receipt reader expects a snapshot of the tested page at this relative path.
    snapshot = work / f"Autograde-Server-Operations-{selected.version}"
    snapshot.mkdir(mode=0o700)
    (snapshot / "START.html").write_bytes(_read(page, 8 << 20))
    return SimpleNamespace(
        kits=server,
        edition=edition,
        release=number,
        page=page,
        tool=server / "Autograde-Setup.pyz",
        sha256=selected.release.SETUP_PIN,
        operations=server / "Autograde-Operate.pyz",
        operations_sha256=selected.release.OPERATIONS_PIN,
    )


def _summary(args, pins, commands, files):
    selected = _release(getattr(args, "release", 55))
    trial = files["trial.json"]
    accounts = trial["account_checks"]
    browser = accounts["admin"]["browser"]
    seats = []
    for key, phase in (("A", "first_start"), ("B", "after_restore")):
        row = files[f"seat-{key}.json"]
        seats.append(
            {
                "phase": phase,
                "checks": row["checks"],
                "receipt_sha256": sha256(site.receipt.encode(row)).hexdigest(),
            }
        )
    return {
        "ok": True,
        "release": selected.version,
        "edition": args.edition,
        "target": TARGET,
        "kit_sha256": args.sha256,
        "synthetic": True,
        "loopback": True,
        "physical_seats": False,
        "external_google_account_tested": False,
        "production_approved": False,
        "redistribution_approved": False,
        "commands": commands,
        "grader_reused": True,
        "grader_installed": False,
        "runner_image_locked": True,
        "runner_image_sha256": RUNNER.split("@sha256:")[1],
        "grader_sha256": pins[GRADER],
        "check_sha256": pins["check.py"],
        "seat_tool_sha256": pins[selected.seat],
        "setup_sha256": trial["tool_sha256"],
        "operations_sha256": trial["operations_sha256"],
        "compact_sha256": trial["kit_sha256"],
        "page_sha256": trial["page_sha256"],
        "trial_sha256": sha256(_encode(trial)).hexdigest(),
        "elapsed_seconds": trial["elapsed_seconds"],
        "mfa_login": trial["mfa_login"],
        "seat_checks": seats,
        "clean_stops": trial["clean_stops"],
        "same_path_fresh_install": trial["same_path_fresh_install"],
        "restored": trial["restored"],
        "previous_ide_session_revoked": trial["previous_ide_session_revoked"],
        "score_history": trial["portal_and_api_history"],
        "previous_best": trial["previous_best"],
        "faculty_admin_history_status": accounts["faculty_history_denied"],
        "account_menu_stable": browser["stable_menu"],
        "account_layouts": browser["layouts"],
        "menu_layouts": trial["navigation"]["installed_menu"]["layouts"],
        **({"faculty_seat": trial["faculty_seat"]} if getattr(args, "release", 55) >= 57 else {}),
        **({"operations_board": trial["operations_board"]} if getattr(args, "release", 55) >= 58 else {}),
    }


def _encode(data):
    return (json.dumps(data, sort_keys=True, indent=2, allow_nan=False) + "\n").encode(
        "ascii"
    )


def trial(args, work):
    _require(app.upgrade.host() == TARGET, "Apple Silicon required")
    media = work / "kit"
    pins = _unpack(args, media)
    number = getattr(args, "release", 55)
    selected = _release(number)
    commands = _commands(media, work, args.edition, pins, number)
    for name, pin in pins.items():
        _integrity(media / name, pin)
    options = SimpleNamespace(
        media=media, edition=args.edition, tool=media / selected.seat, sha256=selected.pin, release=number
    )
    with (
        app.exclusive_rehearsal(),
        patch.object(app, "inputs", _inputs if number == 55 else partial(_inputs, expected=number)),
        patch.object(app.install, "browser_profile", _browser if number == 55 else
                     partial(_browser, expected=selected.version)),
    ):
        files = site.trial(options, work)
    _require(
        files["trial.json"]["page_sha256"] == pins["server/START.html"],
        "Unexpected setup page",
    )
    files["summary.json"] = _summary(args, pins, commands, files)
    return files


def main(argv=None):
    parser = site.Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", type=int, choices=site.RELEASES, default=55)
    parser.add_argument(
        "--kit", type=Path, required=True, help="Absolute path to the classroom ZIP"
    )
    parser.add_argument(
        "--sha256", required=True, help="Independent SHA-256 of the received ZIP"
    )
    parser.add_argument("--edition", choices=("standard", "google"), required=True)
    parser.add_argument(
        "--output", type=_cli_path, required=True, help="New private directory"
    )
    args = parser.parse_args(argv)
    if not (
        __debug__
        and sys.flags.isolated
        and sys.flags.dont_write_bytecode
        and sys.version_info[:2] == (3, 12)
        and os.getuid() == os.geteuid() != 0
    ):
        parser.error("Use Python 3.12 -IB as a regular user")
    stage = "inputs"
    try:
        _require(
            args.output.parent.resolve(strict=True) == args.output.parent
            and not os.path.lexists(args.output)
            and args.kit.is_absolute(),
            "Use a fresh output path",
        )
        stage = "trial"
        with (
            site._quiet(),
            TemporaryDirectory(prefix="ag-room-", dir=Path("/tmp").resolve()) as tmp,
        ):
            files = trial(args, Path(tmp))
        stage = "cleanup"
        _require(not os.path.lexists(tmp), "Temporary installation was not removed")
        stage = "output"
        args.output.mkdir(mode=0o700)
        for name in ("trial.json", "seat-A.json", "seat-B.json", "summary.json"):
            data = files[name]
            if name.startswith("seat-"):
                site.receipt.write(args.output / name, data)
            else:
                with (args.output / name).open("xb") as out:
                    out.write(_encode(data))
    except CheckError as exc:
        flag, code = exc.args
        print(
            json.dumps({"ok": False, "error": "check", "option": flag, "code": code}),
            file=sys.stderr,
        )
        return 1
    except site.SeatError as exc:
        seat, key, code = exc.args
        print(
            json.dumps(
                {"ok": False, "error": "seat", "seat": seat, "check": key, "code": code}
            ),
            file=sys.stderr,
        )
        return 1
    except (Exception, KeyboardInterrupt) as exc:  # noqa: BLE001 - redact plugin and subprocess errors here
        # Fixed filenames and line numbers only. Preserve no external output, URLs, credentials or local paths.
        import traceback

        known = {
            Path(m.__file__).name for m in (site, app, app.install, app.accounts)
        } | {Path(__file__).name, "check_seat_release.py", "check_seat_acceptance.py",
             "check_faculty_turnover.py", "check_operations_release.py", "check_operations_release_receipts.py",
             "check_mac_refresh_release.py", "check_mac_refresh_receipts.py"}
        trace = [
            f"{Path(frame.filename).name}:{frame.lineno}"
            for frame in traceback.extract_tb(exc.__traceback__)
            if Path(frame.filename).name in known
        ]
        print(
            json.dumps({"ok": False, "error": stage, "locations": trace}),
            file=sys.stderr,
        )
        return 1
    print(
        json.dumps(
            {
                "ok": True,
                "edition": args.edition,
                "release": _release(args.release).version,
                **({"temporary_installation_removed": True,
                    "loopback_listeners_released": 5,
                    "summary_sha256": sha256(_encode(files["summary.json"])).hexdigest()}
                   if args.release >= 57 else {}),
                "synthetic": True,
                "physical_seats": False,
                "production_approved": False,
            }
        )
    )
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
