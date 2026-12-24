"""Boot the actual dual-listener CLI and roll back only the selected HTTP transport."""
import base64
from contextlib import closing, contextmanager
from http.client import HTTPConnection
import json
from pathlib import Path
import socket
import subprocess
import sys
import time

import pytest


@contextmanager
def _portal(config, api):
    process = subprocess.Popen([sys.executable, "-u", "-m", "autograde.pilot_portal_cli",
                                "--config", str(config), "--isolated"],
                               cwd=Path(__file__).resolve().parents[2], stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, text=True)
    try:
        deadline = time.monotonic() + 20
        while process.poll() is None:
            try:
                with closing(HTTPConnection("127.0.0.1", api, timeout=2)) as connection:
                    connection.request("GET", "/readyz")
                    response = connection.getresponse()
                    if response.status == 200 and json.loads(response.read()) == {"status": "ready"}:
                        break
            except OSError:
                pass
            assert time.monotonic() < deadline, "API never ready"
            time.sleep(.05)
        assert process.poll() is None
        yield process
    finally:
        if process.poll() is None:
            process.terminate()
        try:
            output, errors = process.communicate(timeout=25)
        except subprocess.TimeoutExpired:
            process.kill()
            process.communicate()
            raise
        assert process.returncode == 0, (output, errors)
        assert json.loads(output)["http_server"] in {"uvicorn-asgi", "builtin-pilot"}
        assert "Traceback" not in errors


def test_loopback_restart_rollback_and_operations_panel(tmp_path, isolated_image, isolated_runtime):
    pytest.importorskip("uvicorn", minversion="0.54.0")
    with socket.socket() as a, socket.socket() as b:
        a.bind(("127.0.0.1", 0))
        b.bind(("127.0.0.1", 0))
        api, web = a.getsockname()[1], b.getsockname()[1]
    config = tmp_path / "portal.csv"
    root = tmp_path / "state"
    data = (f"key,value\ncourse_key,come2201\ndata_root,state\n"
            f"public_base_url,https://api.example.edu\nlisten,127.0.0.1\nport,{api}\n"
            f"web_public_base_url,https://web.example.edu\nweb_port,{web}\n"
            f"grading_runtime,{isolated_runtime}\nroster_bootstrap_mode,web\nseed_pilot_courses,false\n"
            f"instructor_assignment_web_enabled,true\ninstructor_assignment_languages,python\n"
            f"instructor_runner_image,{isolated_image}\n")
    saved_token = None
    for transport in ("uvicorn-asgi", "builtin-pilot", "uvicorn-asgi"):
        config.write_text(data + f"http_server,{transport}\n")
        with _portal(config, api):
            token = (root / "platform-instructor-token").read_bytes().strip()
            if saved_token is None:
                saved_token = token
            assert saved_token == token
            with closing(HTTPConnection("127.0.0.1", web, timeout=4)) as client:
                client.request("GET", "/readyz")
                response = client.getresponse()
                assert response.status == 200 and json.loads(response.read()) == {"status": "ready"}
                client.request("GET", "/instructor/operations")
                response = client.getresponse()
                assert b'operations-http' not in response.read()
                auth = "Basic " + base64.b64encode(b"instructor:" + token).decode()
                client.request("GET", "/instructor/operations", headers={"Authorization": auth})
                response = client.getresponse()
                page = response.read().decode()
                assert response.status == 200 and response.getheader("Cache-Control") == "no-store"
                assert 'id="operations-http"' in page and token.decode() not in page
                assert ("Uvicorn" in page) == (transport == "uvicorn-asgi")
                assert "내장 파일럿 서버" in page or "Uvicorn" in page
