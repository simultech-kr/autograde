"""Install and replace an institution trial from a checked archive on an isolated test host.

Only use approved local kits, offline wheels/npm cache and a preloaded Linux
grader. No credentials are accepted as arguments. The output must be new.
"""
import argparse
from contextlib import contextmanager, nullcontext
from datetime import date
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import runpy
import secrets
import shutil
import stat
import subprocess
import sys
import time
from types import SimpleNamespace
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path[:0] = [str(HERE), str(ROOT), str(ROOT / "src")]

from autograde.instructor_sessions import totp
from autograde.platform_bundle import BundleStore
from autograde.settings import AppPaths
from classroom_https import _certificate, _ports
from institution_capacity import enroll_one
from institution_guard import check_ports, exclusive_rehearsal
from scripts.maintenance import qa_run
from scripts.portal_installer.prepare import verified_server
from scripts.qa_files import _read
from test_python_https_classroom import _login
from test_python_institution_install import (
    _assignment_admin, _check_release, _check_results_settings, _extract_release,
    _init_account, _proxy, _start_course,
)
from test_rubric_oci import _author, _review
from test_rubric_restore import _reviews


def _cache(source, stage):
    """The installer must not write to the original npm mirror or operator preferences."""
    cache = source / "npm/_cacache"
    if not (source / "wheels").is_dir() or not cache.is_dir() or source.resolve() != source:
        raise ValueError("별도 준비한 오프라인 wheels 및 npm/_cacache 경로를 확인하세요.")
    if any(p.is_symlink() for p in (source / "wheels", cache.parent, cache)) or any(
            p.is_symlink() or not (p.is_file() or p.is_dir()) for p in cache.rglob("*")):
        raise ValueError("링크가 없는 시험용 캐시를 사용하세요.")
    shutil.copytree(cache, stage / "npm/_cacache", symlinks=True)
    env = {k: os.environ[k] for k in ("HOME", "PATH", "LANG", "LC_ALL", "USER") if k in os.environ}
    env.update(SSL_CERT_FILE=str(stage / "ca.pem"), PIP_CONFIG_FILE=os.devnull, PIP_NO_INDEX="1",
               PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_CACHE_DIR="1", PIP_FIND_LINKS=(source / "wheels").as_uri(),
               npm_config_cache=str(stage / "npm"), npm_config_offline="true", NEXT_TELEMETRY_DISABLED="1",
               npm_config_userconfig=os.devnull, PYTHONDONTWRITEBYTECODE="1")
    return env


def _local_config(root, ports, polling=None):
    # Leave the generated file intact for the installed-state check.
    original = (root / "config/nginx.conf").read_text()
    local = re.sub(r"^user [^\n]+;\n", "", original, flags=re.M)
    for port in ports:
        local = local.replace(f"listen {port} ssl;", f"listen 127.0.0.1:{port} ssl;")
    assert re.findall(r"^\s*listen\s+([^;]+);", local, re.M) == [f"127.0.0.1:{p} ssl" for p in ports]
    if polling:
        local = polling.config(local, root)
    copy = root / "run/test-nginx.conf"
    with copy.open("x") as f:
        f.write(local)
    return copy


def _prepare(args, stage):
    if not args.operator:
        return _extract_release(args.archive, args.sha256, stage / "kit")
    # Exercise the exact executable ZIP the operator receives, without a
    # second read of an untrusted path between verification and execution.
    raw = _read(args.archive, 34 << 20)
    if sha256(raw).hexdigest() != args.sha256:
        raise ValueError("전달받은 ZIP과 별도로 확인한 SHA-256이 일치하지 않습니다.")
    copy = stage / "operator.zip"
    with copy.open("xb") as stream:
        stream.write(raw)
    with ZipFile(copy) as package:
        entry = args.operator + ".tar.gz"
        if sorted(package.namelist()) != ["__main__.py", entry] or package.getinfo(entry).file_size > 32 << 20:
            raise ValueError("설치판과 내부 파일 목록을 확인하세요.")
        pin = sha256(package.read(entry)).hexdigest()
        main = (ROOT / "scripts/portal_installer/prepare.py").read_text()
        if package.read("__main__.py") != main.replace("@EDITION@", args.operator).replace("@DIGEST@", pin).encode():
            raise ValueError("설치 준비 명령이 이 시험 도구의 버전과 다릅니다.")
    expected = verified_server(copy, args.operator, pin)
    dest = stage / "kit"
    proc = [sys.executable, "-ISB", copy, "--prepare", dest]
    subprocess.run(proc, cwd=stage, check=True, capture_output=True, timeout=40)
    assert subprocess.run(proc, cwd=stage, capture_output=True, timeout=40).returncode == 2
    base = dest / "Autograde-Institution-Python"
    assert {f.relative_to(base).as_posix() for f in base.rglob("*") if f.is_file()} == expected.keys()
    assert all((base / n).read_bytes() == data for n, data in expected.items())
    assert "source/docs/operations/rubric-workflow.md" in expected
    assert "instructor_rubric_web_enabled" in expected["START-HERE.md"].decode()
    return base / "source"


class Installation:
    def __init__(self, stage, args, log):
        self.stage = stage
        self.root = stage / "server"
        self.vault = stage / "vault"
        self.vault.mkdir()
        self.profile = stage / "test.json"
        self.source = _prepare(args, stage)
        meta = json.loads((self.source.parent / "RELEASE.json").read_bytes())
        assert meta["trial"] is True and meta["production_approved"] is False
        self.manifest = json.loads((self.source / ".autograde-source-manifest.json").read_bytes())
        assert meta["source_files"] == len(self.manifest)
        for module in ("restore_rubrics", "backup_rubric_health", "rubric_assessment"):
            assert f"src/autograde/{module}.py" in self.manifest
        host = "macos" if sys.platform == "darwin" else "ubuntu"
        profile = json.loads((self.source / f"config/deployment/institution-{host}.example.json").read_bytes())
        assert profile["http_server"] == "uvicorn-asgi" and profile["instructor_assignment_languages"] == "python"
        self.ports = _ports(2)
        tls = _certificate(stage)
        self.web, self.api = (SimpleNamespace(public_base_url=f"https://127.0.0.1:{p}", demo_tls_context=tls)
                              for p in self.ports)
        profile.update(install_dir=str(self.root), tls_certificate=str(stage / "leaf.pem"),
                       tls_key=str(stage / "leaf.key"), worker_count=2, runner_image=args.image,
                       web_url=self.web.public_base_url, api_url=self.api.public_base_url,
                       allowed_cidrs=["127.0.0.1/32"], instructor_rubric_web_enabled=True)
        self.profile.write_text(json.dumps(profile))
        self.env = _cache(args.offline, stage)
        self.entry = [sys.executable, "-B", self.source / "scripts/deploy/deploy.py"]
        self.python = self.root / ".venv/bin/python"
        self.release = profile["installation_id"] + "-" + sha256(
            json.dumps(self.manifest, sort_keys=True).encode()).hexdigest()[:16]
        self.log = log
        log.update(archive_sha256=args.sha256, release_id=self.release, platform=host, worker_count=2,
                   operator_zip=args.operator, source_commit=meta["source_commit"],
                   google_available=meta.get("google_client_available", False), routes=[], image=args.image,
                   source_files=len(self.manifest), wheel_sha256=meta["wheel_sha256"], modified=meta["modified"])

    def invoke(self, verb, *items, ops=False, denied=None):
        argv = ([self.python, "-IB", "-m", "autograde.operations_cli", verb, *items] if ops else
                [*self.entry, verb, *items, "--profile", self.profile])
        proc = subprocess.run(argv, cwd=self.source, env=self.env, capture_output=True, timeout=950)
        if proc.returncode and not denied:
            if verb in ("install", "preflight"):
                # These commands run before any account is created in this installation.
                with (self.stage / "install.log").open("ab") as log:
                    log.write(proc.stdout[-4096:] + proc.stderr[-4096:])
            raise RuntimeError(f"{verb} failed ({proc.returncode})")
        if denied:
            reply = json.loads(proc.stdout if ops else proc.stderr)
            code = reply["error"] if ops else reply["message"].split()[0]
            assert proc.returncode == 1 and not reply["ok"] and code == denied, (verb, code)
            return
        reply = json.loads(proc.stdout.splitlines()[-1])
        assert reply["ok"]
        return reply["result"]

    def install(self):
        assert not self.root.exists()
        assert self.invoke("plan")["will_change"] is False
        preflight = self.invoke("preflight")
        assert preflight["digest_verified"] and not preflight["grader_executed"]
        assert not self.root.exists()
        print("preflight", self.release, preflight["runner_platform"], flush=True)
        assert self.invoke("install")["status"] == "installed"
        assert self.invoke("install")["status"] == "already-installed"
        _check_release(self.root, self.source, self.release, self.env)
        assert "instructor_rubric_web_enabled,true" in (self.root / "pilot.csv").read_text().splitlines()
        if self.log["google_available"]:
            subprocess.run([self.python, "-IB", "-c", "import google.auth.transport.requests,google.oauth2.id_token"],
                           check=True, env=self.env, cwd=self.root, timeout=30)
        print("installed and matched wheel", flush=True)

    def accounts(self, owner, password):
        _init_account([*self.entry, "init-admin", "--profile", self.profile, "--username", "owner",
                       "--name", "시험 관리자"], self.env, owner)
        _init_account([*self.identity(), "create", "--username", "faculty", "--name", "시험 교수자",
                       "--role", "instructor"], self.env, password)

    def identity(self):
        return [self.python, "-IB", "-m", "autograde.instructor_identity_cli", "--config", self.root / "pilot.csv"]

    @contextmanager
    def serving(self, polling=None):
        check_ports()
        config = _local_config(self.root, self.ports, polling)
        try:
            assert all(self.invoke("start")["checks"].values())
            with (polling.observe(self.root) if polling else nullcontext()), _proxy(self.root, config, self.env, self.web):
                health = self.invoke("check")
                checks = {k: health[k] for k in ("internal", "https")}
                assert all(len(v) >= 8 and all(v.values()) for v in checks.values())
                self.log["routes"].append(checks)
                print("internal + HTTPS ready", flush=True)
                yield
        finally:
            assert self.invoke("stop").get("portal_shutdown") == "clean"
            assert self.invoke("status")["running"] is False
            config.unlink()
            check_ports()

    def backup(self, count, *, receipts=3):
        result = self.invoke("backup", "--destination", self.vault)
        file, pin = Path(result["archive"]), result["sha256"]
        assert file.parent == self.vault and sha256(file.read_bytes()).hexdigest() == pin
        args = [file, "--sha256", pin]
        info = self.invoke("verify-backup", *args, ops=True)
        assert info["snapshot_id"] == result["snapshot_id"]
        assert info["checks"]["rubric_web_assessments"] == count
        assert info["checks"]["submission_receipts"] == receipts
        return args


def _open_section(app, demo, owner, teacher):
    admin, path = _login(demo, app.web, "owner", owner)
    assert path == "/instructor/account"
    field = demo["field"]
    setup = admin.request(path + "/mfa", form=dict(csrf=field(admin.request(path), "csrf")))
    seed = re.search(rb"<code>([A-Z2-7]{32})</code>", setup)[1].decode()
    verified = admin.request(path + "/mfa/confirm", form=dict(
        csrf=field(setup, "csrf"), factor=totp(seed, int(time.time()) // 30)))
    assert verified.count(b"RC-") == 8
    csrf = field(admin.request("/instructor/admin"), "csrf")
    base = admin.request("/instructor/courses", expected=(303,), form=dict(
        csrf=csrf, code="py101", name="Python 입문", year=str(date.today().year),
        semester="2", section="01", description="설치 검증용 합성 수업"))
    key = base.split("/")[2]
    assert base == f"/courses/{key}/instructor"
    _start_course(admin, base, csrf)
    _check_results_settings(admin, base, key, field)
    # A teacher without a grant must not be told whether this section exists.
    teacher.request(base, expected=(404,))
    subprocess.run([*app.identity(), "grant", "--username", "faculty", "--course", key],
                   check=True, cwd=app.root, env=app.env, capture_output=True, timeout=30)
    return base, key


def _evaluate(app, instructor, base, assignment, ids):
    from playwright.sync_api import sync_playwright

    origin = app.web.public_base_url
    assert re.fullmatch(r"https://127\.0\.0\.1:\d+", origin)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            context = browser.new_context(locale="ko-KR", service_workers="block", ignore_https_errors=True,
                                          viewport={"width": 1366, "height": 920})
            context.route(re.compile("^(?!" + re.escape(origin + "/") + ")"), lambda route: route.abort())
            name, value = instructor.cookie.split("=", 1)
            context.add_cookies([dict(url=origin, name=name, value=value, secure=True, httpOnly=True)])
            page = context.new_page()
            page.set_default_timeout(9000)
            _author(page, origin, base, assignment, True)
            _review(page, "990001", ids, None, {}, True, [0, 60, 100])
        finally:
            browser.close()


def _refuse_configuration_drift(app):
    # Only alter our stopped, synthetic installation. Preserve any existing snapshots.
    config = app.root / "pilot.csv"
    original = config.read_bytes()
    flag = b"instructor_rubric_web_enabled,true\n"
    assert original.count(flag) == 1
    before = set(app.vault.iterdir())
    data = b"data_root,data\n"
    assert original.count(data) == 1
    try:
        for invalid in (original.replace(flag, b""), original.replace(data, b"data_root,other\n")):
            config.write_bytes(invalid)
            app.invoke("backup", "--destination", app.vault, denied="backup_config_changed")
            assert set(app.vault.iterdir()) == before and not (app.root / "other").exists()
    finally:
        config.write_bytes(original)
    catalog = app.root / "data/rubric-catalog.sqlite3"
    preserved = app.stage / "catalog-held"
    catalog.rename(preserved)
    try:
        app.invoke("backup", "--destination", app.vault, denied="rubric_catalog_missing")
        assert set(app.vault.iterdir()) == before and not catalog.exists()
    finally:
        if not catalog.exists():
            preserved.rename(catalog)


def exercise(app, args):
    from institution_capacity import _connect, _verify

    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    owner, password = (secrets.token_urlsafe(26) for _ in range(2))
    app.install()
    app.accounts(owner, password)
    root = app.root
    work = app.source / "src/autograde/workshops/python_bicycle"
    starter = {"main.py": (work / "starter/main.py").read_bytes()}
    codes = [b"if True\n    print(0)\n", *[(work / "instructor" / name).read_bytes()
                                       for name in ("partial.py", "solution.py")]]
    bundles = BundleStore(app.stage / "client")
    paths = AppPaths(root / "data")
    bootstrap = "/instructor/api/v1/bootstrap"
    with app.serving():
        stranger, _ = _login(demo, app.web, "faculty", password)
        base, key = _open_section(app, demo, owner, stranger)
        teacher, _ = _login(demo, app.web, "faculty", password)
        pin = enroll_one(demo, teacher, key, "990001")
        print("MFA, section, grant and student verified", flush=True)
        assignment = demo["publish"](teacher, base, key, _assignment_admin(root, args.image))
        seat = _connect(demo, starter, app.web, app.api, key, "990001", pin, assignment)
        before = {}
        for source, score in zip(codes, (0, 60, 100), strict=True):
            sid, result = demo["submit"](seat.client, assignment, bundles, source)
            prior = max(((k, r["score"]) for k, r in before.items()), key=lambda item: item[1], default=None)
            _verify(seat, key, assignment, sid, result["source_sha256"], score, prior, result, "990001")
            before[sid] = result
        assert len(before) == 3
    old = app.backup(0)
    print("public results and first backup verified", flush=True)
    with app.serving():
        teacher, _ = _login(demo, app.web, "faculty", password)
        _evaluate(app, teacher, base, assignment, list(before))
    records = _reviews(paths)
    assert records.keys() == before.keys()
    app.invoke("rehearse-restore", *old, "--compare-data-root", paths.root, ops=True,
               denied="rubric_history_mismatch")
    _refuse_configuration_drift(app)
    current = app.backup(3)
    print("private reviews saved, drift and older backup rejected", flush=True)
    previous = app.stage / "previous"
    root.rename(previous)
    app.install()
    compare = ["--compare-data-root", previous / "data"]
    app.invoke("restore", "--archive", *old, *compare, denied="rubric_history_mismatch")
    assert not list(paths.root.iterdir())
    rehearsal = app.invoke("rehearse-restore", *current, *compare, ops=True)
    assert rehearsal["checks"]["rubric_history_compared"] is True
    restored = app.invoke("restore", "--archive", *current, *compare)
    assert restored["started"] is False and _reviews(paths) == records
    assert _reviews(AppPaths(previous / "data")) == records
    print("replacement ready, previous copy intact", flush=True)
    with app.serving():
        stale = demo["Browser"](app.web)
        stale.cookie = teacher.cookie
        stale.request(bootstrap, expected=(401,))
        demo["Browser"](app.api, seat.client.authorization).request("/v1/accepted-assignments", expected=(401,))
        fresh, _ = _login(demo, app.web, "faculty", password)
        assert [c["course_key"] for c in fresh.request(bootstrap)["courses"]] == [key]
        live = _connect(demo, starter, app.web, app.api, key, "990001", pin, assignment)
        for sid, points in zip(before, ("총점 미확정", "50.00 / 100점", "100.00 / 100점"), strict=True):
            saved = fresh.request(base + "/rubrics/assessments/" + records[sid][0]).decode()
            assert points in saved and "학생 미공개" in saved
            assert live.client.request(f"/v1/submissions/{sid}/result")["result"] == before[sid]
        best = next(reversed(before))
        sid, result = demo["submit"](live.client, assignment, bundles, codes[1] + b"\n")
        _verify(live, key, assignment, sid, result["source_sha256"], 60, (best, 100), result, "990001")
        print("restored class and resubmission verified", flush=True)
        archive = base + "/privacy-archive"
        page = fresh.request(archive)
        form = {k: demo["field"](page, k) for k in ("csrf", "expected_state")}
        fresh.request(archive, form=dict(form, confirm="yes", confirm_course=key), expected=(303,))
        assert "관리 대상 학생 자료 파기 완료" in fresh.request(archive).decode()
    assert _reviews(paths) == {}
    app.invoke("rehearse-restore", *current, "--compare-data-root", paths.root, ops=True,
               denied="restore_would_revive_data")
    closed = app.backup(0, receipts=0)
    assert app.invoke("rehearse-restore", *closed, "--compare-data-root", paths.root,
                      ops=True)["checks"]["rubric_history_compared"]
    app.log.update(mfa=True, enrollment="matched", course_grant_checked=True, restored_scope=True,
                   private_assessments=len(records), stale_sessions_denied=True, blocked_old_backup=True,
                   blocked_profile_drift=True, blocked_missing_catalog=True, blocked_wrong_data_root=True,
                   blocked_after_closure=True, closed_private_assessments=0,
                   official=[r["score"] for r in before.values()], resubmission=result["score"],
                   previous_best=result["previous_best"]["score"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, required=True)
    parser.add_argument("--operator", choices=("standard", "google"), help="담당자용 ZIP에서 설치 준비까지 시험")
    parser.add_argument("--sha256", required=True)
    parser.add_argument("--offline", type=Path, required=True)
    parser.add_argument("--image", required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--mac-ide", type=Path, help="Apple Silicon 실습용 ZIP으로 실제 IDE 좌석 교대 시험 실행")
    parser.add_argument("--mac-sha256", help="별도로 확인한 Mac IDE ZIP 지문")
    parser.add_argument("--mac-extension", choices=("0.5.40", "0.5.41", "0.5.42"), help="전달받은 Mac 설치본의 확장 버전 (기본은 현재 소스)")
    parser.add_argument("--mac-polling", choices=("legacy", "disabled"), help="0.5.41 및 0.5.42 Mac IDE에서 검증할 서버의 화면 공유 정책")
    media = parser.add_mutually_exclusive_group()
    media.add_argument("--linux-kit", type=Path, help="Ubuntu 실습 설치판을 푼 폴더")
    media.add_argument("--linux-zip", type=Path, help="압축을 풀지 않은 Ubuntu 학생용 ZIP")
    media.add_argument("--wsl-zip", type=Path, help="Windows 평가판 ZIP 안의 WSL2 편집기를 Ubuntu X11에서 시험")
    parser.add_argument("--linux-sha256", help="별도로 확인한 설치 ZIP 지문 또는 폴더 안의 SHA256SUMS 지문")
    parser.add_argument("--linux-extension", choices=("0.5.40", "0.5.41"), help="Ubuntu 설치본의 확장 버전 (기본은 Ubuntu 시험판)")
    parser.add_argument("--linux-polling", choices=("legacy", "disabled"), help="0.5.41 Ubuntu IDE에서 검증할 서버의 화면 공유 정책")
    parser.add_argument("--ubuntu-image", help="격리 시험용 Ubuntu 24.04 X11 이미지 ID")
    parser.add_argument("--qa-namespace-profile", type=Path, help="시험 컨테이너 전용 프로필")
    parser.add_argument("--linux-test-font", type=Path, help="Ubuntu 화면 시험에만 사용할 Noto Sans CJK KR Regular")
    args = parser.parse_args()
    if (args.mac_polling or args.mac_extension) and not args.mac_ide:
        parser.error("--mac-polling과 --mac-extension은 --mac-ide와 함께 지정하세요.")
    linux_input = args.linux_zip or args.linux_kit or args.wsl_zip
    if (args.linux_polling or args.linux_extension) and not linux_input:
        parser.error("--linux-polling과 --linux-extension은 --linux-kit, --linux-zip 또는 --wsl-zip과 함께 지정하세요.")
    if args.wsl_zip:
        from scripts.ide.package_wsl_seat import VERSION
        if args.linux_extension not in (None, VERSION):
            parser.error(f"WSL2 편집기 시험에는 {VERSION} 평가판을 지정하세요.")
        args.linux_extension = VERSION
    if ((args.mac_polling and args.mac_extension == "0.5.40")
            or (args.linux_polling and args.linux_extension == "0.5.40")):
        parser.error("공유 요청 억제 시험은 0.5.41 이상 설치본에서 실행하세요.")
    if not __debug__ or os.getuid() == 0:
        parser.error("일반 계정과 검증문을 활성화한 Python으로 실행하세요.")
    if not re.fullmatch(r"[a-z0-9][a-z0-9./:_-]{1,439}@sha256:[0-9a-f]{64}", args.image):
        parser.error("장비에 준비된 시험 이미지와 고정 지문을 지정하세요.")
    args.archive, args.offline = args.archive.absolute(), args.offline.absolute()
    linux = any([linux_input, args.linux_sha256, args.ubuntu_image, args.qa_namespace_profile, args.linux_test_font])
    desktop = args.mac_ide is not None or linux
    if linux:
        if (args.mac_ide or args.mac_sha256 or not linux_input or not args.operator
                or not re.fullmatch("[a-f0-9]{64}", args.linux_sha256 or "")
                or not re.fullmatch("sha256:[a-f0-9]{64}", args.ubuntu_image or "")):
            parser.error("Ubuntu 또는 WSL2 설치본과 지문, --operator, --ubuntu-image를 함께 지정하세요.")
        if args.wsl_zip:
            args.wsl_zip = args.wsl_zip.absolute()
        elif args.linux_zip:
            args.linux_zip = args.linux_zip.absolute()
        else:
            args.linux_kit = args.linux_kit.absolute()
    elif desktop or args.mac_sha256 is not None:
        if (sys.platform != "darwin" or os.uname().machine != "arm64" or not args.operator or not desktop
                or not re.fullmatch("[0-9a-f]{64}", args.mac_sha256 or "")):
            parser.error("Apple Silicon, --operator, --mac-ide와 --mac-sha256을 함께 사용하세요.")
        args.mac_ide = args.mac_ide.absolute()
    out = args.output.absolute()
    if (not out.parent.is_dir() or out.parent.resolve() != out.parent or os.path.lexists(out)
            or (linux and out.is_relative_to(linux_input.resolve()))
            or any(out.is_relative_to(p.resolve()) for p in (ROOT, args.offline, ROOT.parent / "output"))
            or len(os.fsencode(out / "work-xxxxxxxx/server/run/control.sock")) > 100):
        parser.error("설치 원본 및 캐시 밖의 짧은 새 시험 경로를 지정하세요.")
    os.umask(0o077)
    with exclusive_rehearsal(), qa_run.attempt(out, ROOT.parent / "output") as (stage, log):
        app = Installation(stage, args, log)
        if linux:
            from installed_linux_seat import exercise_seat
            exercise_seat(app, args)
        elif desktop:
            from installed_mac_seat import exercise_seat
            exercise_seat(app, args)
        else:
            exercise(app, args)
        check_ports()
        assert len(log["routes"]) == (2 if desktop else 3)
        assert sha256(args.archive.read_bytes()).hexdigest() == args.sha256
        total = sum(meta.st_size for path in stage.rglob("*") if stat.S_ISREG((meta := path.lstat()).st_mode))
        log.update(passed=True, synthetic=True, production_approved=False, temporary_file_bytes=total)
    assert json.loads(_read(out / "summary.json", 1 << 20)) == dict(log, scratch_removed=True)
    print("verified and cleaned", out / "summary.json", flush=True)


if __name__ == "__main__":
    main()
