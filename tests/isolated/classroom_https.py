"""Temporary, verified HTTPS for the same Nginx routes as an institution install."""
from __future__ import annotations

from contextlib import ExitStack, contextmanager
from datetime import datetime, timedelta, timezone
import http.client
import ipaddress
import os
from pathlib import Path
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import time

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scripts/deploy"))
try:
    from deployment_config import RUNTIME_DIRECTORIES, render_installation
    from deploy import portal_readiness
finally:
    sys.path.pop(0)

LOOPBACK = "127.0.0.1"


def _certificate(folder):
    """Short-lived issuer stays in memory. Never modify the OS trust store."""
    now = datetime.now(timezone.utc)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Autograde synthetic class")])

    def base(subject, public):
        return (x509.CertificateBuilder().issuer_name(ca_name).subject_name(subject)
                .serial_number(x509.random_serial_number()).public_key(public)
                .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(hours=2)))

    ca = (base(ca_name, ca_key.public_key())
          .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
          .add_extension(x509.KeyUsage(False, False, False, False, False, True, True, False, False), critical=True)
          .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), False)
          .sign(ca_key, hashes.SHA256()))
    cert = (base(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, LOOPBACK)]), key.public_key())
            .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address(LOOPBACK))]), False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
            .sign(ca_key, hashes.SHA256()))
    pem = serialization.Encoding.PEM
    (folder / "leaf.pem").write_bytes(cert.public_bytes(pem))
    (folder / "leaf.key").write_bytes(key.private_bytes(pem, serialization.PrivateFormat.PKCS8,
                                                        serialization.NoEncryption()))
    (folder / "leaf.key").chmod(0o600)
    ca_path = folder / "ca.pem"
    ca_path.write_bytes(ca.public_bytes(pem))
    return ssl.create_default_context(cafile=str(ca_path))


def _ports(count):
    with ExitStack() as stack:
        listeners = [stack.enter_context(socket.socket()) for _ in range(count)]
        for listener in listeners:
            listener.bind((LOOPBACK, 0))
        return [listener.getsockname()[1] for listener in listeners]


def _stop(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=10)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=10)


def _launch_next(stack, root, port):
    if not (root / ".next/BUILD_ID").is_file():
        raise ValueError("Build the Next.js server with npm run build before HTTPS acceptance")
    env = {**os.environ, "NEXT_TELEMETRY_DISABLED": "1", "NODE_ENV": "production"}
    proc = subprocess.Popen(["node", "node_modules/next/dist/bin/next", "start", "-H", LOOPBACK, "-p", str(port)],
                            env=env, cwd=root, stdout=subprocess.DEVNULL)
    stack.callback(_stop, proc)
    for _ in range(120):
        if proc.poll() is not None:
            break
        conn = http.client.HTTPConnection(LOOPBACK, port, timeout=2)
        try:
            conn.request("GET", "/app/healthz")
            if conn.getresponse().status == 200 and proc.poll() is None:
                return
        except OSError:
            time.sleep(.1)
        finally:
            conn.close()
    raise RuntimeError("Next.js did not bind the disposable loopback listener")


def _deploy(folder, image, backend, public, *, native, http_server, worker_count, rubrics=False, languages=("python",)):
    from autograde.pilot_config import load_pilot_config
    from autograde.pilot_portal_cli import _validate_mode

    web_port, api_port, next_port = backend
    origin = lambda port: f"https://{LOOPBACK}:{port}"
    profile = dict(schema="autograde.deployment.v1", deployment="institution", platform="ubuntu",
                   installation_id="synthetic-https", install_dir=str(folder), runner_image=image,
                   http_server=http_server, instructor_assignment_languages="+".join(languages), worker_count=worker_count,
                   web_url=origin(public[0]), api_url=origin(public[1]), course_keys=["py101"],
                   tls_certificate=str(folder / "leaf.pem"), tls_key=str(folder / "leaf.key"),
                   allowed_cidrs=["127.0.0.1/32"] if native else ["192.168.0.0/16", "172.16.0.0/12", "10.0.0.0/8"])
    if rubrics:
        from scripts.deploy.installation_profile import render_installation as render_candidate
        profile["instructor_rubric_web_enabled"] = True
        files = render_candidate(profile, ROOT, folder)
    else:
        files = render_installation(profile, ROOT, folder)
    for name in RUNTIME_DIRECTORIES:
        (folder / name).mkdir(mode=0o700, parents=True, exist_ok=True)
    # Validate the installer's actual CSV and the selected transport's runtime
    # dependencies. Bind only the disposable ports owned by this rehearsal.
    config = folder / "pilot.csv"
    config.write_text(files["pilot.csv"], encoding="utf-8")
    values = load_pilot_config(config).values
    assert values["http_server"] == http_server
    assert values["bundle_worker_count"] == worker_count, "Rendered worker count differs from the requested capacity"
    assert values["instructor_assignment_languages"] == languages
    assert values.get("instructor_rubric_web_enabled", False) is rubrics
    factory = _validate_mode(values, isolated=True)
    for name in ("config/nginx.conf", "config/nginx-next.locations.conf"):
        content = files[name]
        upstream = LOOPBACK if native else "host.docker.internal"
        for old, new in zip((18081, 18080, 18082), backend):
            content = content.replace(f"127.0.0.1:{old}", f"{upstream}:{new}")
        if native:
            for port in public:
                content = content.replace(f"listen {port} ssl;", f"listen {LOOPBACK}:{port} ssl;")
        # Non-root master has no reason to switch user, and Docker may not know that user.
        content = re.sub(r"^user [^\n]+;\n", "", content, flags=re.MULTILINE)
        (folder / name).parent.mkdir(mode=0o700, exist_ok=True)
        (folder / name).write_text(content, encoding="utf-8")
    return factory, values["bundle_worker_count"]


def _docker_proxy(stack, image, folder, nginx, ports):
    if not re.fullmatch(r"(?:docker.io/library/)?nginx@sha256:[0-9a-f]{64}", image):
        raise ValueError("Use native or a local nginx image pinned to its repository digest")
    if sys.platform != "darwin":
        raise ValueError("On Ubuntu use --classroom-nginx native with the local nginx binary")
    publish = [arg for port in ports for arg in ("-p", f"{LOOPBACK}::{port}")]
    cid = subprocess.check_output([
        "docker", "run", "-d", "--pull=never", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
        "--user", f"{os.getuid()}:{os.getgid()}", "--entrypoint", "nginx", *publish,
        "-v", f"{folder}:{folder}", image, *nginx], text=True, timeout=30).strip()
    stack.callback(subprocess.run, ["docker", "rm", "-f", cid], check=True, stdout=subprocess.DEVNULL, timeout=30)
    external = []
    for port in ports:
        address = subprocess.check_output(["docker", "port", cid, str(port)], text=True, timeout=10).strip()
        if not re.fullmatch(r"127\.0\.0\.1:\d+", address):
            raise RuntimeError("Nginx port must be mapped only to this computer")
        external.append(int(address.split(":")[1]))
    return external


class ClassroomHTTPS:
    def __init__(self, image, nginx, next_dir, *, http_server="builtin-pilot", worker_count=4,
                 rubrics=False, languages=("python",)):
        self.image = image
        self.nginx = nginx
        self.next_dir = Path(next_dir).resolve()
        self.http_server = http_server
        self.worker_count = worker_count
        self.rubrics = rubrics
        self.languages = languages

    @contextmanager
    def __call__(self, web, api):
        native = self.nginx == "native"
        if os.getuid() == 0:
            raise ValueError("Run disposable HTTPS acceptance as a regular user")
        (ROOT / "build").mkdir(exist_ok=True)
        with ExitStack() as stack:
            folder = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="tls-class-", dir=ROOT / "build")))
            context = _certificate(folder)
            self.ca_path = folder / "ca.pem"
            next_port, *ports = _ports(3)
            _launch_next(stack, self.next_dir, next_port)
            if not native:
                ports = [20010, 20000]
            self.configured_factory, self.configured_workers = _deploy(
                folder, self.image, (web.server_port, api.server_port, next_port), ports,
                native=native, http_server=self.http_server, worker_count=self.worker_count,
                rubrics=self.rubrics, languages=self.languages)
            self.configured_rubrics = self.rubrics
            args = ["-p", str(folder) + "/", "-c", str(folder / "config/nginx.conf"), "-g", "daemon off;"]
            if native:
                proc = subprocess.Popen(["nginx", *args])
                stack.callback(_stop, proc)
            else:
                ports = _docker_proxy(stack, self.nginx, folder, args, ports)
            for port in ports:
                for attempt in range(60):
                    try:
                        with socket.create_connection((LOOPBACK, port), timeout=2) as stream:
                            with context.wrap_socket(stream, server_hostname=LOOPBACK):
                                break
                    except ssl.SSLCertVerificationError:
                        raise
                    except OSError:
                        if attempt == 59:
                            raise
                        time.sleep(.1)
            yield tuple(f"https://{LOOPBACK}:{port}" for port in ports), context


def check_portal(web, api):
    checks = portal_readiness(web.public_base_url, web.public_base_url, api.public_base_url,
                              tls_context=web.demo_tls_context)
    assert checks and all(checks.values()), checks
    return checks
