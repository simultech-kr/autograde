"""Teach, restore and resubmit in two disconnected Ubuntu guests. Synthetic identities only."""
from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import runpy
import ssl
import stat
import sys
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
from zipfile import ZipFile


HOME = Path("/home/ubuntu")
HANDOVER = HOME / ".boot-lesson.json"
PASSWORD = HOME / ".password"
RELEASES = {"standard": "classroom-cf18385c5ce44bca", "google": "classroom-919b502269c48285"}
KIT_SHA256 = "521cc4190955c90338ecc23884ee378d66ea96664aeb6b36e9012cea718c39ec"
IMAGE = ("docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:"
         "457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6")


def guard(phase, edition):
    if not (__debug__ and sys.flags.isolated and sys.dont_write_bytecode and sys.platform == "linux"
            and os.getuid() == os.geteuid() == 1000 and os.uname().machine == "aarch64"
            and Path.home() == Path.cwd() == HOME and HOME.stat().st_uid == 1000
            and phase in ("before", "after") and edition in RELEASES
            and "init=/usr/sbin/ag-init" in Path("/proc/cmdline").read_text().split()
            and Path("/proc/1/comm").read_text().strip() == "systemd" and os.listdir("/sys/class/net") == ["lo"]
            and Path("/dev/vdb").is_block_device() and Path("/dev/vdc").is_block_device()
            and Path("/sys/class/block/vdc/ro").read_text().strip() == "1"):
        raise ValueError("Isolated first-class guests only")
    root = HOME / ("server-" + edition)
    assert root.resolve(strict=True) == root and Path(sys.prefix) == root / ".venv"
    state = json.loads((root / "installation.json").read_bytes())
    assert state["status"] == "installed" and state["release_id"] == RELEASES[edition]
    config = json.loads((root / "deployment.json").read_bytes())
    assert config["web_url"] == "https://127.0.0.1:20010" and config["api_url"] == "https://127.0.0.1:20000"
    assert config["install_dir"] == str(root) and config["runner_image"] == IMAGE
    context = ssl.create_default_context(cafile=HOME / (edition + ".pem"))
    web = SimpleNamespace(public_base_url=config["web_url"], demo_tls_context=context)
    api = SimpleNamespace(public_base_url=config["api_url"], demo_tls_context=context)
    return SimpleNamespace(root=root, web=web, api=api, log=dict(phase=phase, edition=edition))


def _private(path):
    with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
        info = os.fstat(stream.fileno())
        assert stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_uid == os.getuid()
        assert not info.st_mode & 0o077 and os.path.samestat(info, path.lstat()) and 0 < info.st_size < 4096
        raw = stream.read(4096)
        assert len(raw) == info.st_size
    return raw, info


def _teacher(app, demo, saved, before):
    from autograde.instructor_sessions import totp

    teacher = demo["Browser"](app.web)
    if not before:
        # The source and replacement clocks are independent. Never replay a factor.
        until = time.monotonic() + 65
        while int(time.time()) // 30 <= saved["counter"]:
            if time.monotonic() >= until:
                raise TimeoutError("Guest clock")
            time.sleep(.25)
    login = "/instructor/login"
    field = demo["field"]
    csrf = field(teacher.request(login), "csrf")
    factor = "" if before else totp(saved["seed"], int(time.time()) // 30)
    path = teacher.request(login, expected=(303,), form=dict(
        csrf=csrf, username="owner", password=saved["password"], factor=factor))
    if before:
        assert path == "/instructor/account"
        setup = teacher.request(path + "/mfa", form=dict(csrf=field(teacher.request(path), "csrf")))
        saved["seed"] = re.search(rb"<code>([A-Z2-7]{32})</code>", setup)[1].decode()
        saved["counter"] = int(time.time()) // 30
        result = teacher.request(path + "/mfa/confirm", form=dict(
            csrf=field(setup, "csrf"), factor=totp(saved["seed"], saved["counter"])))
        assert result.count(b"RC-") == 8
    else:
        assert path == "/instructor"
    app.log["mfa_verified"] = True
    return teacher


def _teach(app, demo, teacher, saved, trial, preset):
    from autograde.assignment_admin import AssignmentAdminService
    from autograde.course_admin import CourseAdminService
    from autograde.platform_state import PlatformStateStore
    from autograde.settings import AppPaths

    field = demo["field"]
    csrf = field(teacher.request("/instructor/admin"), "csrf")
    base = teacher.request("/instructor/courses", expected=(303,), form=dict(
        csrf=csrf, code="py101", name="Python 입문", year=str(time.gmtime().tm_year),
        semester="2", section="01", description="Ubuntu 모의 수업 검증용"))
    course = re.fullmatch(r"/courses/([a-z0-9_-]+)/instructor", base)[1]
    review = field(teacher.request(base + "/settings"), "opening_review")
    teacher.request(base + "/status", expected=(303,), form=dict(
        csrf=csrf, status="active", confirm="yes", opening_review=review))
    pins = trial.prepare(app, demo, teacher, base, course)
    paths = AppPaths(app.root / "data")
    state = PlatformStateStore(paths.database, initialize=False)
    admin = AssignmentAdminService(state, paths, course_status=CourseAdminService(state).get_course,
                                   grading_runtime="docker", runner_image=IMAGE, languages=("python",))
    assignment = demo["publish"](teacher, base, course, admin, preset=preset)
    saved.update(course=course, assignment=assignment, pins=pins)


def _publications(app, demo, teacher, trial, saved, seats):
    files, digest = trial._downloads(teacher)
    with ZipFile(BytesIO(files["materials.zip"])) as materials:
        for index, (key, seat) in enumerate(zip(trial.STUDENTS, seats, strict=True)):
            trial._verify_student(demo, seat.portal, saved["course"], index, saved["material"],
                                  materials.read(key + ".pdf"))
    app.log.update(trial_kit_sha256=digest, trial_downloads=4, roster_activated=2, distinct_pdfs=2,
                   distinct_marks=2, private_column_hidden=True)


def _verify(saved, seats, records):
    from institution_capacity import _verify

    owner, peer = seats
    course, assignment = saved["course"], saved["assignment"]
    history = owner.client.request(f"/v1/assignments/{assignment}/history")
    assert not history["has_more"]
    assert [(r["submission_id"], r["source_sha256"]) for r in history["submissions"]] == [
        (sid, digest) for sid, _, digest in records]
    assert not peer.client.request(f"/v1/assignments/{assignment}/history")["submissions"]
    for index, (sid, score, digest) in enumerate(records):
        receipt = f"/v1/submissions/{sid}"
        result = owner.client.request(receipt + "/result")["result"]
        assert result["score"] == score and result["source_sha256"] == digest
        assert "sha256:" + sha256(owner.client.request(receipt + "/source")).hexdigest() == digest
        for suffix in ("/result", "/source"):
            peer.client.request(receipt + suffix, expected=(403, 404))
        if index == 0:
            prior = records[1] if len(records) > 1 else None
            _verify(owner, course, assignment, sid, digest, score, prior, result, "990001")
    path = f"/courses/{course}/results"
    anchor = f'data-score-assignment="{assignment}"'
    card = owner.portal.request(path).decode().split(anchor, 1)[1].split("</article>", 1)[0]
    assert "100 / 100점" in card
    if len(records) == 2:
        assert card.index("60 / 100점") < card.index("100 / 100점")
    other = peer.portal.request(path).decode()
    assert "공식 제출 전" in other.split(anchor, 1)[1].split("</article>", 1)[0]
    assert all(sid not in other for sid, _, _ in records) and " / 100점" not in other


def trial_run(phase, edition):
    app = guard(phase, edition)
    sys.path.append(str(HOME))
    import first_class_publications as trial
    from autograde.platform_bundle import BundleStore
    from autograde.python_workshop import build_workshop, QUICK_START
    from institution_capacity import _connect, _logout

    boot = Path("/proc/sys/kernel/random/boot_id").read_text().strip()
    before = phase == "before"
    if before:
        assert not os.path.lexists(HANDOVER)
        raw, meta = _private(PASSWORD)
        assert re.fullmatch(rb"[A-Za-z0-9_-]{40}", raw)
        saved = dict(edition=edition, boot=boot, password=raw.decode("ascii"))
        assert os.path.samestat(meta, PASSWORD.lstat())
        PASSWORD.unlink()
    else:
        assert not os.path.lexists(PASSWORD)
        raw, meta = _private(HANDOVER)
        saved = json.loads(raw)
        assert saved["edition"] == edition and saved["boot"] != boot and saved["first"][1] == 100
        assert re.fullmatch(r"[a-z0-9_-]+", saved["course"]) and re.fullmatch(r"basn_[A-Za-z0-9_-]+", saved["assignment"])
    demo = runpy.run_path(str(HOME / "demo_python_class.py"))
    teacher = _teacher(app, demo, saved, before)
    if before:
        _teach(app, demo, teacher, saved, trial, QUICK_START)
    course, assignment = saved["course"], saved["assignment"]
    example = build_workshop(QUICK_START)
    with ZipFile(BytesIO(example["starter"])) as archive:
        starter = {"main.py": archive.read("main.py")}
    seats = [_connect(demo, starter, app.web, app.api, course, key, saved["pins"][key], assignment)
             for key in trial.STUDENTS]
    records = []
    if before:
        current = seats[0].portal.request("/student/api/course/" + course)["result"]
        item, = current["materials"]["items"]
        saved["material"] = item["download_path"].split("/")[-2]
        assert re.fullmatch("mat_[0-9a-f]{32}", saved["material"])
    else:
        _publications(app, demo, teacher, trial, saved, seats)
        records.append(tuple(saved["first"]))
        _verify(saved, seats, records)
        app.log["restored"] = True
    assert app.log["trial_kit_sha256"] == KIT_SHA256
    page = teacher.request(f"/courses/{course}/instructor")
    teacher.request("/instructor/logout", form=dict(csrf=demo["field"](page, "csrf")), expected=(303,))
    with ZipFile(BytesIO(example["grading"])) as archive, TemporaryDirectory(dir=HOME) as work:
        source = archive.read(("solution" if before else "negative") + "/main.py")
        sid, result = demo["submit"](seats[0].client, assignment, BundleStore(Path(work) / "client"), source)
    assert result["score"] == (100 if before else 60)
    records.insert(0, (sid, result["score"], result["source_sha256"]))
    _verify(saved, seats, records)
    for seat in seats:
        _logout(seat)
    if before:
        saved["first"] = records[0]
        with HANDOVER.open("x") as out:
            json.dump(saved, out)
            out.flush()
            os.fsync(out.fileno())
    else:
        assert os.path.samestat(meta, HANDOVER.lstat())
        HANDOVER.unlink()
    app.log.update(second_student_no_submission=True, submissions=len(records),
                   current=records[0][1], prior_best=None if before else records[1][1], source_verified=True)
    return app.log


if __name__ == "__main__":
    os.umask(0o077)
    try:
        print(json.dumps(trial_run(*sys.argv[1:]), separators=(",", ":")), flush=True)
    except Exception as exc:
        tb, lines = exc.__traceback__, []
        while tb:
            lines.append(f"{Path(tb.tb_frame.f_code.co_filename).name}:{tb.tb_lineno}")
            tb = tb.tb_next
        print("First class", type(exc).__name__, ",".join(lines), file=sys.stderr)
        sys.exit(1)
