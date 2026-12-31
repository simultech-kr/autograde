"""Real console reports from a disposable, loopback-only service in offline Chrome."""
from argparse import ArgumentParser
from hashlib import sha256
import json
import os
from pathlib import Path
import secrets
import subprocess
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from playwright.sync_api import sync_playwright, expect

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

from check_setup_first_class import (
    COMPACT_RELEASES, _certificate, _ports, _proxy, _init_account, _loopback, exclusive_rehearsal,
    grader_for, host, local_docker, qa_timeout, source_fixture, verify_grader,
)
from scripts import build_server_operations as operations, build_server_setup as setup


def live(opts, stage, output, page):
    platform = host()
    settings = SimpleNamespace(edition="standard", kits=opts.kits, release=opts.release)
    original, _, pin = source_fixture(stage, settings, platform)
    certificate = _certificate(stage)
    ports = _ports(2)
    web = SimpleNamespace(public_base_url=f"https://127.0.0.1:{ports[0]}", demo_tls_context=certificate)
    root = stage / "s"
    profile = json.loads((original / f"config/deployment/institution-{platform.split('-')[0]}.example.json").read_bytes())
    profile.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                   runner_image=grader_for(platform), web_url=web.public_base_url, api_url=f"https://127.0.0.1:{ports[1]}",
                   allowed_cidrs=["127.0.0.1/32"], google_client_enabled=False)
    (stage / "classroom.json").write_bytes(json.dumps(profile).encode())
    env = dict(PATH=os.environ["PATH"], HOME=str(stage), TMPDIR=str(stage), SSL_CERT_FILE=str(stage / "ca.pem"),
               LANG="en_US.UTF-8" if sys.platform == "darwin" else "C.UTF-8", DOCKER_HOST=local_docker(),
               PYTHONDONTWRITEBYTECODE="1", NEXT_TELEMETRY_DISABLED="1")
    verify_grader(platform, env, stage)

    def invoke(command, label, *, expected=0):
        result = subprocess.run(command, cwd=stage, env=env, capture_output=True, stdin=subprocess.DEVNULL,
                                timeout=qa_timeout(700))
        if result.returncode != expected:
            raise RuntimeError(f"{label} failed ({result.returncode}).")
        return result.stdout

    def run(action):
        raw = invoke([*entry, action, "--profile", root / "deployment.json"], action)
        data = json.loads(raw.splitlines()[-1])
        assert data["ok"] is True
        return data["result"]

    records = []
    def inspect(label, code, failed):
        print("Checking", label, flush=True)
        data = invoke([sys.executable, "-ISB", opts.operations / operations.TOOL, "status", "--kits", opts.kits,
                       "--json"], label, expected=int(code != "ready"))
        value = json.loads(data)
        assert value["code"] == code and value["ok"] is (code == "ready")
        assert all(token.encode() not in data for token in (str(stage), "127.0.0.1", "classroom.json\"", "processes"))
        item = {"scenario": label, "code": code, "report_sha256": sha256(data).hexdigest()}
        if failed is not None:
            assert all(value["internal"].values()) and len(value["internal"]) == len(value["https"]) == 8
            assert {k for k, ok in value["https"].items() if not ok} == set(failed)
            item.update(internal=8, https=8-len(failed), failed=sorted(failed))
        else:
            assert not value["checks"] and "internal" not in value and "https" not in value
        path = stage / f"{label}.json"
        path.write_bytes(data)
        with page.expect_file_chooser() as select:
            page.locator("#choose").click()
        select.value.set_files(path)
        expect(page.locator("#summary")).to_contain_text(
            {"ready": "접속 경로 통과", "https": "HTTPS 조치 필요", "stopped": "판정 보류"}[code])
        if failed is not None:
            expect(page.locator("#local")).to_have_text("8 / 8")
            expect(page.locator("#remote")).to_have_text(f"{8-len(failed)} / 8")
            expect(page.locator("#todo li")).to_have_count(len(failed))
            if "api_route" in failed:
                expect(page.locator("#todo")).to_contain_text("18080")
            if "student_portal" in failed:
                expect(page.locator("#todo")).to_contain_text("CSS")
            page.locator("#matrix summary").click()
            expect(page.locator("#grid .failed")).to_have_count(len(failed))
        else:
            expect(page.locator("#details")).to_be_hidden()
        if label in ("wrong-upstream", "missing-css", "restored"):
            page.screenshot(path=output / (label + ".png"), animations="disabled")
        page.locator("#clear").click()
        records.append(item)

    print("Installing synthetic standard service", flush=True)
    installed = json.loads(invoke([sys.executable, "-ISB", opts.setup / setup.TOOL, "install",
                                  "--kits", opts.kits, "--json"], "install"))
    assert installed["installed"] and installed["inspected"] and installed["kit_sha256"] == pin
    entry = [sys.executable, "-ESB", root / "source/scripts/deploy/deploy.py"]
    _init_account([*entry, "init-admin", "--profile", root / "deployment.json",
                   "--username", "owner", "--name", "시험 관리자"], env, secrets.token_urlsafe(26))
    conf = _loopback(root, ports)
    locations = root / "config/nginx-next.locations.conf"
    original, rules = conf.read_text(), locations.read_text()
    api = "proxy_pass http://127.0.0.1:18080;"
    route = "location ^~ /app/_next/static/ {"
    assert api in original and rules.count(route) == 1
    inspect("offline", "stopped", None)
    try:
        assert all(run("start")["checks"].values())
        try:
            conf.write_text(original.replace(api, "proxy_pass http://127.0.0.1:18081;"))
            with _proxy(root, conf, env, web):
                inspect("wrong-upstream", "https", ["api_route"])
        finally:
            conf.write_text(original)
        try:
            locations.write_text(rules.replace(route, route + "\n    if ($uri ~* [.]css$) { return 404; }"))
            with _proxy(root, conf, env, web):
                inspect("missing-css", "https", ["instructor_portal", "student_portal"])
        finally:
            locations.write_text(rules)
        with _proxy(root, conf, env, web):
            inspect("restored", "ready", [])
    finally:
        assert run("stop")["portal_shutdown"] == "clean"
    inspect("shutdown", "stopped", None)
    return dict(ok=True, target=platform, edition="standard", kit_sha256=pin, checks=records,
                loopback=True, synthetic=True, production_approved=False)


def main():
    parser = ArgumentParser(allow_abbrev=False, description=__doc__)
    parser.add_argument("--release", type=int, choices=COMPACT_RELEASES, default=51)
    for name in ("kits", "setup", "operations", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    args = parser.parse_args()
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and os.getuid() == os.geteuid() != 0):
        parser.error("Use python3.12 -IB as an unprivileged user")
    os.umask(0o077)
    args.kits, args.setup, args.operations = (p.resolve(strict=True) for p in (args.kits, args.setup, args.operations))
    out = args.output.absolute()
    assert out.parent.resolve(strict=True) == out.parent and not os.path.lexists(out)
    assert not any(out.is_relative_to(p) for p in (args.kits, args.setup, args.operations))
    setup.build(args.setup, check=True, release_number=args.release)
    kit = operations.build(args.operations, check=True, release_number=args.release)
    errors = []
    uri = (args.operations / "OPERATE.html").as_uri()
    with exclusive_rehearsal(), TemporaryDirectory(prefix="ag-op-", dir=Path("/tmp").resolve()) as tmp:
        out.mkdir(mode=0o700)
        with sync_playwright() as playwright:
            b = playwright.chromium.launch(channel="chrome", chromium_sandbox=True)
            with b.new_context(viewport={"width": 1280, "height": 1250}, offline=True, locale="ko-KR") as context:
                page = context.new_page()
                page.on("pageerror", lambda error: errors.append("pageerror"))
                page.on("request", lambda r: errors.append("remote") if r.url.split("#")[0] != uri else None)
                page.goto(uri)
                result = live(args, Path(tmp), out, page)
                assert not errors
                result.update(chrome=b.version, viewer_remote_requests=0,
                              operations_sha256=kit["sha256"][operations.TOOL],
                              html_sha256=kit["sha256"]["OPERATE.html"])
            b.close()
    with (out / "report.json").open("x") as handle:
        json.dump(result, handle, indent=2, sort_keys=True)
        handle.write("\n")
    print("Verified real operator status files in the offline viewer.")


if __name__ == "__main__":
    main()
