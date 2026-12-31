"""Exercise the actual school and supplier CLIs in isolated, disposable Mac workspaces."""
from argparse import ArgumentParser
from contextlib import contextmanager
import json
import os
from pathlib import Path
import signal
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT)]
from check_classroom55_receipt_cli import launch, snapshot, private
from scripts.service_school import distribution as kit
from scripts.school_ledger import status
from scripts.qa_files import _cli_path

ORG = "ORG-TEST00000001"
ACTOR = "OP-TEST"
TARGET = "macos-arm64"
LEDGER = ROOT / "scripts/service_ledger.py"
STANDARD, GOOGLE = "ORD-TRIAL0000001", "ORD-TRIAL0000002"
SSH = "/usr/bin/ssh-keygen"
PYTHON = [sys.executable, "-ISB"]


@contextmanager
def signer():
    # This directory is never passed to the issuer or receiver.
    with TemporaryDirectory(prefix="ag-test-only-") as tmp:
        secret = Path(tmp).resolve(strict=True)
        launch(secret, SSH, "-q", "-t", "ed25519", "-N", "", "-C", "synthetic", "-f", "signer")
        key = (secret / "signer.pub").read_bytes()
        pin = launch(secret, SSH, "-lf", "signer.pub", "-E", "sha256").decode().split()[1]

        def sign(data, namespace):
            return launch(secret, SSH, "-Y", "sign", "-n", namespace, "-f", "signer",
                          "-O", "hashalg=sha512", data=data)
        yield key, pin, sign
    assert not secret.exists()


class Trial:
    def __init__(self, media, work, key, pin, sign):
        self.media, self.work, self.pin, self.sign = media, work, pin, sign
        self.db, self.public = work / "supplier.sqlite3", work / "trial.pub"
        self.public.write_bytes(key)
        self.commands, self.responses, self.observations = [], {}, {}
        self.supplier("init")
        for folder, name, expected in ((kit.order.FOLDER, "offline.json", kit.order.CATALOG),
                                       (kit.order.original.FOLDER, "delivery.json", kit.order.original.CATALOG)):
            catalog = (media / folder / name).read_bytes()
            assert kit.digest(catalog) == expected
            (work / (name + ".sig")).write_bytes(sign(catalog, kit.order.io.NAMESPACE))

    def supplier(self, action, *args, db=None, reject=None):
        command = [*PYTHON, LEDGER, action, "--db", db or self.db, *args]
        proc = subprocess.run(command, cwd=self.work, input=b"", capture_output=True, timeout=240)
        assert not proc.stderr and proc.stdout, (action, proc.returncode)
        row = json.loads(proc.stdout)
        assert not row["production_approved"] and row["ok"] == (not reject)
        assert proc.returncode == int(bool(reject)) and (not reject or row["stage"] == reject), (action, row.get("stage"))
        assert self.pin.encode() not in proc.stdout and os.fsencode(self.work) not in proc.stdout
        self.commands.append(action + ("/" + reject if reject else ""))
        return row

    def rows(self, db=None):
        return {r["order_id"]: r for r in self.supplier("show", db=db)["rows"]}

    def order(self, edition, number, prior=None):
        room = self.work / edition
        room.mkdir(mode=0o700)
        with ZipFile(self.media / kit.ZIP) as archive:
            files = {"tool/" + n for n in (kit.TOOL, "START.html", "SHA256SUMS")}
            assert sorted(archive.namelist()) == sorted(files)
            (room / "tool").mkdir(mode=0o700)
            for name in files:
                (room / name).write_bytes(archive.read(name))
        assert kit.digest((room / "tool" / kit.TOOL).read_bytes()) == kit.PIN
        shipment = room / "shipment"
        shipment.mkdir(mode=0o700)
        profile = ["--expect", edition, "--target", TARGET, "--fingerprint", self.pin]
        args = [*PYTHON, kit.order.__file__, "issue", "--media", self.media, "--desk", self.media / kit.order.FOLDER,
                "--public-key", self.public, "--signature", self.work / "delivery.json.sig",
                "--offline-signature", self.work / "offline.json.sig", "--output", shipment / "order", *profile]
        result = json.loads(subprocess.check_output(args, cwd=self.work, stdin=subprocess.DEVNULL, timeout=180))
        assert result["offline_signature_verified"] and result["orders_created"] == 1
        identity = ["--institution", ORG, "--order-id", number, "--actor", ACTOR]
        params = identity + ["--shipment", shipment, "--media", self.media]
        replace = ["--replaces", prior] if prior else []
        draft = self.supplier("draft", *params, *profile, *replace)
        assert draft["state"] == "draft"
        rows = self.rows()
        assert rows[number]["release"] == kit.VERSION and (not prior or rows[prior]["state"] == "active")
        self.supplier("release", *params, reject="transition")
        self.supplier("activate", *params, reject="support")
        assert self.rows() == rows
        note = (shipment / "support/dispatch.json").read_bytes()
        detail = json.loads(note)
        assert kit.digest(note) == draft["dispatch_sha256"] and detail["receiver_sha256"] == kit.PIN
        assert detail["institution"] == ORG and detail["order_id"] == number and len(detail["files"]) == 11
        assert detail["edition"] == edition and detail["target"] == TARGET and detail["release"] == kit.VERSION
        sig = shipment / "support/dispatch.json.sig"
        sig.write_bytes(self.sign(note, kit.receipt.NAMESPACE))
        assert self.supplier("activate", *params)["state"] == "active"
        assert self.supplier("release", *params)["release_checked"]
        return room, params

    def launch(self, room, *answers, renew=False, failure=None):
        cmd = [*PYTHON, "tool/" + kit.TOOL, *(["--new"] if renew else [])]
        proc = subprocess.run(cmd, text=True, input="\n".join(answers) + "\n", cwd=room,
                              capture_output=True, timeout=180)
        assert proc.returncode == int(bool(failure)), (room.name, failure, proc.returncode, proc.stderr[:180])
        assert not failure or failure in proc.stderr, (failure, proc.stderr[:180])
        assert self.pin not in proc.stdout + proc.stderr and str(room) not in proc.stdout + proc.stderr
        return proc.stdout

    def exchange(self, room, number, state):
        current = state == "active"
        suffix = "000001" if current else "000002"
        folder = room / "checks" / ("request-" + suffix)
        shipment = room / "shipment"
        before = snapshot(shipment)
        details = [room.name, ORG, number, self.pin]
        if current:
            self.launch(room, room.name, "ORG-TEST00000009", number, self.pin, failure="기관 코드")
            assert not folder.exists()
        reported = self.launch(room, *([] if current else ["yes"]), *details, renew=not current)
        assert "request-" + suffix in reported and "response.json.sig" in reported
        assert "request-" + suffix in self.launch(room)
        # The only file sent to the supplier is a copy of the request.
        transfer = self.work / ("reply-" + room.name + "-" + suffix)
        transfer.mkdir(mode=0o700)
        request, reply, signature = (transfer / f for f in ("request.json", "response.json", "response.json.sig"))
        request.write_bytes((folder / request.name).read_bytes())
        assert all(x.encode() not in request.read_bytes() for x in details)
        row = self.supplier("respond", "--request", request, "--output", reply)
        assert row["state"] == state and row["signing_required"]
        signature.write_bytes(self.sign(reply.read_bytes(), status.NAMESPACE))
        check = ["--request", request, "--response", reply, "--signature", signature, "--public-key", self.public]
        assert self.supplier("confirm", *check)["state"] == state
        if current:
            self.responses[number] = check
        (folder / reply.name).write_bytes(reply.read_bytes())
        self.launch(room, failure="한 개만")
        (folder / signature.name).write_bytes(signature.read_bytes())
        ready = folder / "verified"
        assert not ready.exists() and snapshot(shipment) == before
        if not current:
            self.launch(room, "yes", failure="교체" if state == "replaced" else "취소")
            assert (folder / (state + ".txt")).exists() and not ready.exists()
            self.supplier("confirm", *self.responses[number], reject="outdated")
            assert snapshot(shipment) == before
            return
        assert "확인만 마쳤습니다" in self.launch(room, "") and not ready.exists()
        assert "verified/classroom/START.html" in self.launch(room, "yes")
        private(ready)
        raw = json.loads(reply.read_bytes())
        assert json.loads((ready / "status.json").read_bytes()) == raw
        classroom = ready / "classroom"
        record = json.loads((classroom / "receipt.json").read_bytes())
        assert record["verified_signatures"] == 3 and record["verified_files"] == 11
        assert record["receiver_sha256"] == kit.PIN and record["release"] == kit.VERSION
        assert record["dispatch_sha256"] == raw["dispatch_sha256"]
        assert record["edition"] == room.name and not record["installed"] and not record["service_started"]
        app = classroom / "ready/Portal-Offline.pyz"
        assert kit.digest(app.read_bytes()) == kit.order.profiles()[room.name + "-" + TARGET]["sha256"]
        verified = json.loads(subprocess.check_output([*PYTHON, app, "verify"], cwd=room, timeout=120))
        assert verified["ok"] and verified["status"] == "verified" and verified["release"] == kit.VERSION
        markers = (classroom / "START.html").read_text()
        assert raw["issued_at"] in markers and "서명 4개 확인 완료" in markers and "@@" not in markers
        assert self.pin not in markers and number not in markers and ORG not in markers
        snapshot_before = snapshot(ready)
        self.launch(room, "yes", failure="이미 있습니다")
        assert snapshot_before == snapshot(ready) and snapshot(shipment) == before
        self.observations[room.name] = dict(files=record["verified_files"], verified_signatures=4,
                prepared=record["prepared_server_files"], grader=record["runner_image"], existing_unchanged=True,
                wrong_institution_refused=True, unsigned_activation_refused=True, check_only=True,
                kit_verified=True, response_time_visible=True, partial_refused=True)

    def trial(self):
        first, first_args = self.order("standard", STANDARD)
        self.exchange(first, STANDARD, "active")
        previous = snapshot(first / "checks/request-000001/verified")
        second, second_args = self.order("google", GOOGLE, STANDARD)
        assert self.rows()[STANDARD]["replaced_by"] == GOOGLE
        self.supplier("release", *first_args, reject="transition")
        self.exchange(first, STANDARD, "replaced")
        self.exchange(second, GOOGLE, "active")
        current = snapshot(second / "checks/request-000001/verified")
        assert self.supplier("cancel", *second_args[:6], "--reason", "withdrawn")["state"] == "cancelled"
        self.supplier("release", *second_args, reject="transition")
        self.exchange(second, GOOGLE, "cancelled")
        backup, restored = (self.work / f"{name}.sqlite3" for name in ("backup", "restored"))
        saved = self.supplier("backup", "--output", backup)
        assert saved["records"] == 2
        self.supplier("restore", "--sha256", saved["sha256"], "--output", restored, db=backup)
        rows = self.rows()
        assert rows == self.rows(restored) and rows[GOOGLE]["state"] == "cancelled"
        assert rows[STANDARD]["state"] == "replaced"
        assert previous == snapshot(first / "checks/request-000001/verified")
        assert current == snapshot(second / "checks/request-000001/verified")
        views = [landing(p / "checks/request-000001/verified/classroom") for p in (first, second)]
        return dict(release=kit.VERSION, passed=True, mac=self.observations, ledger_actions=self.commands,
                    histories={r["edition"]: [e["event"] for e in r["history"]] for r in rows.values()},
                    replaced_refused=True, cancelled_refused=True, old_response_not_confirmed=True,
                    backup_compared=True, active_receipts_preserved=True, pages=views,
                    synthetic=True, production_approved=False, redistribution_approved=False,
                    service_started=False, server_installed=False, grader_launched=False)


def landing(room):
    from playwright.sync_api import sync_playwright
    from urllib.parse import urlsplit, unquote
    url = (room / "START.html").as_uri()
    events, links = [], []
    with sync_playwright() as pw, pw.chromium.launch(channel="chrome", chromium_sandbox=True) as browser:
        with browser.new_context(offline=True, accept_downloads=False, service_workers="block") as ctx:
            ctx.on("request", lambda r: events.append("request") if r.url != url else None)
            ctx.on("weberror", lambda _: events.append("error"))
            ctx.on("console", lambda msg: events.append("console") if msg.type == "error" else None)
            page = ctx.new_page()
            page.goto(url)
            assert "서명 4개" in page.locator("main").inner_text()
            info = json.loads((room.parent / "status.json").read_bytes())
            assert info["issued_at"] == page.locator("#issued").inner_text()
            for link in page.locator("a").all():
                href = link.get_attribute("href")
                parsed = urlsplit(href)
                path = (room / unquote(parsed.path)).resolve(strict=True)
                assert not parsed.scheme and path.is_relative_to(room.parent) and path.is_file()
                if parsed.fragment:
                    assert f'id="{parsed.fragment}"' in path.read_text()
                links.append(href)
            for width in (320, 390, 768, 1280):
                page.set_viewport_size(dict(width=width, height=870))
                for theme in ("light", "dark"):
                    page.emulate_media(color_scheme=theme)
                    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            assert not events and len(links) == 8 and not ctx.cookies()
    return dict(links=links, layouts=8, requests=0)


def run(media):
    assert kit.order.offline.local_target() == TARGET
    reviewed = kit.build(media, media / kit.ZIP, check=True)
    with TemporaryDirectory(prefix="ag-school-eval-") as temp:
        work = Path(temp).resolve(strict=True)
        with signer() as (key, pin, sign):
            run = Trial(media, work, key, pin, sign)
            result = run.trial()
        assert reviewed == kit.build(media, media / kit.ZIP, check=True)
        size = sum(s.st_size for p in work.rglob("*") if stat.S_ISREG((s := p.lstat()).st_mode))
    assert not work.exists()
    return dict(result, tool_sha256=kit.PIN, zip_sha256=reviewed["zip_sha256"], scratch_bytes=size, temporary_removed=True)


if __name__ == "__main__":
    cli = ArgumentParser(allow_abbrev=False, description=__doc__)
    cli.add_argument("--media", required=True, type=_cli_path)
    args = cli.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and
            sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        cli.error("Run with Python 3.12 -IB as a regular user.")
    os.umask(0o077)
    for name in (signal.SIGTERM, signal.SIGHUP):
        signal.signal(name, signal.default_int_handler)
    print(json.dumps(run(args.media), sort_keys=True, indent=2))
