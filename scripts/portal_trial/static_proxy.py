"""Temporary loopback HTTPS for the Mac classroom's verified in-memory portal."""
from contextlib import ExitStack, contextmanager
import os
from pathlib import Path
import socket
import ssl
import subprocess
import tempfile
from threading import Thread
import time


def _wait_tls(process, context, port):
    for _ in range(60):
        if process.poll() is not None:
            raise RuntimeError("임시 수업의 HTTPS 프록시가 시작되지 않았습니다.")
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=2) as stream:
                with context.wrap_socket(stream, server_hostname="127.0.0.1"):
                    return
        except ssl.SSLCertVerificationError:
            raise
        except OSError:
            time.sleep(.1)
    raise RuntimeError("임시 수업의 HTTPS 연결을 확인하지 못했습니다.")


class StaticProxy:
    """Use the pinned classroom helpers and pre-verified portal.load() result."""

    http_server = "builtin-pilot"
    nginx = "native"

    def __init__(self, https, portal, pages, image, worker_count=2):
        self.https = https
        self.portal = portal
        self.pages = pages
        self.image = image
        self.worker_count = worker_count

    @contextmanager
    def __call__(self, web, api):
        https = self.https
        if os.getuid() == 0 or https.LOOPBACK != "127.0.0.1":
            raise ValueError("일반 사용자 계정에서 로컬 전용 수업으로 실행하세요.")
        with ExitStack() as stack:
            # Keep the ephemeral CA, key and Nginx state outside the installation.
            tmp = stack.enter_context(tempfile.TemporaryDirectory(prefix="autograde-static-"))
            folder = Path(tmp).resolve(strict=True)
            context = https._certificate(folder)
            self.ca_path = folder / "ca.pem"
            server = stack.enter_context(self.portal.Portal(self.pages, 0))
            if server.server_address[0] != https.LOOPBACK:
                raise ValueError("로컬 전용 포털 주소를 확인하세요.")
            worker = Thread(target=server.serve_forever, kwargs={"poll_interval": .1},
                            name="autograde-static-portal", daemon=True)
            worker.start()
            # Unwind in order: proxy, serving loop, thread, socket, TLS directory.
            stack.callback(worker.join)
            stack.callback(server.shutdown)
            ports = https._ports(2)
            self.configured_factory, self.configured_workers = https._deploy(
                folder, self.image, (web.server_port, api.server_port, server.server_port), ports,
                native=True, http_server=self.http_server, worker_count=self.worker_count)
            proc = subprocess.Popen(["nginx", "-p", str(folder) + "/", "-c", str(folder / "config/nginx.conf"),
                                     "-g", "daemon off;"], stdin=subprocess.DEVNULL)
            stack.callback(https._stop, proc)
            for port in ports:
                _wait_tls(proc, context, port)
            yield tuple(f"https://{https.LOOPBACK}:{port}" for port in ports), context
