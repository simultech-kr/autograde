"""Guest-only first-lesson probe. The host prepends the pinned HTTPS client and lesson helpers."""
import csv
from io import StringIO
from urllib.parse import parse_qs, urlsplit


def overview(instructor, base, *texts):
    html = instructor.request(base).decode()
    panel = html.split('data-testid="course-start">', 1)[1].split('</section>', 1)[0]
    assert all(text in panel for text in texts) and STUDENT not in panel


def semester(instructor, base, policy):
    root = base + "/semester-results"
    page = instructor.request(root + "?policy=" + policy).decode()
    links = []
    for href in re.findall(r'href="([^"]+)"', page):
        url = unescape(href)
        path = urlsplit(url)
        query = parse_qs(path.query)
        if path.path == root + "/grades.csv" and query.get("scope") == ["all"]:
            assert url.startswith(root + "/grades.csv?") and query["policy"] == [policy] and query["snapshot"]
            links.append(url)
    link, = links
    raw = instructor.request(link)
    header, row = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    assert len(row) == len(header) == 4 and header[:2] == ["학번", "이름"] and header[2] and header[3] == "총점"
    assert row[0] == STUDENT and float(row[2]) == float(row[3])
    return float(row[2])


def run_lesson():
    # Same dedicated fixture as the installer. A normal workstation must never run these requests.
    assert __debug__ and sys.flags.isolated and sys.dont_write_bytecode and EDITION in ("standard", "google")
    assert sys.platform == "linux" and os.getuid() == os.geteuid() == 1000 and os.uname().machine == "aarch64"
    assert Path.home() == Path.cwd() == HOME and Path(sys.prefix) == ROOT / ".venv"
    assert Path("/dev/vdb").is_block_device() and Path("/dev/vdc").is_block_device()
    assert set(os.listdir("/sys/class/net")) == {"lo"} and DATA.resolve(strict=True) == DATA
    state = json.loads((ROOT / "installation.json").read_bytes())
    assert state["release_id"] == "classroom-" + MANIFEST[:16] and state["status"] == "installed"
    assert sha256(json.dumps(state["source_manifest"], sort_keys=True).encode()).hexdigest() == MANIFEST
    config = json.loads((ROOT / "deployment.json").read_bytes())
    assert config["web_url"] == "https://127.0.0.1:20010" and config["api_url"] == "https://127.0.0.1:20000"
    assert config["runner_image"] == IMAGE and config["install_dir"] == str(ROOT)

    instructor, base, course = teacher()
    overview(instructor, base, "등록 0명", "이용 가능 0명", "진행 중 0개")
    pin = secrets.token_hex(12)
    enroll(instructor, base, course, pin)
    overview(instructor, base, "등록 1명", "이용 가능 1명", "진행 중 0개")
    assignment = publish(instructor, base, course)
    portal = Client()
    auth = portal.student("login", csrf=portal.student("bootstrap")["csrf"], student_key=STUDENT, password=pin)
    assert auth["student"] == {"student_key": STUDENT, "verified": True}
    api = connect(portal, course, assignment)
    overview(instructor, base, "진행 중 1개", "접수 0건", "다음 할 일 · 공식 제출")
    # Deliberately regress on the second answer so latest and best cannot coincide.
    first = submit(api, assignment, "after")
    verify(portal, api, course, assignment, [first])
    overview(instructor, base, "진행 중 1개", "접수 1건", "최근 제출 결과 확인")
    second = submit(api, assignment, "before")
    assert first[0] != second[0] and first[2] != second[2] and (first[1], second[1]) == (100, 60)
    verify(portal, api, course, assignment, [second, first])
    overview(instructor, base, "진행 중 1개", "접수 1건", "최근 제출 결과 확인")
    latest = semester(instructor, base, "latest")
    best = semester(instructor, base, "best")
    assert (latest, best) == (second[1], first[1])

    api.request("/v1/sessions/current", method="DELETE", status=204)
    api.request("/v1/accepted-assignments", status=401)
    signed_out = portal.student("logout", csrf=auth["csrf"])
    assert signed_out["student"] is None and portal.student("bootstrap")["student"] is None
    instructor.request("/instructor/logout", status=303, form=dict(csrf=field(instructor.request(base))))
    return dict(admin_mfa=True, ready_students=[0, 1], accepted_without_submission=True, starter_verified=True,
                official_counts=[0, 1, 1], published_scores=[first[1], second[1]], previous_best=first[1],
                distinct_sources=True, portal_and_api_agree=True, latest_csv=int(latest), best_csv=int(best),
                api_revoked=True, student_logged_out=True, instructor_logged_out=True)


try:
    print(json.dumps(run_lesson(), sort_keys=True))
except Exception as exc:
    # Only line numbers, exception type and numeric HTTP status may leave the guest.
    tb, lines = exc.__traceback__, []
    while tb:
        if tb.tb_frame.f_code.co_filename == "<string>":
            lines.append(str(tb.tb_lineno))
        tb = tb.tb_next
    status = str(exc) if re.fullmatch(r"HTTP [0-9]{3}", str(exc)) else "none"
    print("LESSON", type(exc).__name__, status, ",".join(lines), file=sys.stderr)
    sys.exit(1)
