"""One IDE action can involve several independent access checks."""
from test_course_portal import claim, connect, portal, request


def test_ide_writes_one_activity_timestamp_per_request_and_none_for_catalog(portal, tmp_path):
    web, api, services, _, store = portal
    _, tokens = connect(api, claim(web, "come3105"))
    state = services["come3105"].state
    with state._write() as db:
        db.execute("CREATE TABLE activity_writes (seen_at TEXT)")
        db.execute("""
            CREATE TRIGGER count_activity_writes AFTER UPDATE OF last_seen_at ON platform_sessions
            BEGIN INSERT INTO activity_writes VALUES (NEW.last_seen_at); END
        """)

    def writes():
        with state._connection() as db:
            return db.execute("SELECT COUNT(*) FROM activity_writes").fetchone()[0]

    token = tokens["access_token"]
    assert request(api, "/v1/accepted-assignments/catalog", token=token)[0] == 200
    assert writes() == 0
    assert request(api, "/v1/accepted-assignments", token=token)[0] == 200
    assert writes() == 1
    route = "/v1/assignments/asn_come3105"
    assert request(api, route + "/starter", token=token)[0] == 200
    assert writes() == 2
    submission = tmp_path / "submission"
    submission.mkdir()
    (submission / "answer.txt").write_text("example")
    bundle = store.create_from_directory(submission, kind="submission")
    assert request(api, route + "/submissions", method="POST", token=token, raw=bundle.path.read_bytes())[0] == 202
    assert writes() == 3
