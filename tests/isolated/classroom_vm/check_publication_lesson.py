"""Verify the first HTTPS lesson on both handouts of a reviewed release in a fresh offline Ubuntu VM.

Use the same --media, --node (or --base and optional --release-base), --output,
and --verify options as check_publication_install. Never contact a live class.
"""
from hashlib import sha256
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE), str(HERE.parents[2])]
import check_field_trial as field
from scripts.qa_files import _read, _require

base = field._private_module("check_publication_install")
installer_guest = base.guest
installer_expected = base.expected
install_transport = base.transport
PIN = "89051852b0418641279b6f15b2ec176bf5877f0372f497a3754a94f10f7d38f1"
ERROR = "Review the pinned course client, delivery and first-lesson results."


def change(code, old, new):
    _require(code.count(old) == 1, ERROR)
    return code.replace(old, new)


def driver(*, release=base.kit.RELEASE):
    """Reuse the HTTPS protocol, without the older release's systemd and reboot-specific setup."""
    raw = _read(HERE / "boot_lesson.py", 32768)
    _require(sha256(raw).hexdigest() == PIN, ERROR)
    profile = base.resolve(release)
    manifests = {ed: profile.manifests[ed] for ed in ("standard", "google")}
    original = raw.decode()
    code = original[:original.index("def guard()")] + original[original.index("class Client:"):original.index("def trial(")]
    code = change(code, 'ROOT = HOME / "server-standard"', '''EDITION = sys.argv[1]
MANIFEST = ''' + repr(manifests) + '''[EDITION]
ROOT = HOME / ("server-" + EDITION)''')
    code = change(code, 'HOME / "standard.pem"', 'HOME / (EDITION + ".pem")')
    code = change(code, '    from autograde.instructor_identity import InstructorIdentityStore\n', '')
    # Exercise only the installer-created administrator. No direct writes to any account store.
    code = code[:code.index("    password = secrets.token_urlsafe(24)")] + (
        '    password = sys.stdin.buffer.read(128).decode("ascii")\n    assert len(password) == 40\n'
    ) + code[code.index("    instructor = Client()"):]
    code = change(code, 'username="bootteacher"', 'username="owner"')
    code = change(code, '가상 서버 재부팅 검증용 합성 수업', '첫 수업 검증용 합성 수업')
    lesson = _read(HERE / "publication_lesson.py", 32768).decode()
    if release in (base.COURSE, base.BOARD):
        code += _read(HERE / "publication_overview.py", 4096).decode()
        for statement, accepted, attempts in (
                ("assignment = publish(instructor, base, course)", 0, 0),
                ("api = connect(portal, course, assignment)", 1, 0),
                ("verify(portal, api, course, assignment, [first])", 1, 1),
                ("verify(portal, api, course, assignment, [second, first])", 1, 2)):
            sample = f"progress(instructor, base, assignment, {accepted}, {int(attempts > 0)})"
            check = f"snapshots.append({sample})" if accepted else f"snapshots = [{sample}]"
            if release == base.BOARD:
                item = f"watch(instructor, base, assignment, {accepted}, {attempts})"
                check += "\n    " + (f"board.append({item})" if accepted else f"board = [{item}]")
            lesson = change(lesson, statement, statement + "\n    " + check)
        lesson = change(lesson, "return dict(admin_mfa=True,", "return dict(overview=snapshots, admin_mfa=True,")
    if release == base.BOARD:
        code += _read(HERE / "publication_board.py", 4096).decode()
        lesson = change(lesson, 'instructor.request("/instructor/logout", status=303, form=dict(csrf=field(instructor.request(base))))',
                        "logout_and_verify(instructor, base)")
        lesson = change(lesson, "return dict(overview=snapshots,",
                        "return dict(board=board, scoped_board=True, board_logout_revoked=True, overview=snapshots,")
    code += lesson
    compile(code, "<string>", "exec", dont_inherit=True)
    return code


def guest(*, release=base.kit.RELEASE):
    code = installer_guest(release=release).decode()
    code = change(code, '    assert b\'"account_created": true\' in captured',
                  '    assert b\'"account_created": true\' in captured\n    return password')
    code = change(code, '    admin([*command,', '    password = admin([*command,')
    code = change(code, '            assert status["internal"] == status["https"] == ROUTES',
                  '''            assert status["internal"] == status["https"] == ROUTES
            job = subprocess.run([py, "-IB", "-c", ''' + repr(driver(release=release)) + ''', edition],
                                 input=password, capture_output=True, timeout=850)
            if job.returncode:
                import re
                for entry in job.stderr.decode(errors="replace").splitlines():
                    if re.fullmatch(r"LESSON [A-Za-z]+ (none|HTTP [0-9]{3}) [0-9,]+", entry):
                        print(entry, flush=True)
                raise RuntimeError("First lesson failed")
            lesson = json.loads(job.stdout)
            print("AG-LESSON", edition, flush=True)''')
    code = change(code, "grade_tested=False", "grade_tested=True, lesson=lesson")
    if release in (base.COURSE, base.BOARD):
        probe = _read(HERE / "publication_rehearsal.py", 4096).decode()
        code = change(code, "def check(edition):", probe + "\n\ndef check(edition):")
        code = change(code, '    print("AG-VERIFIED", edition, flush=True)', '''    recovery = rehearse(HOME, edition, command, options, py, root, run, digest)
    assert not control("status")["running"] and not list(temp.glob(".rehearse-*"))
    print("AG-REHEARSAL", edition, flush=True)
    print("AG-VERIFIED", edition, flush=True)''')
        code = change(code, "lesson=lesson)", "lesson=lesson, rehearsal=recovery)")
    compile(code, "offline_install_guest.py", "exec", dont_inherit=True)
    return code.encode()


def expected(pins, installer, runtime, *, release=base.kit.RELEASE):
    result = installer_expected(pins, installer, runtime, release=release)
    for row in result["editions"].values():
        row.update(grade_tested=True, lesson=dict(
            admin_mfa=True, ready_students=[0, 1], accepted_without_submission=True, starter_verified=True,
            official_counts=[0, 1, 1], published_scores=[100, 60], previous_best=100, distinct_sources=True,
            portal_and_api_agree=True, latest_csv=60, best_csv=100, api_revoked=True,
            student_logged_out=True, instructor_logged_out=True))
        if release in (base.COURSE, base.BOARD):
            row["lesson"]["overview"] = [[0, 0], [1, 0], [1, 1], [1, 1]]
            row["rehearsal"] = dict(archive_verified=True, wrong_pin_rejected=True, restored=False,
                                    offline_checks_passed=True, identity_compared=True,
                                    counts=dict(receipts=2, results=2, published=2))
        if release == base.BOARD:
            row["lesson"].update(scoped_board=True, board_logout_revoked=True,
                                 board=[dict(enrolled=1, accepted=a, submitted=s, resubmitted=r,
                                             published=s, waiting=0, errors=0)
                                        for a, s, r in ((0, 0, 0), (1, 0, 0), (1, 1, 0), (1, 1, 1))])
    return result


def transport(media, *, release=base.kit.RELEASE):
    channel = install_transport(media, release=release)
    check = channel.transcript

    def receipt(lines, files, report):
        check(lines, files, report)
        middle = ("AG-REHEARSAL",) if release in (base.COURSE, base.BOARD) else ()
        markers = ("AG-ADMIN", "AG-LESSON", *middle, "AG-VERIFIED")
        _require([s for s in lines if s.startswith(markers)]
                 == [f"{stage} {ed}" for ed in ("standard", "google") for stage in markers], ERROR)

    channel.transcript = receipt
    return channel


# Use a private instance so older evidence remains independently verifiable.
base.guest, base.expected, base.transport = guest, expected, transport

if __name__ == "__main__":
    base.main()
