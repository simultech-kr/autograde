"""Exercise a seat tool against one disposable macOS installation of the same release.

Run with the regular account's Python 3.12 QA environment and -IB. Both
observations use this same Mac: A at first startup, B after restore. This
checks the delivered CLI and real HTTPS routes, not two physical LAN seats.
The new output directory receives trial.json, seat-A.json and seat-B.json.
"""
from argparse import ArgumentParser
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from datetime import timedelta
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
original = sys.path[:]
sys.path[:0] = [str(HERE), str(ROOT)]
try:
    import check_account_acceptance as acceptance
    import check_account_release as app
    import classroom_https
    from institution_guard import check_ports
    from scripts.delivery_signature.verify import _unique
    from scripts.qa_files import _cli_path, _read, _require
    from scripts.site55 import receipt
    from scripts.site55.catalog import APPLICATION, LABELS, VERSION
    from scripts.site55.versions import RELEASES, identify
finally:
    sys.path[:] = original


def _certificate(stage):
    # The original two-hour fixture intentionally triggers the 14-day warning.
    # Change only the lifetime of this disposable issuer and its loopback leaf.
    def lifetime(**kwargs):
        return timedelta(days=30) if kwargs == {"hours": 2} else timedelta(**kwargs)

    with patch.object(classroom_https, "timedelta", lifetime):
        return classroom_https._certificate(stage)


def _urls(root, web):
    profile = json.loads(_read(root / "deployment.json", 64 << 10), object_pairs_hook=_unique)
    origins = profile["web_url"], profile["api_url"]
    for url in origins:
        match = re.fullmatch(r"https://127\.0\.0\.1:([1-9][0-9]{3,4})", url)
        _require(match and 1024 <= int(match[1]) <= 65535, "Use the assigned test ports")
    _require(origins[0] == web.public_base_url and origins[0] != origins[1], "Check the two test origins")
    return origins


class SeatError(Exception):
    """Only locally known stage, field and error codes can reach the operator."""


class Seats:
    def __init__(self, work, tool, pin, *, release=55):
        self.work = work
        self.home = work / "seats"
        self.home.mkdir(mode=0o700)
        self.version, application = identify(release)
        self.tool = self.home / application
        self.pin = pin
        _require(tool.name == application and acceptance.base._digest(pin), "Use the reviewed seat tool")
        self.tool.write_bytes(app.install.read(tool, 4 << 20, pin))
        self.visit = secrets.token_hex(16)
        self.origins = None
        self.records = {}
        self.tls = work / "seat-tls"
        self.tls.mkdir(mode=0o700)
        self.context = _certificate(self.tls)
        self.ca = self.tls / "ca.pem"
        self.ca_pin = sha256(_read(self.ca, 16384)).hexdigest()

    def proxy_config(self, root, config, web):
        """Reuse the exact loopback listeners and routes. Never rewrite the installed configuration."""
        expected = "app/trial/s" if self.version == "R10.49.61" else "install/s"
        _require(root == self.work / expected and config == root / "config/nginx.conf",
                 "Unexpected test root")
        origins = _urls(root, web)
        if not self.records:
            self.origins = origins
        _require(len(self.records) < 2 and self.origins == origins, "Changed HTTPS test site")
        source = _read(config, 256 << 10).decode("utf-8")
        listeners = re.findall(r"^\s*listen\s+([^;]+);", source, flags=re.M)
        _require(listeners == [url.removeprefix("https://") + " ssl" for url in origins], "Unexpected listener")
        for name in ("leaf.pem", "leaf.key"):
            path = str(root.parent / name)
            _require(source.count(path) == 2, "Check the test certificates")
            source = source.replace(path, str(self.tls / name))
        proxy = self.tls / f"nginx-{'AB'[len(self.records)]}.conf"
        with proxy.open("x", encoding="utf-8") as output:
            output.write(source)
        return proxy

    def command(self, *args, reply=None):
        portal, api = self.origins
        _require(sha256(_read(self.tool, 4 << 20)).hexdigest() == self.pin, "Changed seat tool")
        # No inherited credentials, proxies, Docker socket, TLS exceptions or OS trust changes.
        env = dict(HOME=str(self.home), TMPDIR=str(self.home), PATH=os.defpath,
                   LANG="en_US.UTF-8", SSL_CERT_FILE=str(self.ca))
        cmd = [sys.executable, "-ISB", self.tool, "--portal-url", portal, "--api-url", api,
               "--visit", self.visit, *args, "--json"]
        channel = {"stdin": subprocess.DEVNULL} if reply is None else {"input": reply}
        return subprocess.run(cmd, env=env, cwd=self.home, timeout=120, **channel,
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    def observe(self):
        _require(sha256(_read(self.ca, 16384)).hexdigest() == self.ca_pin, "Changed test CA")
        seat = "AB"[len(self.records)]
        path = self.home / f"seat-{seat}.json"
        _require(not os.path.lexists(path), "Use a new receipt")
        before = int(time.time())
        response = self.command("--seat", seat, "--report", path)
        after = int(time.time())
        if not path.exists():
            raise SeatError(seat, "report", "missing")
        raw = receipt.read(path)
        target = sha256("\n".join((self.visit, *self.origins)).encode("ascii")).hexdigest()
        with patch.object(receipt, "VERSION", self.version):
            data = receipt.validate(raw, visit=self.visit, seat=seat, target=target, now=after)
        _require(response.stdout == raw and before <= data["checked_at"] <= after, "Different seat details")
        for key in LABELS:
            if data["checks"][key] != "ok":
                raise SeatError(seat, key, data["checks"][key])
        _require(response.returncode == 0 and data["passed"], "Seat command unsuccessful")
        self.records[seat] = data

    def compare(self):
        _require(list(self.records) == ["A", "B"], "Expected both startups")
        a, b = self.records.values()
        _require(a["run"] != b["run"] and a["checked_at"] <= b["checked_at"], "Reused seat receipt")
        paths = [self.home / f"seat-{seat}.json" for seat in self.records]
        result = self.command("--compare", *paths)
        expected = dict(action="compare", release=self.version, checks={k: dict(A="ok", B="ok") for k in LABELS},
                        passed=True, production_approved=False)
        if result.returncode or result.stdout != receipt.encode(expected):
            raise SeatError("AB", "compare", "failed")
        for path, data in zip(paths, self.records.values()):
            _require(receipt.read(path) == receipt.encode(data), "Changed seat file")


def _check_shutdown(origins):
    """Observe the loopback listeners after the runner has stopped, without sending requests."""
    check_ports()
    _require(len(set(origins)) == len(origins) == 2, "Wrong number of HTTPS endpoints")
    for origin in origins:
        match = re.fullmatch(r"https://127\.0\.0\.1:([1-9][0-9]{3,4})", origin)
        _require(match and 1024 <= int(match[1]) <= 65535, "Only HTTPS rehearsal ports")
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
            probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            probe.bind(("127.0.0.1", int(match[1])))


def trial(args, work):
    release = getattr(args, "release", 55)
    version, _ = identify(release)
    _require(app.upgrade.host() == "macos-arm64", "Mac only")
    seats = Seats(work, args.tool, args.sha256, release=release)
    original_proxy = app.install._proxy

    @contextmanager
    def observe_proxy(root, config, env, web):
        # The unmodified administrator readiness test requires a two-hour warning.
        # Run the normal-validity seat check on these same ports, stop its proxy,
        # then let the original trial verify its own short-lived certificate.
        normal = seats.proxy_config(root, config, web)
        site = SimpleNamespace(public_base_url=web.public_base_url, demo_tls_context=seats.context)
        with original_proxy(root, normal, env, site):
            seats.observe()
        with original_proxy(root, config, env, web):
            yield

    options = SimpleNamespace(mode="install", edition=args.edition, media=args.media)
    # The shared runner lazily loads its Chrome and menu checks from this directory.
    paths = [str(HERE), str(ROOT), str(ROOT / "src"), *sys.path]
    with patch.object(sys, "path", paths), patch.object(app.install, "_proxy", observe_proxy):
        driver = app
        if release == 56:
            import check_start_release as driver
            import check_start_acceptance as start
        elif release == 57:
            import check_seat_release as driver
            import check_seat_acceptance as start
        elif release == 58:
            import check_operations_release as driver
            import check_operations_release_receipts as start
        elif release == 59:
            import check_mac_refresh_release as driver
            import check_mac_refresh_receipts as start
        _require(version == driver.current.VERSION, "Different installer release")
        report = driver.trial(options, work)
    page = work / f"Autograde-Server-Operations-{version}/START.html"
    origin = f"Autograde-Server-{version}-{args.edition}-macos-arm64.zip"
    pages = {origin: sha256(_read(page, 8 << 20)).hexdigest()}
    expected = (start.expected(args.edition, "install", pages, {}) if release >= 56 else
                acceptance._mac(args.edition, "install", pages))
    acceptance.base._exact(report, expected, "trial")
    _require(report["navigation"]["installed_menu"]["chrome"] ==
             report["account_checks"]["admin"]["browser"]["chrome"], "Inconsistent trial browser")
    seats.compare()
    if release >= 57:
        _require(report["clean_stops"] == 2, "Unconfirmed server shutdown")
        _check_shutdown(seats.origins)
    return {"trial.json": report, **{f"seat-{key}.json": data for key, data in seats.records.items()}}


@contextmanager
def _quiet():
    # Also suppress inherited native child descriptors (Nginx, Chrome), not just Python logging.
    with open(os.devnull, "w") as sink, redirect_stdout(sink), redirect_stderr(sink):
        out, err = os.dup(1), os.dup(2)
        try:
            os.dup2(sink.fileno(), 1)
            os.dup2(sink.fileno(), 2)
            yield
        finally:
            os.dup2(out, 1)
            os.dup2(err, 2)
            os.close(out)
            os.close(err)


class Parser(ArgumentParser):
    def error(self, message):
        self.exit(2, "Check the QA environment and options with --help.\n")


def main(argv=None):
    parser = Parser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--release", choices=RELEASES, type=int, default=55)
    parser.add_argument("--edition", choices=("standard", "google"), required=True)
    parser.add_argument("--media", type=_cli_path, required=True, help="Parent of Autograde-Server-R10.49.N")
    parser.add_argument("--tool", type=_cli_path, required=True, help="Autograde-Seats-R10.49.N.pyz")
    parser.add_argument("--sha256", required=True, help="Independent SHA-256 of the seat tool")
    parser.add_argument("--output", type=_cli_path, required=True, help="New private directory outside the media")
    args = parser.parse_args(argv)
    if not (__debug__ and sys.flags.isolated and sys.flags.dont_write_bytecode
            and sys.version_info[:2] == (3, 12) and os.getuid() == os.geteuid() != 0):
        parser.error("Use Python 3.12 -IB as a regular user")
    phase = "inputs"
    try:
        _require(args.media.is_dir() and args.media.resolve(strict=True) == args.media
                 and args.output.parent.resolve(strict=True) == args.output.parent
                 and not os.path.lexists(args.output) and not args.output.is_relative_to(args.media), "Output location")
        phase = "install"
        with _quiet(), app.exclusive_rehearsal(), TemporaryDirectory(
                prefix="ag-seat-", dir=Path("/tmp").resolve()) as tmp:
            results = trial(args, Path(tmp))
        phase = "output"
        args.output.mkdir(mode=0o700)
        for name, result in results.items():
            if name == "trial.json":
                with (args.output / name).open("x", encoding="utf-8") as out:
                    json.dump(result, out, indent=2, allow_nan=False, sort_keys=True)
                    out.write("\n")
            else:
                receipt.write(args.output / name, result)
    except SeatError as error:
        seat, key, code = error.args
        print(json.dumps(dict(ok=False, error="seat", seat=seat, check=key, code=code)), file=sys.stderr)
        return 1
    except (Exception, KeyboardInterrupt):
        print(json.dumps(dict(ok=False, error=phase)), file=sys.stderr)
        return 1
    print(json.dumps(dict(ok=True, release=identify(args.release)[0], edition=args.edition, loopback=True,
                          synthetic=True, physical_seats=False, production_approved=False)))
    return 0


if __name__ == "__main__":
    os.umask(0o077)
    raise SystemExit(main())
