"""Stage a sealed, isolated Ubuntu teaching and disaster recovery rehearsal."""
from hashlib import sha256
import json
from pathlib import Path

import check_field_trial as field
from scripts import build_first_class_recovery as recovery
from scripts import build_publication_install as installer, build_publication_operations as operations
from scripts.qa_files import _read, _require
from scripts.ubuntu_release import FIRST_CLASS, resolve

HERE = Path(__file__).resolve().parent
PROFILE = resolve(FIRST_CLASS)
EDITIONS = ("standard", "google")
ERROR = "첫 수업용 설치판, 교체 환경과 실제 성적 기록을 확인하세요."
move = field._private_module("check_server_move")
emergency = field._private_module("emergency_guest")
change = field._private_module("check_publication_move").change
emergency._TOOLS = change(emergency._TOOLS.encode(), emergency.TOOL, recovery.NAME).decode()
emergency.TOOL = recovery.NAME
KIT = "521cc4190955c90338ecc23884ee378d66ea96664aeb6b36e9012cea718c39ec"
EVENTS = [[step.replace("graded-60", "graded-100") for step in emergency.EVENTS[0]],
          [step.replace("graded-100", "graded-60") for step in emergency.EVENTS[1]]]


def lesson(edition, step):
    return dict(edition=edition, phase=("before", "after")[step], mfa_verified=True, trial_downloads=4,
                trial_kit_sha256=KIT, roster_activated=2, distinct_pdfs=2, distinct_marks=2,
                private_column_hidden=True, second_student_no_submission=True, submissions=step + 1,
                current=(100, 60)[step], prior_best=100 if step else None, source_verified=True,
                **({"restored": True} if step else {"drafts_hidden": True}))


def boot_program(edition):
    data = change(_read(HERE / "board_restore_candidate.py", 32768), "f199b2ad85c3", FIRST_CLASS)
    data = change(change(data, "BOARD_EDITION", edition), "BOARD_MANIFEST", PROFILE.manifests[edition])
    data = change(data, '        control("start", deny=True)', '''        control("start", deny=True)
        assert control("setup-status")["first_admin"] == "restore-pending"
        command([PY, "-ESB", SOURCE / "scripts/deploy/deploy.py", "init-admin", "--profile", PROFILE,
                 "--username", "owner", "--name", "시험 관리자"], deny=True)
        assert control("setup-status")["first_admin"] == "restore-pending"
        assert not (ROOT / "run/supervisor.lock").exists()''')
    data = change(data, '        admin = runpy.run_path', '''        assert control("setup-status")["first_admin"] == "create"
        control("start", deny=True)
        assert control("setup-status")["first_admin"] == "create"
        command([ROOT / ".venv/bin/python", "-IB", "-m", "autograde.instructor_identity_cli",
                 "--config", ROOT / "pilot.csv", "init"])
        assert control("setup-status")["first_admin"] == "resume"
        admin = runpy.run_path''')
    return change(data, '        if EDITION == "google":', '''        assert control("setup-status")["first_admin"] == "ready"
        assert (HOME / ".password").stat().st_mode & 0o777 == 0o600
        if EDITION == "google":''')


def material(media, edition):
    _require(edition in EDITIONS, ERROR)
    files = operations.tools(release=FIRST_CLASS)
    files.update(recovery.tools())
    files[f"Autograde-Portal-{edition}.zip"] = operations.reviewed(media, release=FIRST_CLASS)[edition]
    files[installer.NAME] = installer.build(release=FIRST_CLASS)
    files["Autograde-Runtime-arm64.zip"] = installer.runtime(media, "arm64")
    files["boot_candidate.py"] = boot_program(edition)
    raw = _read(HERE / "offline_install_guest.py", 32768)
    files["offline_install_guest.py"] = change(raw, "    assert b'\"account_created\": true' in captured",
        """    assert b'"account_created": true' in captured
    with (HOME / ".password").open("xb") as private:
        private.write(password)""")
    for path in (HERE / "first_class_lesson.py", HERE.parents[2] / "scripts/demo_python_class.py",
                 *(HERE.parent / (m + ".py") for m in ("first_class_publications", "institution_capacity",
                      "institution_capacity_export", "python_class_load", "seat_publications"))):
        files[path.name] = _read(path, 128 << 10)
    for key, body in files.items():
        if key.endswith(".py"):
            compile(body, key, "exec", dont_inherit=True)
    return files


def controller(files, prior, edition):
    # Keep the systemd boot, sealed input disk, PID 1 and no-NIC guards intact.
    payload = move.controller(files, prior)
    code = change(payload["controller.py"], "6e6e9655ee88", FIRST_CLASS, 2)
    code = change(code, "5e80ad682b83de91", PROFILE.manifests[edition][:16])
    code = change(code, '    response = run(*USER, PY, "-ISB", "boot_candidate.py", timeout=1050, report=True)',
        '    response = run(*USER, PY, "-ISB", "boot_candidate.py", PRIOR["proof"], timeout=1050, report=True)')
    if edition == "google":
        code = change(change(code, "server-standard", "server-google"), "standard.pem", "google.pem")
        code = change(code, 'reply["edition"] == "standard"', 'reply["edition"] == "google"')
        code = change(code, '    check("restored", archive, pin, receipt)', '''    check("restored", archive, pin, receipt)
    run(*USER, PY, "-ISB", "boot_candidate.py", "configure-google", report=True)''')
    code = emergency.adapt(code, edition)
    code = change(code, '    fields = second_host() if PRIOR else first()', '''    with DISK.open("rb") as disk:
        print("[field] program-" + disk.read(512).splitlines()[1].decode("ascii"), flush=True)
    fields = second_host() if PRIOR else first()''')
    code = change(code, '    mark("checked-" + phase)', '''    body = report.read_bytes()
    assert len(body) < 2048 and body.endswith(b"\\n") and body.count(b"\\n") == 1
    print("[report]", phase, reply["report_sha256"], body[:-1].decode("ascii"), flush=True)
    mark("checked-" + phase)''')
    code = change(code, "score=100 if PRIOR else 60", "score=60 if PRIOR else 100")
    before, after = code.index(b"def lesson(phase):"), code.index(b"def save(phase, boot_id, delta):")
    expected = {row["phase"]: row for row in [lesson(edition, 0), lesson(edition, 1)]}
    body = f'''def lesson(phase):
    assert control("setup-status")["first_admin"] == "service-active"
    result = run(*USER, ROOT / ".venv/bin/python", "-IB", "first_class_lesson.py", phase, "{edition}",
                 report=True, timeout=670)
    target = {expected!r}[phase]
    observed = json.loads(result)
    assert type(observed) is dict and observed.keys() == target.keys(), "Unexpected response fields"
    for key, value in target.items():
        actual = observed[key]
        if key in ("current", "prior_best") and value is not None:
            # The scoring API may serialize a whole score as 100.0.
            assert type(actual) in (int, float) and actual == value, key
        else:
            assert type(actual) is type(value) and actual == value, key
    assert not (HOME / ".password").exists()
    print("[lesson]", json.dumps(target, sort_keys=True, separators=(",", ":")), flush=True)
    mark("graded-" + str(target["current"]))


'''
    code = code[:before] + body.encode() + code[after:]
    _require(len(code) < 65536 and b"--reference" not in code and b"--compare-data-root" not in code, ERROR)
    compile(code, "controller.py", "exec", dont_inherit=True)
    payload["controller.py"] = code
    return payload
