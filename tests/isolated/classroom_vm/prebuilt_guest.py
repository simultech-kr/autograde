"""Bind the original sealed classroom VM exercise to the reviewed precompiled web installer."""
from hashlib import sha256
from io import BytesIO
from zipfile import ZipFile

import first_x86_payload as original
from prebuilt_verify import WEB_PINS as TOOLS
from scripts import first_class_receiving as intake
from scripts.qa_files import _read, _require

NAME = "Autograde-Web.pyz"
RELEASE = intake.FIRST_CLASS
PAYLOADS = {
    "standard": "c4f7c03db7b9a3becd055446be4315ab9e4a88c192e758a71ca986f722b91b83",
    "google": "49878dfa9f7f4224358f02bfce38ec8950b77c427f8ccb9fcc6e1ed16a16b284",
}
ERROR = "원본 설치판과 검증한 웹 도구의 판, 구성 파일, 지문을 확인하세요."

# Insert this guest-only function before the existing setup routine. The two
# negative installer checks still exercise the original specific error codes.
_WEB = '''
def prebuilt(expected, temp, report=None, pin=None, *, deny=False):
    restoring = report is not None
    action = "restore-setup" if restoring else "install"
    args = ["/usr/bin/taskset", "-c", "0", PY, "-ISB", HOME / "Autograde-Web.pyz", action, "--kit", KIT]
    if restoring:
        args.extend(["--source-report", report, "--source-sha256", pin])
    raw = command(args, deny=deny)
    assert not list(temp.iterdir()) and 0 < len(raw) < 4096
    reply = json.loads(raw)
    assert raw == (json.dumps(reply, sort_keys=True, ensure_ascii=False) + "\\n").encode()
    if deny:
        assert restoring and expected is None and reply["ok"] is False and reply["stage"] == "restore"
        assert reply["production_approved"] is False
        return
    assert expected in (("restore-pending",) if restoring else ("installed", "already-installed"))
    applied = expected != "already-installed"
    checks = dict(health=True, instructor=True, student=True, classroom=True, assets=True, headers=True)
    result = dict(ok=True, release=RELEASE, edition=EDITION, arch="amd64", node="v26.15.1", npm="11.21.3",
                  action=action, status=expected, payload_applied=applied,
                  payload_sha256="WEB_PAYLOAD" if applied else None, http=checks if applied else {},
                  temporary_removed=True, compiled_here=False, production_approved=False,
                  service_started=False, grading_verified=False)
    if restoring:
        assert sha256(report.read_bytes()).hexdigest() == pin
        result["restored"] = False
    assert raw == (json.dumps(result, sort_keys=True) + "\\n").encode()


'''


def candidate(body, edition):
    change = original.change
    body = change(body, "def install(source_pin):",
                  _WEB.replace("WEB_PAYLOAD", PAYLOADS[edition]) + "def install(source_pin):")
    body = change(body, "    for artifact in (ARCHIVE, RUNTIME, INSTALL):",
                  f'    for artifact in (ARCHIVE, RUNTIME, INSTALL, KIT / "{intake.PROFILE.kit}.zip",\n'
                  '                     KIT / "START.html", KIT / "SHA256SUMS"):')
    body = change(body, '        assert launch("install") == "installed"',
                  '        prebuilt("installed", temp)')
    body = change(body, '        assert launch("install") == "already-installed"',
                  '        prebuilt("already-installed", temp)')
    body = change(body, '        assert launch("install", restore=True) == "restore-pending"',
                  '''        prebuilt(None, temp, report, "0"*64, deny=True)
        assert not ROOT.exists()
        prebuilt("restore-pending", temp, report, source_pin)''')
    body = change(body, '        assert launch("install", restore=True, deny=True) == "existing"',
                  '''        prebuilt(None, temp, report, source_pin, deny=True)
        assert launch("install", restore=True, deny=True) == "existing"''')
    # Only phase names are safe on the VM console. Keep the previous redaction.
    body = change(body, '        # Only report a small closed set of codes, no command line, paths or credentials.',
                  '''        for stage in ("input", "node", "package", "target", "http", "restore"):
            if ('"stage": "' + stage + '"').encode() in proc.stdout:
                print("web", stage, file=sys.stderr)''')
    compile(body, "boot_candidate.py", "exec", dont_inherit=True)
    return body


def materials(media, edition):
    _require(edition in PAYLOADS and media.resolve(strict=True) == media, ERROR)
    folder = media / ("Autograde-Ubuntu-Web-Review-" + RELEASE) / edition
    _require(folder.resolve(strict=True) == folder, ERROR)
    app = _read(folder / NAME, 65 << 20)
    _require(sha256(app).hexdigest() == TOOLS[edition], ERROR)
    with ZipFile(BytesIO(app)) as archive:
        _require(archive.namelist().count("portal.bin") == 1
                 and sha256(archive.read("portal.bin")).hexdigest() == PAYLOADS[edition], ERROR)

    files = original.materials(media, edition)
    # Reconstitute only the three missing members. Reuse the pinned runtime in
    # memory rather than archiving or unpacking a second copy of the kit.
    pins = intake.profiles()[edition + "-amd64"]["members"]
    ops = intake.PROFILE.kit + ".zip"
    extras = {ops: _read(media / ops, 1 << 20)}
    main = {k: v for k, v in pins.items() if k not in ("START.html", "SHA256SUMS")}
    extras["START.html"] = intake.delivery.render(edition, "amd64", main, release=RELEASE)
    extras["SHA256SUMS"] = intake.delivery.shared._sums({k: v for k, v in pins.items() if k != "SHA256SUMS"})
    _require(not files.keys() & (extras.keys() | {NAME}), ERROR)
    files.update(extras)
    _require(len(pins) == 6 and original.move.hashes({k: files[k] for k in pins}) == pins, ERROR)
    files[NAME] = app
    files["boot_candidate.py"] = candidate(files["boot_candidate.py"], edition)
    return files
