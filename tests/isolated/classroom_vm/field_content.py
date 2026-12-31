"""Private Git lesson releases on the two installed, synthetic classroom guests."""
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json

SOURCE = ("week01/main.py", b"print(1)\n", b"print(2)\n")
NOTES = ("week01/lecture.md", "# 합성 강의자료\n".encode())
HEADER = "X-Autograde-Manifest-SHA256"
BASE = "/v1/content/"


def _action(lesson, teacher, course, row, action):
    path = f"/courses/{course}/instructor/content/" + row["collection_id"]
    page = teacher.request(path)
    form = dict(csrf=lesson.field(page), revision=row["revision"], confirm="yes")
    if action == "publish":
        form["idempotency_key"] = lesson.field(page, "idempotency_key")
    assert teacher.request(path + "/" + action, form=form, status=303) == path


def _read(client, rid, path, data):
    base = BASE + "releases/" + rid
    manifest = client.request(base + "/manifest")
    assert manifest["release_id"] == rid and "student_ids" not in manifest
    item, = manifest["files"]
    assert item["path"] == path and item["sha256"] == sha256(data).hexdigest()
    client.headers[HEADER] = manifest["manifest_sha256"]
    try:
        assert client.request(base + "/objects/" + item["sha256"]) == data
    finally:
        del client.headers[HEADER]
    pins = {key: manifest[key] for key in ("manifest_sha256", "generation", "policy_revision")}
    pins["expected_manifest_id"] = manifest["manifest_id"]
    result = client.request(base + "/verify", payload=pins)
    assert result["verified"] is True and result["manifest_id"] == manifest["manifest_id"]
    return manifest


def _history(service, teacher, course, cid, target, spec):
    path, *versions = spec
    page = teacher.request(f"/courses/{course}/instructor/content/{cid}")
    repo = service.git_repository_path(course)
    history = []
    for number, (release, data) in enumerate(zip(reversed(service.history(course, cid)), versions, strict=True), 1):
        rid, commit = release["release_id"], release["git_commit"]
        assert release["generation"] == number and release["student_ids"] == [target]
        assert commit.encode() in page
        assert service._git(repo, "rev-parse", "--verify", "refs/releases/" + rid).strip().decode() == commit
        if history:
            assert service._git(repo, "rev-parse", commit + "^").strip().decode() == history[-1][1]
        assert service._git(repo, "show", commit + ":content/" + path) == data
        index = service._git(repo, "show", commit + ":index.json")
        assert sha256(index).hexdigest() == release["tree_sha256"]
        assert json.loads(index) == {key: release[key] for key in
                                     ("collection_id", "title", "instructions", "change_note", "files")}
        history.append([rid, commit])
    return history


def exercise(lesson, teacher, course, portals, saved, before):
    from autograde.content_store import ContentService
    from autograde.platform_state import PlatformStateStore

    state = PlatformStateStore(lesson.DATA / "state.sqlite3", initialize=False)
    service = ContentService(state, lesson.DATA / "content")
    target = state.get_student_by_key(lesson.STUDENT).id
    assignment = json.loads(lesson.HANDOVER.read_bytes())["assignment"]
    with ExitStack() as stack:
        def connect(key):
            api = lesson.connect(portals[key][0], course, assignment)
            stack.callback(api.request, "/v1/sessions/current", method="DELETE", status=204)
            return api

        owner, other = connect(lesson.STUDENT), connect("990002")
        if before:
            ids = []
            for title, spec in (("과제 예제", SOURCE), ("회수용 강의자료", NOTES)):
                path, *versions = spec
                row = service.create(course, title=title, student_ids=[target], actor="transferteacher",
                                     opens_at=datetime.now(timezone.utc) - timedelta(hours=1))
                cid = row["collection_id"]
                ids.append(cid)
                for data in versions:
                    draft = service.upload(course, cid, path=path, data=data, revision=row["revision"],
                                           actor="transferteacher")
                    _action(lesson, teacher, course, draft, "publish")
                    row = service.get(course, cid)
                    _read(owner, row["current_release_id"], path, data)
            _action(lesson, teacher, course, row, "withdraw")
        else:
            ids = saved["content"]["ids"]
        active, withdrawn = ids
        old, current = _history(service, teacher, course, active, target, SOURCE)
        removed, = _history(service, teacher, course, withdrawn, target, NOTES)
        record = dict(ids=ids, refs=[old, current, removed])
        if before:
            assert len(json.dumps(record).encode()) <= 650
            saved["content"] = record
        else:
            assert saved["content"] == record
        assert service.get(course, withdrawn)["status"] == "withdrawn"
        entry, = owner.request(BASE + "collections")["collections"]
        assert entry["release_id"] == current[0]
        manifest = _read(owner, current[0], SOURCE[0], SOURCE[-1])
        assert entry["manifest_sha256"] == manifest["manifest_sha256"]
        assert other.request(BASE + "collections")["collections"] == []
        for ref, status, data in ((old, 409, SOURCE[1]), (current, 200, SOURCE[-1]), (removed, 403, NOTES[1])):
            base = BASE + "releases/" + ref[0]
            for client, code in ((owner, status), (other, 404)):
                if code == 200:
                    continue
                client.request(base + "/manifest", status=code)
                client.headers[HEADER] = manifest["manifest_sha256"]
                try:
                    client.request(base + "/objects/" + sha256(data).hexdigest(), status=code)
                finally:
                    del client.headers[HEADER]
    return True
