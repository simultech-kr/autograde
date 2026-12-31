"""Check the field kit across an offline Mac upgrade and a loopback-only IDE proxy outage."""
from argparse import ArgumentParser
from contextlib import contextmanager
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import platform
import secrets
import subprocess
import sys
import traceback
from types import SimpleNamespace

from playwright.sync_api import expect

sys.path.insert(0, str(Path(__file__).resolve().parent))
from check_gradebook_site_install import IMAGE, ROUTES, _size, kit, release, run_command, screen, site
import check_progress_upgrade as update
import gradebook_site_trial as trial
from scripts import build_gradebook_update as tool
from scripts.portal_update import gradebook_release
from scripts.qa_files import _cli_path, _read


def _failure(folder, page, app, edition, *, previous):
    """Run the exact live command. Old media must stop before the route pipeline."""
    assert site.build(folder, check=True)["verified"]
    page.locator(f'input[name="edition"][value="{edition}"]').check()
    page.locator('input[name="scope"][value="live"]').check()
    command = page.locator("#command").text_content()
    assert command.count("--expect " + edition) == 2 and "--routes-stdin" in command
    proc = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", command], cwd=folder,
                          input=(str(app.root) + "\n").encode(), env=app.env, capture_output=True, timeout=160)
    report = dict(edition=edition, https=None if previous else ["api_route"],
                  installation="release" if previous else "verified", internal=None if previous else [],
                  ok=False, production_approved=False, release=site.VERSION,
                  routes="not_checked" if previous else "failed")
    assert proc.returncode == 1
    assert proc.stdout == (json.dumps(report, sort_keys=True, separators=(",", ":")) + "\n").encode()
    page.locator("#input").fill(proc.stdout.decode().strip())
    page.locator("#inspect").click()
    expect(page.locator("#error")).to_be_empty()
    expect(page.locator("#input")).to_have_value("")
    expect(page.locator("#fileStatus")).to_have_text("확인 필요" if previous else "일치")
    expect(page.locator("#internalStatus")).to_have_text("미점검" if previous else "8건 통과")
    expect(page.locator("#httpsStatus")).to_have_text("미점검" if previous else "1건 실패")
    if previous:
        expect(page.locator("#status")).to_have_text("서버 버전 확인")
        expect(page.locator("#checks")).to_be_hidden()
    else:
        expect(page.locator("#status")).to_have_text("접속 경로를 확인하세요.")
        expect(page.locator("#advice")).to_contain_text("Nginx")
        expect(page.locator("#problems .issue")).to_have_count(1)
        expect(page.locator("#problems b")).to_have_text("IDE 경로 · HTTPS")
        expect(page.locator("#problems p")).to_contain_text("/v1/healthz")
        expect(page.locator("#grid [data-tone=issue]")).to_have_count(1)
    page.locator("#reset").click()
    page.locator("#agree").click()
    expect(page.locator("#fileStatus")).to_have_text("확인 전")
    return report


@contextmanager
def _proxy(app, *, broken=False):
    # The installed config is never used as the test server's writable config.
    def override(local, root):
        marker = f"listen 127.0.0.1:{app.ports[1]} ssl;"
        assert root == app.root and local.count(marker) == 1 and "location = /v1/healthz" not in local
        return local.replace(marker, marker + "\n    location = /v1/healthz { access_log off; return 503; }")

    config = kit._local_config(app.root, app.ports, SimpleNamespace(config=override) if broken else None)
    try:
        with kit._proxy(app.root, config, app.env, app.web):
            yield
    finally:
        config.unlink()


def _outage(app):
    link = HTTPSConnection("127.0.0.1", app.ports[1], context=app.api.demo_tls_context, timeout=8)
    try:
        link.request("GET", "/v1/healthz")
        with link.getresponse() as response:
            assert response.status == 503
    finally:
        link.close()
    proc = subprocess.run([*app.entry, "check", "--profile", app.profile], env=app.env,
                          cwd=app.source, capture_output=True, timeout=160)
    assert proc.returncode == 2
    reply = json.loads(proc.stdout)
    result = reply["result"]
    assert reply["ok"] is False and result["production_ready"] is False
    assert result["internal"] == dict.fromkeys(ROUTES, True)
    assert result["https"] == dict(dict.fromkeys(ROUTES, True), api_route=False)
    assert "Nginx" in result["api_route_guidance"]


def _healthy(app, page, folder, edition):
    with _proxy(app):
        health = app.invoke("check")
        checks = {name: health[name] for name in ("internal", "https")}
        assert all(values == dict.fromkeys(ROUTES, True) for values in checks.values())
        app.log["routes"].append(checks)
        return run_command(folder, page, app, edition, "passed")


def _rehearse(app):
    backup = app.backup(0, receipts=0)
    proof = app.invoke("rehearse-restore", *backup, "--compare-data-root", app.root / "data", ops=True)
    assert proof["offline_checks_passed"] and not proof["restored"] and not proof["services_started"]
    assert proof["checks"]["submission_receipts"] == 0


def _settings(app):
    return [_read(app.root / name, 256 << 10) for name in ("installation.json", "config/nginx.conf", "deployment.json")]


def _exercise(app, args, target, folder, page):
    assert not os.path.lexists(app.root) and app.root == app.stage / "server"
    assert [app.web.public_base_url, app.api.public_base_url] == [f"https://127.0.0.1:{p}" for p in app.ports]
    app.install()
    app.accounts(secrets.token_urlsafe(28), secrets.token_urlsafe(28))
    with app.serving():
        settings = _settings(app)
        previous = _failure(folder, page, app, args.operator, previous=True)
        assert _settings(app) == settings
    _rehearse(app)
    changed = update._switch(app, args, target, students=0)
    print("Verified old version refusal and upgrade", args.operator, flush=True)

    # Keep the same backend processes alive throughout. Only the temporary
    # loopback proxy is replaced between the three consecutive observations.
    kit.check_ports()
    try:
        assert all(app.invoke("start")["checks"].values())
        active = _settings(app)
        assert active[1:] == settings[1:] and active[0] != settings[0]
        live = _healthy(app, page, folder, args.operator)
        with _proxy(app, broken=True):
            _outage(app)
            partial = _failure(folder, page, app, args.operator, previous=False)
        recovered = _healthy(app, page, folder, args.operator)
        assert live == recovered and _settings(app) == active
    finally:
        assert app.invoke("stop").get("portal_shutdown") == "clean"
        assert app.invoke("status")["running"] is False
        kit.check_ports()
    _rehearse(app)
    assert _settings(app) == active
    app.log.update(report_previous=previous, report_live=live, report_partial=partial, report_recovered=recovered,
                   upgrade=changed, previous_rejected=True, partial_advice=True, backup_rehearsals=2,
                   route_exit=2, https_api_status=503, proxy_unchanged=True, active_unchanged=True, stopped=True)


def run(args):
    args.image = IMAGE
    args.updater = args.media / tool.FOLDER / tool.NAME
    with trial.attempt(args, "update", kit.exclusive_rehearsal) as (scratch, log):
        if scratch is None:
            print("Reused verified post-upgrade field check", args.operator, flush=True)
            return
        source = release.check(args.media)
        assert gradebook_release.COMMITS == {1: source["previous"], 2: source["source_commit"]}
        args.target = release.location(args.media) / "portal" / f"Autograde-Portal-{args.operator}.zip"
        args.archive = release.location(args.media, release.snapshot.REVIEW) / "portal" / args.target.name
        args.sha256 = gradebook_release.INSTALLERS[args.operator, 1]
        tool.build(args.updater.parent, check=True)
        target_sha256 = source["editions"][args.operator]["installer_sha256"]
        assert target_sha256 == gradebook_release.INSTALLERS[args.operator, 2]
        target = update._manifest(args.target, args.operator, installers=gradebook_release.INSTALLERS)
        folder = scratch / site.FOLDER
        built = site.build(folder)
        lab = scratch / "갱신 시험"
        lab.mkdir(mode=0o700)
        app = kit.Installation(lab, args, log)
        assert log["source_commit"] == source["previous"] and app.manifest != target
        assert log["google_available"] is (args.operator == "google")
        with screen(folder) as page:
            _exercise(app, args, target, folder, page)
        assert len(log["routes"]) == 3
        assert site.build(folder, check=True) == built and release.check(args.media) == source
        tool.build(args.updater.parent, check=True)
        log.update(passed=True, production_approved=False, synthetic=True, target_sha256=target_sha256,
                   target_commit=source["source_commit"], updater_sha256=tool.PIN,
                   kit=built, temporary_file_bytes=_size(scratch))
    print("Verified post-upgrade field check and partial outage recovery", args.operator, flush=True)


if __name__ == "__main__":
    cli = ArgumentParser(description=__doc__, allow_abbrev=False)
    for flag in ("media", "offline", "output"):
        cli.add_argument("--" + flag, type=_cli_path, required=True)
    cli.add_argument("--operator", required=True, choices=release.EDITIONS)
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.version_info[:2] == (3, 12)
            and sys.platform == "darwin" and platform.machine() == "arm64" and os.getuid() == os.geteuid() != 0):
        cli.error("Use Python 3.12 -IB on an Apple Silicon test Mac.")
    os.umask(0o077)
    try:
        run(cli.parse_args())
    except Exception as exc:
        print(type(exc).__name__, file=sys.stderr)
        for frame in traceback.extract_tb(exc.__traceback__)[-7:]:
            print(Path(frame.filename).name, frame.lineno, frame.name, file=sys.stderr)
        sys.exit(1)
