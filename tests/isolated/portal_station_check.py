"""A workstation connecting only to a disposable institution's two loopback ports."""
import base64
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import sys
from unittest.mock import patch


def exercise(root, web, api, lab, tmp_path, *, rotate=False, release="R10.46"):
    # Build the executable from this checkout. Never accept an executable from
    # the test operator, a handout or the installer under test.
    scripts = Path(__file__).resolve().parents[2] / "scripts"
    station = tmp_path / "station.pyz"
    room = os.environ.get("AUTOGRADE_STATION_ROOM")
    if room is not None and not re.fullmatch(r"[0-9a-f]{16}", room):
        raise ValueError("Invalid synthetic room id")
    metadata = runpy.run_path(str(scripts / "build_portal_station.py"))["build"](station, room=bool(room))
    if release != "R10.46":
        builder = runpy.run_path(str(scripts / "build_field_handoff.py"))
        assert room and release in (builder["CURRENT"], *builder["ISOLATED"])
        current = builder["_station"](station.read_bytes(), release)
        station.write_bytes(current)
        metadata["sha256"] = sha256(current).hexdigest()
    def run(folder, status):
        command = [sys.executable, "-IB", str(Path(__file__).resolve()), str(station),
                   str(folder / "leaf.pem"), web.public_base_url, api.public_base_url, str(lab), str(status)]
        env = dict(os.environ, SSL_CERT_FILE=str(folder / "ca.pem"))
        result = subprocess.run(command, stdout=subprocess.PIPE, check=True, timeout=110, env=env)
        return result.stdout

    original = run(root.parent, 2)
    report = json.loads(original)
    if room:
        assert report["schema"] == "autograde.station.v2" and report["room"] == room
        assert report["portal_release"] == release
    assert report["checks"]["certificate"] == "certificate_warning"
    assert not report["ok"] and not report["production_approved"]
    assert report["checks"]["python_browser"] == "ok", report["checks"]
    assert len(report["checks"]) == 11
    assert all(v == "ok" for k, v in report["checks"].items() if k != "certificate")
    print("Student workstation · 9 routes and Chrome Python passed, ephemeral TLS warning expected",
          metadata["sha256"], flush=True)
    (tmp_path / "station-report.json").write_bytes(original)
    if rotate:
        from portal_station_rotation import renewed
        with renewed(root, web, api) as folder:
            verified = run(folder, 0)
            updated = json.loads(verified)
            if room:
                assert updated["schema"] == report["schema"] and updated["room"] == room
            assert updated["ok"] and not updated["production_approved"]
            assert updated["scope"] == report["scope"] == "browser"
            # The station adds a certificate line only for warnings. The
            # installed CLI verifies TLS expiry separately on all four paths.
            assert updated["checks"] == {k: "ok" for k in report["checks"] if k != "certificate"}
        (tmp_path / "station-renewed.json").write_bytes(verified)
        evidence = dict(schema="autograde.station-rotation.v1", synthetic=True, production_approved=False,
                        station_sha256=metadata["sha256"], warning_sha256=sha256(original).hexdigest(),
                        renewed_sha256=sha256(verified).hexdigest(), renewed_public_paths=4,
                        browser=True, application_processes_unchanged=True, original_tls_restored=True)
        (tmp_path / "station-rotation.json").write_text(json.dumps(evidence, sort_keys=True) + "\n")
        print("Student workstation · renewed TLS on both listeners, public-check and Chrome Python passed, "
              "original TLS restored without restarting the application", flush=True)


def local_trial(app, cert, web, api, lab, status):
    from cryptography import x509
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from playwright.sync_api import BrowserType

    if not __debug__ or not all(re.fullmatch(r"https://127\.0\.0\.1:\d{4,5}", url) for url in (web, api)):
        raise ValueError("Dedicated loopback installation required")
    leaf = x509.load_pem_x509_certificate(Path(cert).read_bytes())
    assert "synthetic class" in leaf.issuer.rfc4514_string()
    key = leaf.public_key().public_bytes(Encoding.DER, PublicFormat.SubjectPublicKeyInfo)
    pin = base64.b64encode(sha256(key).digest()).decode()
    launch = BrowserType.launch

    def local(self, *args, **kw):
        assert kw == dict(channel="chrome")
        return launch(self, *args, **kw, args=["--ignore-certificate-errors-spki-list=" + pin])

    # The test CA and SPKI apply only inside this subprocess. The product
    # has no switch to turn off verification or to supply a Chrome flag.
    args = [app, "--portal-url", web, "--api-url", api, "--lab", lab, "--json"]
    if room := os.environ.get("AUTOGRADE_STATION_ROOM"):
        args.extend(["--room", room])
    with patch.object(BrowserType, "launch", local), patch.object(sys, "argv", args), redirect_stdout(io.StringIO()) as log:
        try:
            runpy.run_path(app, run_name="__main__")
        except SystemExit as exc:
            assert status in ("0", "2") and exc.code == int(status), log.getvalue()
        else:
            raise AssertionError("The station must return a CLI status")
    value = json.loads(log.getvalue())
    assert not any(part in log.getvalue() for part in (lab, web, api, "csrf", "cookie"))
    print(json.dumps(value))


if __name__ == "__main__":
    local_trial(*sys.argv[1:])
