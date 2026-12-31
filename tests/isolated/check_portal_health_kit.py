"""End-to-end CLI smoke against real installer files and loopback Next.js/Nginx.

Simulate an installation's filesystem using each released source ZIP, its wheel
and the same independently built web assets. No actual database or login.
"""
from argparse import ArgumentParser
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "scripts/deploy")]
import check_portal_health_live as live
import deploy
from scripts import build_portal_health as kit, check_gradebook_site as site
from scripts.portal_installer.prepare import verified_server
from scripts.portal_update import operations_history_release as latest, readiness_release as prior
from scripts.qa_files import _read, _cli_path


def put(path, body):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(body)


def prepare_room(root, media, release, edition, ports):
    version = release.COMMITS[2][:12]
    room = root / ("점검 " + version + " " + edition)
    room.mkdir(mode=0o700)
    (room / "run").mkdir(mode=0o700)
    original = media / ("Autograde-Portal-Review-" + version) / "candidate/portal"
    data = _read(original / ("Autograde-Portal-" + edition + ".zip"), 16 << 20)
    assert sha256(data).hexdigest() == latest.INSTALLERS[edition, 1 if release is prior else 2]
    files = verified_server(BytesIO(data), edition, release.ARCHIVES[edition])
    for name, body in files.items():
        if name.startswith("source/"):
            put(room / name, body)
    source = room / "source"
    manifest = json.loads((room / site.MANIFEST).read_bytes())
    assert site._digest(manifest) == kit.manifests()[version][edition]
    with ZipFile(source / site.WHEEL) as wheel:
        package = room / ".venv/lib/python3.12/site-packages"
        for name in wheel.namelist():
            if name.startswith("autograde/"):
                put(package / name, wheel.read(name))
    for name in (*site.WEB_FILES, "node_modules/next/package.json"):
        put(source / "web" / name, (root / "web" / name).read_bytes())
    for name in (".next/static", "node_modules/next/dist/compiled/semver"):
        shutil.copytree(root / "web" / name, source / "web" / name)
    profile = json.loads((source / "config/deployment/institution-macos.example.json").read_bytes())
    profile.update(install_dir=str(room), platform="macos", http_server="uvicorn-asgi",
                   instructor_assignment_languages="python",
                   runner_image="registry.example.edu/lab/grader@sha256:" + "a" * 64,
                   web_url=f"https://{live.LOOPBACK}:{ports[0]}", api_url=f"https://{live.LOOPBACK}:{ports[1]}",
                   tls_certificate=str(root / "leaf.pem"), tls_key=str(root / "leaf.key"),
                   allowed_cidrs=[live.LOOPBACK + "/32"])
    deploy.write_json(room / "deployment.json", profile)
    state = dict(status="installed", source_manifest=manifest, web_runtime_sha256=deploy.web_runtime_digest(room),
                 release_id=deploy.release_id(profile, manifest))
    deploy.write_json(room / "installation.json", state)
    return room


def fingerprint(room):
    return {p.relative_to(room): (p.stat().st_mtime_ns, sha256(p.read_bytes()).digest())
            for p in room.rglob("*") if p.is_file()}


def probe(tool, room, env, code, *, prompt=False):
    args = [sys.executable, "-ISB", tool, "--json"]
    if not prompt:
        args += ["--root", room]
    proc = subprocess.run(args, input=(str(room) + "\n").encode() if prompt else b"", env=env,
                          cwd=room.parent, capture_output=True, timeout=105)
    assert proc.stderr == ("서버 설치 폴더 전체 경로 > ".encode() if prompt else b"")
    row = json.loads(proc.stdout)
    assert proc.stdout == (json.dumps(row, sort_keys=True, separators=(",", ":")) + "\n").encode()
    assert not any(x in proc.stdout for x in (str(room).encode(), b"127.0.0.1", b"https://", b"localhost"))
    assert row["code"] == code and row["ok"] is (code == "ok") and row["production_approved"] is False, row
    assert proc.returncode == int(code != "ok")
    return row, proc.stdout


def check(media, folder):
    assert __debug__ and sys.version_info[:2] == (3, 12) and sys.flags.isolated and sys.flags.dont_write_bytecode
    assert sys.platform == "darwin" and os.getuid() == os.geteuid() != 0
    before = kit.build(folder, check=True)
    tool = folder / kit.COMMAND
    payload = live.sources(media)
    verified = {}
    with socket.socket() as sock:
        sock.bind((live.LOOPBACK, 18082))
    with TemporaryDirectory(prefix="ag-installed-portal-") as tmp:
        root = Path(tmp).resolve(strict=True)
        env = dict(PATH=f"{live.NODE.parent}:/usr/bin:/bin:/usr/sbin:/sbin", LANG="C.UTF-8",
                   HOME=str(root), TMPDIR=str(root) + "/", NEXT_TELEMETRY_DISABLED="1", NODE_ENV="production", CI="1")
        live.prepare(root, payload, env)
        tls = live._certificate(root)
        ports = live._ports(5)
        ports[2] = 18082
        assert len(set(ports)) == 5
        front = ports[0]
        config, original = live.settings(root, ports)
        locations = root / "config/nginx-next.locations.conf"
        locations.write_text(original)
        trusted = dict(env, SSL_CERT_FILE=str(root / "ca.pem"))
        proxy_cmd = [live.NGINX, "-p", str(root) + "/", "-c", config, "-g", "daemon off; master_process off;"]
        with live.child([live.NODE, live.NEXT, "start", "-H", live.LOOPBACK, "-p", "18082"],
                        root / "web", env) as app:
            live.wait_ready(app, 18082)
            sample = None
            with live.child(proxy_cmd, root, env) as proxy:
                live.wait_ready(proxy, front, tls)
                for release in (prior, latest):
                    for edition in ("standard", "google"):
                        room = prepare_room(root, media, release, edition, ports)
                        previous = fingerprint(room)
                        row, raw = probe(tool, room, trusted, "ok", prompt=edition == "google")
                        assert row["release"] == release.COMMITS[2][:12] and row["edition"] == edition
                        assert row["rounds"] == dict.fromkeys(("before", "https", "after"), live.GOOD)
                        verified[row["release"] + "-" + edition] = len(previous)
                        if release is latest and edition == "standard":
                            sample = raw
                            rejected, _ = probe(tool, room, env, "https")
                            assert set(rejected["rounds"]["https"].values()) == {"tls"}
                        assert fingerprint(room) == previous and proxy.poll() is None and app.poll() is None
            for scenario in ("css_stale", "student_redirect", "repaired"):
                locations.write_text(live.alter(original, scenario))
                with live.child(proxy_cmd, root, env) as proxy:
                    live.wait_ready(proxy, front, tls)
                    report, _ = probe(tool, room, trusted, "ok" if scenario == "repaired" else "https")
                    expect = live.CASES[scenario]
                    assert report["rounds"]["https"] == dict(live.GOOD, student=expect,
                        instructor="ok" if scenario == "student_redirect" else expect)
                    assert app.poll() is None and proxy.poll() is None
            assert fingerprint(room) == previous
        assert sample
    assert not os.path.lexists(root) and before == kit.build(folder, check=True)
    return dict(passed=True, synthetic_installation=True, physical_ubuntu=False, production_approved=False,
                platform="darwin-arm64", cli_sha256=before["entries"][kit.COMMAND],
                unchanged_files=verified, checked_installer_zips=4, untrusted_ca_rejected=True,
                stale_css_detected=True, student_redirect_detected=True, repaired=True,
                sample_sha256=sha256(sample).hexdigest(), temporary_removed=True), sample


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, allow_abbrev=False)
    for option in ("media", "folder", "sample"):
        parser.add_argument("--" + option, type=_cli_path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    assert not os.path.lexists(args.sample)
    result, example = check(args.media, args.folder)
    with args.sample.open("xb") as out:
        out.write(example)
    print(json.dumps(result, sort_keys=True, indent=2))
