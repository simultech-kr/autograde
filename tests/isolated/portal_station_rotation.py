"""Replace and restore only a disposable classroom's two loopback TLS listeners."""
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from ipaddress import ip_address
import json
import os
import re
import socket
import ssl
import subprocess
from tempfile import TemporaryDirectory
import time
from pathlib import Path
from urllib.parse import urlsplit

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID


def _issue(folder):
    """Fresh keypair and isolated test CA. The issuer key is never written out."""
    issuer = ec.generate_private_key(ec.SECP256R1())
    key = ec.generate_private_key(ec.SECP256R1())
    now = datetime.now(timezone.utc)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Autograde synthetic class replacement")])

    def builder(subject, private, days):
        return (x509.CertificateBuilder().issuer_name(name).subject_name(subject)
                .serial_number(x509.random_serial_number()).public_key(private.public_key())
                .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=days)))

    ca = (builder(name, issuer, 31)
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(issuer.public_key()), False)
          .sign(issuer, hashes.SHA256()))
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "127.0.0.1")])
    leaf = (builder(subject, key, 30)
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ip_address("127.0.0.1"))]), False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(issuer.public_key()), False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .sign(issuer, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    (folder / "ca.pem").write_bytes(ca.public_bytes(pem))
    (folder / "leaf.pem").write_bytes(leaf.public_bytes(pem))
    with os.fdopen(os.open(folder / "leaf.key", os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "wb") as stream:
        stream.write(key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))


def _processes(root):
    with socket.socket(socket.AF_UNIX) as connection:
        connection.settimeout(3)
        connection.connect(str(root / "run/control.sock"))
        connection.sendall(b"status\n")
        status = json.loads(connection.recv(8192))
    assert status["running"] and set(status["processes"]) == {"portal", "web"}
    return status["processes"]


def _live_cert(root, ports, folder):
    # New workers may take a moment to inherit both listeners. Require the exact
    # new leaf and a chain accepted by this subprocess's isolated trust anchor.
    expected = x509.load_pem_x509_certificate((folder / "leaf.pem").read_bytes())
    ctx = ssl.create_default_context(cafile=str(folder / "ca.pem"))
    for port in ports:
        deadline = time.monotonic() + 10
        while True:
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=2) as conn, \
                        ctx.wrap_socket(conn, server_hostname="127.0.0.1") as stream:
                    assert stream.getpeercert(True) == expected.public_bytes(serialization.Encoding.DER)
                break
            except OSError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(.1)
    return int(expected.not_valid_after_utc.timestamp())


def _reload(root):
    cmd = ["nginx", "-p", str(root) + "/", "-c", root / "config/nginx.conf"]
    for args in (["-t"], ["-s", "reload"]):
        subprocess.run([*cmd, *args], capture_output=True, check=True, timeout=10)


@contextmanager
def renewed(root, web, api):
    """Only the explicitly requested clean-install rehearsal is eligible."""
    stage = root.parent
    conf = root / "config/nginx.conf"
    urls = [web.public_base_url, api.public_base_url]
    if (not __debug__ or root != root.resolve() or root.name != "server" or
            stage.parent != Path("/tmp").resolve() or not stage.name.startswith("ag-setup-") or
            conf.resolve() != conf or len(set(urls)) != 2 or
            not all(re.fullmatch(r"https://127\.0\.0\.1:\d{4,5}", url) for url in urls)):
        raise RuntimeError("Use only the disposable loopback classroom")
    ports = [urlsplit(url).port for url in urls]
    text = conf.read_text()
    assert re.findall(r"^\s*listen\s+([^;]+);", text, flags=re.M) == [f"127.0.0.1:{p} ssl" for p in ports]
    assert re.findall(r'^pid "([^"]+)";', text, flags=re.M) == [str(root / "run/nginx.pid")]
    assert 0 < _live_cert(root, ports, stage) - time.time() < 7300
    processes = _processes(root)
    with TemporaryDirectory(dir=stage) as tmp:
        folder = Path(tmp)
        _issue(folder)
        replacement = text
        for name in ("leaf.pem", "leaf.key"):
            assert text.count(str(stage / name)) == 2
            replacement = replacement.replace(str(stage / name), str(folder / name))
        try:
            conf.write_text(replacement)
            _reload(root)
            expires = _live_cert(root, ports, folder)
            assert expires - time.time() > 29 * 86400
            env = dict(os.environ, SSL_CERT_FILE=str(folder / "ca.pem"))
            command = [root / ".venv/bin/python", "-I", "-m", "autograde.operations_cli",
                       "public-check", "--config", root / "pilot.csv"]
            record = json.loads(subprocess.check_output(command, cwd=root, env=env, timeout=45))
            assert record["ok"] and record["result"]["state"] == "ok"
            rows = record["result"]["checks"]
            assert set(rows) == {"public_next", "public_web", "public_api", "ide_api"}
            assert all(row["state"] == "ok" and row["http_status"] == 200 and
                       row["tls_not_after"] == expires for row in rows.values())
            yield folder
        finally:
            conf.write_text(text)
            _reload(root)
            assert 0 < _live_cert(root, ports, stage) - time.time() < 7300
            assert _processes(root) == processes
