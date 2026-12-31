"""Ubuntu desktop acceptance against an installed local portal.

The non-root X11 client has no external network and no Docker socket. Only
student API requests are relayed over its private stdin/stdout to our own test
installation. Never forward a URL or select a server supplied by the guest.
"""
import base64
from contextlib import contextmanager
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import secrets
import shutil
import subprocess
from zipfile import ZIP_STORED, ZipFile

from seat_polling import Polling
from scripts.qa_files import _read

ROOT = Path(__file__).resolve().parents[2]
trial = runpy.run_path(str(ROOT / "scripts/ide/check-python-linux-trial.py"))
BOOT = r'''
set -euo pipefail
. /etc/os-release
test "$ID" = ubuntu && test "$VERSION_ID" = 24.04
test "$(uname -m)" = x86_64 && test "$(id -u)" = 1000
export HOME="$(mktemp -d)" XDG_RUNTIME_DIR="$(mktemp -d)"
cd "$HOME"
timeout 180s head -c "$3" > seat.tar.gz
printf '%s  seat.tar.gz\n' "$2" | sha256sum --check --quiet -
tar -xzf seat.tar.gz --no-same-owner
rm seat.tar.gz
dir="$HOME/$1"
shift 3
auth=$(mktemp "$XDG_RUNTIME_DIR/auth.XXXXXX")
exec dbus-run-session -- xvfb-run -a -f "$auth" -s '-screen 0 1440x900x24 -nolisten tcp' \
  timeout 1200s "$dir/runtime/bin/node" /qa/linux_desktop.cjs "$dir" "$@"
'''
STUDENTS = ("990001", "990002", "990001")
EXPECTED = (((60, None), (100, 60), (60, 100)), ((100, None),), ((100, 100),))


def _route(message):
    # Keep only known public route names. The unmodified URL may contain a student ID.
    raw = message["path"].partition("?")[0]
    for pattern, label in ((r"/healthz", "health"), (r"/readyz", "readiness"),
                           (r"/v1/assignments/[^/]+/document", "assignment-document"),
                           (r"/v1/submissions/[^/]+/result", "grade-result"),
                           (r"/v1/submissions/[^/]+", "submission"),
                           (r"/v1/assignments/[^/]+/learning-checkpoints.*", "checkpoints"),
                           (r"/v1/classroom/screen-share", "screen-share"),
                           (r"/v1/classroom/commands/poll", "classroom-poll"),
                           (r"/v1/classroom/events", "classroom-event"), (r"/v1/materials/.*", "materials")):
        if re.fullmatch(pattern, raw):
            return label
    return "other"


def _outcome(message, reply):
    label, status = _route(message), reply["status"]
    if status < 400:
        return f"{label} {status}"
    if label == "screen-share" and status == 404 and message["method"] == "POST":
        error = json.loads(base64.b64decode(reply["body"], validate=True)).get("error", {})
        action = json.loads(base64.b64decode(message["body"], validate=True)).get("action")
        if error.get("code") == "screen_share_disabled" and action == "poll":
            return "screen-share disabled 404"
    raise AssertionError(f"Unexpected student response ({label}, {status})")


def _polling_ready(polling, seat, transition):
    # The guest must keep its HTTPS relay running while waiting for a late
    # command. Blocking this loop would also block the very request we need.
    if not polling:
        return True
    if transition == "restore":
        assert seat == 2
    restored = seat == 2 and transition == "exit"
    row = polling.records[-1]
    assert row["session"] == seat + 1 and row["workspace"] == ("restored" if restored else "starter")
    if not polling.ready(prolonged=seat == 0):
        return False
    if transition == "restore":
        polling.scope(seat + 1, "restored")
    return True


def _polling_summary(polling, outcomes):
    # Count every matching request on the guest relay independently of the
    # installed server's local observer. Never persist a payload or session ID.
    assert not polling.failure, polling.failure
    assert [(r["session"], r["workspace"]) for r in polling.records] == [
        (1, "starter"), (2, "starter"), (3, "starter"), (3, "restored")]
    expected = {"classroom-poll 200": sum(r["command_ok"] for r in polling.records)}
    if polling.expect_probe:
        expected["screen-share disabled 404"] = len(polling.records)
    actual = {k: n for k, n in outcomes.items() if k.startswith(("classroom-poll ", "screen-share "))}
    assert actual == expected
    return dict(mode=polling.mode, scopes=polling.records)


def _fixture(app, args, kit, length):
    import playwright
    from classroom_https import _certificate

    qa = app.stage / "linux-client"
    qa.mkdir()
    _certificate(qa)
    shutil.copyfile(Path(__file__).with_name("linux_desktop.cjs"), qa / "linux_desktop.cjs")
    work = app.source / "src/autograde/workshops/python_bicycle"
    for key in ("starter/main.py", "instructor/partial.py", "instructor/solution.py"):
        shutil.copyfile(work / key, qa / Path(key).name)
    helper = Path(playwright.__file__).parent / "driver/package"
    shutil.copytree(helper, qa / "playwright", symlinks=True)
    assert all(not p.is_symlink() and (p.is_dir() or p.is_file()) for p in qa.rglob("*"))
    # Public *inside* the disposable guest, private to the rehearsal owner on the host.
    for path in (qa, *qa.rglob("*")):
        path.chmod(0o755 if path.is_dir() else 0o644)
    flags = []
    if args.linux_test_font:
        # The stock Xvfb image may lack Hangul. Use only a known font in this
        # disposable VM. Never put the font or its host path in the student kit.
        font = _read(args.linux_test_font, 20 << 20)
        pin = sha256(font).hexdigest()
        assert pin == "6bcb2a0703aa137e874fc2dffa85f6c21ba9a67fa329e81b8c801663af7e992a"
        copy = app.stage / "NotoSansCJKkr-Regular.otf"
        with copy.open("xb") as stream:
            stream.write(font)
        copy.chmod(0o644)
        flags += ["--mount", f"type=bind,src={copy},dst=/usr/local/share/fonts/{copy.name},ro"]
        app.log["test_font_sha256"] = pin
    if args.qa_namespace_profile:
        profile = args.qa_namespace_profile.resolve(strict=True)
        assert sha256(_read(profile, 128 << 10)).hexdigest() == trial["QA_PROFILE"]
        flags += ["--security-opt", "seccomp=" + str(profile)]
    if args.wsl_zip:
        from scripts.ide import package_wsl_seat as seat
        archive = args.wsl_zip
        folder, member = seat.NAME, archive.stem + "/" + seat.LINUX
    else:
        name = trial["archive_name"](kit["extensionVersion"])
        archive = args.linux_zip or (args.linux_kit / name)
        member = archive.stem + "/" + name if args.linux_zip else None
        folder = name.removesuffix(".tar.gz")
    assert archive.resolve(strict=True) == archive
    assert "," not in str(qa)
    flags += ["--mount", f"type=bind,src={qa},dst=/qa,ro"]
    command = ["docker", "run", "-i", "--pull=never", "--rm", "--init", "--platform=linux/amd64",
               "--network=none", "--user=1000:1000", "--security-opt=no-new-privileges", *flags,
               "--memory=4g", "--shm-size=512m", "--pids-limit=512", "--entrypoint=/bin/bash",
               args.ubuntu_image, "-ec", BOOT, "seat", folder,
               kit["archiveSha256"], str(length)]
    if args.wsl_zip:
        command.append("--wsl-payload")
    return command, archive, length, kit["archiveSha256"], member


@contextmanager
def _client(command, archive, length, pin, member):
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as proc:
        def send(data):
            proc.stdin.write(json.dumps(data).encode() + b"\n")
            proc.stdin.flush()

        def read():
            message = trial["read_frame"](proc.stdout)
            assert type(message) is dict
            return message

        try:
            trial["stream_archive"](archive, length, pin, proc.stdin, member=member)
            yield send, read
            assert proc.wait(timeout=25) == 0
        finally:
            if proc.poll() is None:
                proc.stdin.close()
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.terminate()


def _replace(app):
    backup = app.backup(0, receipts=4)
    before = app.stage / "previous"
    app.root.rename(before)
    app.install()
    compare = ["--compare-data-root", before / "data"]
    result = app.invoke("rehearse-restore", *backup, *compare, ops=True)
    assert result["checks"]["checkpoint_history_compared"] and result["checks"]["learning_checkpoints"] >= 2
    assert app.invoke("restore", "--archive", *backup, *compare)["started"] is False


def _inspect_wsl(path, pin, version):
    # Accept the complete delivered pair, not an arbitrary Linux tar renamed
    # for WSL. Check the outer digest and the independent component digests.
    from scripts.ide import collect_windows_seat as delivery, package_wsl_seat as seat
    from scripts.ide.prepare_windows_seat import EXPECTED

    require = trial["require"]
    require(path.resolve(strict=True) == path.absolute() and path.name == delivery.NAME + ".zip"
            and version == seat.VERSION and 0 < path.stat().st_size < 1 << 30, "WSL2 evaluation")
    require(pin == EXPECTED and trial["sha"](path) == pin, "WSL2 ZIP digest")
    prefix = delivery.NAME + "/"
    manifest = sha256(delivery.sums(delivery.PINS)).hexdigest()
    with ZipFile(path) as source:
        for item in source.infolist():
            limit = 1 << 30 if item.filename == prefix + seat.LINUX else 1 << 20
            require(item.compress_type == ZIP_STORED and 0 < item.file_size < limit and
                    item.external_attr >> 16 == 0o100644, "WSL2 ZIP entry")
        length = source.getinfo(prefix + seat.LINUX).file_size
    delivery.verify_zip(path, {**delivery.PINS, "SHA256SUMS": manifest})
    return dict(archiveSha256=delivery.PINS[seat.LINUX], extensionVersion=version), manifest, length


def _inspect(args, version):
    if args.wsl_zip:
        return _inspect_wsl(args.wsl_zip, args.linux_sha256, version)
    if args.linux_zip:
        return trial["inspect_delivery"](args.linux_zip, args.linux_sha256, version=version)
    kit = trial["inspect_inputs"](args.linux_kit, args.linux_sha256, version=version)
    return kit, args.linux_sha256, (args.linux_kit / trial["archive_name"](version)).stat().st_size


def exercise_seat(app, args):
    from check_rubric_installation import _assignment_admin, _login, _open_section
    from installed_mac_seat import _issue, _portal, _dashboard, _ledgers
    from institution_capacity import enroll_one, _login as student_login

    version = args.linux_extension or trial["VERSION"]
    assert version in {"0.5.40", "0.5.41"} and (not args.linux_polling or version == "0.5.41")
    kit, manifest_pin, length = _inspect(args, version)
    polling = (Polling(args.linux_polling or "legacy", share_supported=not args.wsl_zip)
               if version == "0.5.41" else None)
    command = _fixture(app, args, kit, length)
    demo = runpy.run_path(str(ROOT / "scripts/demo_python_class.py"))
    owner, password = (secrets.token_urlsafe(26) for _ in range(2))
    app.install()
    app.accounts(owner, password)
    history = {student: [] for student in STUDENTS}
    scores, receipts = [], set()
    requests = 0
    outcomes = {}
    with _client(*command) as (send, read):
        hello = {"client": "linux-x64", "version": version, "gui": "x11"}
        if args.wsl_zip:
            hello.update(client="wsl2-x64", wslg=False, sandbox="user-namespace", share_supported=False)
        assert read() == hello
        send(dict(api=app.api.public_base_url, web=app.web.public_base_url))
        for phase in range(2):
            if phase:
                _replace(app)
            with app.serving(polling):
                admin = _assignment_admin(app.root, args.image)
                if not phase:
                    visitor, _ = _login(demo, app.web, "faculty", password)
                    base, course = _open_section(app, demo, owner, visitor)
                    teacher, _ = _login(demo, app.web, "faculty", password)
                    pins = {student: enroll_one(demo, teacher, course, student) for student in history}
                    assignment = demo["publish"](teacher, base, course, admin)
                else:
                    assert _ledgers(admin) == saved
                _dashboard(admin, course, assignment, history)
                for seat in ((0, 1) if not phase else (2,)):
                    student = STUDENTS[seat]
                    attempts = history[student]
                    if polling:
                        polling.scope(seat + 1, "starter")
                    send({"seat": seat})
                    portal = None
                    results = iter(EXPECTED[seat])
                    for _ in range(500):
                        msg = read()
                        if "path" in msg:
                            reply = trial["student_request"](app.ports[1], msg, tls=app.api.demo_tls_context)
                            outcome = _outcome(msg, reply)
                            outcomes[outcome] = outcomes.get(outcome, 0) + 1
                            if reply["status"] >= 400:
                                print(outcome, flush=True)
                            send(reply)
                            requests += 1
                        elif msg == {"claim": seat}:
                            assert portal is None
                            print("claim requested", seat + 1, flush=True)
                            portal, _ = student_login(demo, app.web, student, pins[student])
                            send({"code": _issue(portal, app, course, student, assignment)})
                        elif msg in ({"seat": seat, "polling": "restore"}, {"seat": seat, "polling": "exit"}):
                            assert portal is not None
                            send({"ready": _polling_ready(polling, seat, msg["polling"])})
                        elif set(msg) == {"receipt", "score", "best", "crop"}:
                            score, best = next(results)
                            assert portal and (msg["score"], msg["best"]) == (score, best)
                            latest = _portal(portal, course, student, assignment)
                            receipt = msg["receipt"]
                            assert receipt not in receipts
                            assert (latest["submission_id"], latest["score"]) == (receipt, score)
                            prior = max(attempts, key=lambda row: row[1], default=(None, None))
                            assert prior == (latest["previous_best_id"], latest["previous_best_score"])
                            assert prior[1] == best
                            receipts.add(receipt)
                            attempts.append((receipt, score))
                            _dashboard(admin, course, assignment, history)
                            raw = base64.b64decode(msg["crop"], validate=True)
                            assert raw.startswith(b"\x89PNG\r\n\x1a\n") and 100 < len(raw) < 128 << 10
                            name = f"score-{len(receipts)}.png"
                            with (app.stage.parent / name).open("xb") as file:
                                file.write(raw)
                            assert _read(app.stage.parent / name, 128 << 10) == raw
                            scores.append(dict(seat="B" if seat == 1 else "A", score=score, previous_best=best,
                                               capture=name, sha256=sha256(raw).hexdigest()))
                            print("GUI = portal", seat + 1, score, best, flush=True)
                            send({"verified": True})
                        else:
                            assert msg == {"empty": seat, "restored": bool(phase)}
                            assert next(results, None) is None
                            assert _polling_ready(polling, seat, "exit")
                            _dashboard(admin, course, assignment, history)
                            print("empty seat", seat + 1, flush=True)
                            break
                    else:
                        raise RuntimeError("Too many test messages")
                if not phase:
                    saved = _ledgers(admin)
                    assert len(saved) == 2
        assert read() == {"finished": True}
    assert (kit, manifest_pin, length) == _inspect(args, version)
    if args.linux_zip:
        app.log["linux_zip_sha256"] = args.linux_sha256
    if args.wsl_zip:
        app.log.update(wsl_zip_sha256=args.linux_sha256, windows_tested=False, wslg_tested=False,
                       sandbox=hello["sandbox"], screen_share_supported=hello["share_supported"])
    assert len(receipts) == 5 and requests > 0
    if polling:
        app.log["classroom_polling"] = _polling_summary(polling, outcomes)
    app.log.update(linux_ide_sha256=kit["archiveSha256"], linux_sums_sha256=manifest_pin,
                   ubuntu_image=args.ubuntu_image, extension=kit["extensionVersion"], client=hello["client"] + "-x11",
                   students=2, empty_after_exit=3, clean_exits=2, interrupted_exits=1, api_requests=requests,
                   api_outcomes=outcomes,
                   saved_dirty_editor=True, replacement_restore=True, scores=scores, unique_receipts=len(scores))
