"""Check the locked offline guides or sign two synthetic orders and build them with networking denied."""
from argparse import ArgumentParser
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[1])]
from scripts import build_deadlines_order as order
from scripts.build_gradebook_delivery import _private
from scripts.build_web_maintenance import replace_once
from scripts.qa_files import _cli_path, _read


def guides():
    from playwright.sync_api import sync_playwright
    from check_offline_order_guides import exercise

    records = order.profiles()
    layouts, events, pages = 0, [], {}
    with TemporaryDirectory(prefix="ag-guide-") as folder:
        root = Path(folder).resolve()
        stub = root / "python3.12"
        stub.write_text('#!/bin/sh\n: > "$PWD/invoked"\nexit 99\n')
        stub.chmod(0o700)
        with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
            chrome = browser.version
            for key, row in records.items():
                edition, target = row["edition"], row["target"]
                path = root / (key + ".html")
                data = order.guide(edition, target)
                path.write_bytes(data)
                pages[key] = order.digest(data)
                with browser.new_context(offline=True, service_workers="block", accept_downloads=False,
                                         reduced_motion="reduce", locale="ko-KR") as context:
                    context.set_default_timeout(4000)
                    context.on("request", lambda r: events.append("request") if r.url != path.as_uri() else None)
                    context.on("weberror", lambda _: events.append("error"))
                    context.on("console", lambda m: events.append("console") if m.type == "error" else None)
                    page = context.new_page()
                    page.on("websocket", lambda _: events.append("socket"))
                    page.on("download", lambda _: events.append("download"))
                    page.goto(path.as_uri())
                    assert order.intake.RELEASE in page.locator(".tag").inner_text()
                    count, shot = exercise(page, root, edition, target, row["sha256"], False)
                    assert count == 40 and shot is None and path.read_bytes() == data
                    layouts += count
                    assert page.evaluate("""async () => !localStorage.length && !sessionStorage.length &&
                        !(await indexedDB.databases()).length && !(await caches.keys()).length""")
                    assert len(context.pages) == 1 and not context.cookies()
    assert len(set(pages.values())) == 6 and not events and not root.exists() and layouts == 240
    return dict(release=order.intake.RELEASE, passed=True, chrome=chrome, controls_locked=True,
                profiles_sha256=order.PROFILES_PIN, layouts=layouts, guide_sha256=pages, external_requests=0,
                missing_refusals=24, changed_refusals=24, symlink_refusals=24, client_storage_empty=True,
                installer_invocations=0, temporary_removed=True, production_approved=False)


def mac(media):
    import check_offline_order as trials
    import check_portal_offline_mac as observation
    from check_classroom55_receipt_cli import sign

    check = _private(trials, "90e3d7156643fd4fd97f80af02294b575452ad63b28f73c85f57dffe2e648e0a")
    check.supplier, check.OFFLINE = order, order.offline
    assert order.offline.local_target() == observation.TARGET
    assert all(observation.digest(path) == pin for path, pin in observation.TOOLS.items())
    template = _read(HERE / "offline_order_guest.py", 64 << 10)
    assert order.digest(template) == "1f1e15ace20f015b7c482a3303c625c34a7366065be8f5b02377b901c776d256"
    guest = replace_once(template.decode(), '501 if edition == "standard" else 502',
                         '503 if edition == "standard" else 504')
    desk = media / order.FOLDER
    handout = order.handout(media)
    base = _read(media / order.original.FOLDER / "delivery.json", 1 << 20)
    order.original.compare(desk, handout)
    target, results = observation.TARGET, {}
    with TemporaryDirectory(prefix="ag-mac-order-") as tmp:
        work = Path(tmp).resolve(strict=True)
        pin, _ = sign(work, {"server": base, "offline": handout["offline.json"]})
        for edition in order.intake.EDITIONS:
            with TemporaryDirectory(dir=work) as directory:
                root = Path(directory)
                (root / "tool").mkdir(mode=0o700)
                (root / "tool" / order.TOOL).write_bytes(handout[order.TOOL])
                (root / "trial.py").write_text(guest)
                (root / "test.pin").write_text(pin)
                args = [sys.executable, "-ISB", order.__file__, "issue", "--media", media, "--desk", desk,
                        "--signature", work / "server.sig", "--offline-signature", work / "offline.sig",
                        "--public-key", work / "trial.pub", "--fingerprint", pin, "--target", target,
                        "--expect", edition, "--output", root / "order"]
                proc = subprocess.run(args, capture_output=True, timeout=180, stdin=subprocess.DEVNULL)
                issued = json.loads(proc.stdout)
                assert proc.returncode == 0 and issued["ok"] and issued["orders_created"] == 1, issued.get("message")
                result = check.mac(root, edition)
                check.compare(result, edition, target, handout, base)
                assert issued["artifacts"] == result["artifacts"]
                ready = root / "새 설치 준비"
                before = observation.snapshot(ready)
                cache, prepared = ready / "Portal-Offline.pyz", ready / "Autograde-Institution-Python"
                row, code, _ = observation.run(root / "build", cache, "build-check", "--prepared", prepared)
                assert code == 0 and row["status"] == "built" and row["release"] == order.intake.RELEASE, row
                assert row["ok"] and row["temporary_removed"] and not row["service_started"]
                assert row["sums_sha256"] == result["sums_sha256"] and row["edition"] == edition
                assert observation.snapshot(ready) == before and len(bytes.fromhex(row["web_sha256"])) == 32
                installed = json.loads((root / "build/built.json").read_bytes())
                assert installed == {"python": {"present": observation.EDITIONS[edition] + 1, "tool": 1},
                                     "npm": {"present": 66, "optional_absent": 32}}, installed
                results[edition] = dict(result, build_verified=True, web_sha256=row["web_sha256"],
                                        build_network=False, build_observation=installed, prepared_unchanged=True)
            assert not root.exists()
    assert not work.exists()
    return dict(release=order.intake.RELEASE, target=target, editions=results, passed=True,
                synthetic_signer=True, temporary_removed=True, service_started=False, installed=False,
                production_approved=False, redistribution_approved=False)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    cli.add_argument("--media", type=_cli_path, required=True)
    cli.add_argument("--mode", choices=("guide", "macos"), required=True)
    args = cli.parse_args()
    if args.mode == "macos":
        order.intake.environment()
    elif not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
              and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB as a regular user.")
    os.umask(0o077)
    for name in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(name, signal.default_int_handler)
    order.publish(args.media, args.media / order.FOLDER, verify=True)
    print(json.dumps(mac(args.media) if args.mode == "macos" else guides(), sort_keys=True, indent=2))
