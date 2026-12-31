"""In-memory semester exports for the offline before/after restoration checks."""
import csv
import gzip
from hashlib import sha256
from io import BytesIO, StringIO
import json
import stat
import tarfile
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo


def _component(key):
    # The fixture uses only ASCII identifiers that need no spelling changes.
    return key + "-" + sha256(key.encode()).hexdigest()[:12]


def _bundle_digest(code):
    """A receipt covers the original tar.gz, not the exported main.py alone."""
    file = dict(path="main.py", size=len(code), sha256="sha256:" + sha256(code).hexdigest(), executable=False)
    doc = dict(schema="autograde.bundle.v1", kind="submission", directories=[], files=[file],
               totals=dict(file_count=1, expanded_bytes=len(code)))
    manifest = (json.dumps(doc, sort_keys=True, separators=(",", ":")) + "\n").encode()
    stream = BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=stream, mtime=0, compresslevel=9) as compressed:
        with tarfile.open(fileobj=compressed, mode="w", format=tarfile.PAX_FORMAT) as archive:
            for name, data in (("main.py", code), ("AUTOGRADE-BUNDLE.json", manifest)):
                member = tarfile.TarInfo(name)
                member.size = len(data)
                archive.addfile(member, BytesIO(data))
    return "sha256:" + sha256(stream.getvalue()).hexdigest()


def _entry(name):
    info = ZipInfo(name)
    info.create_system = 3
    info.external_attr = ((stat.S_IFDIR | 0o755) if name.endswith("/") else (stat.S_IFREG | 0o644)) << 16
    info.compress_type = ZIP_DEFLATED
    return info


def _attempt(key, version, changed):
    suffix = "-edited" if changed and version == 2 else ""
    return dict(submission_id=f"submission-{key}-{version}{suffix}",
                received_at=f"2026-10-10T00:0{version}:00.000000Z",
                state="published", status="결과 공개", has_receipt=True)


def sample(policy="latest", phase="before", fault=None, count=40) -> bytes:
    """Return a synthetic ZIP. Only the export timestamp changes on a normal second read."""
    if policy not in ("latest", "best") or phase not in ("before", "after"):
        raise ValueError("Choose latest/best and before/after")
    if fault not in (None, "course", "changed", "corrupt") or type(count) is not int or not 1 <= count <= 2000:
        raise ValueError("Invalid sample fault or size")

    assignment = dict(assignment_key="python01", title="Python 실습", assignment_id="assignment-python01",
                      release_id="release-01", max_score=100)
    students, directories, inventory, sources = [], [], [], []
    output = StringIO(newline="")
    writer = csv.writer(output)
    writer.writerow(["학번", "이름", assignment["title"], "총점"])
    for index in range(count):
        key, name = str(998000 + index), f"모의 학생 {index + 1}"
        version = 1 if policy == "best" and index % 2 else 2
        score = 60 if version == 2 and index % 2 else 100
        base = "students/" + _component(key)
        folder = base + "/" + _component(assignment["assignment_key"]) + f"-v{version}"
        directories.extend((base, folder))
        changed = index == 0 and fault == "changed"
        chosen = _attempt(key, version, changed)
        code = f"# example {index + 1} version {version}\nprint({score})\n".encode()
        if changed:
            code += b"# revised\n"
        cell = dict(assignment, **chosen, latest=_attempt(key, 2, changed), version=version,
                    receipt_id="receipt-" + chosen["submission_id"], score=score, needs_review=False,
                    directory=folder, source_digest=_bundle_digest(code))
        students.append(dict(student_key=key, name=name, active=True, total=score, total_max=100,
                             review_count=0, directory=base, cells=[cell]))
        writer.writerow([key, name, score, score])
        path = folder + "/main.py"
        inventory.append(dict(path=path, size=len(code), sha256="sha256:" + sha256(code).hexdigest()))
        # Recompute the ZIP CRC, but deliberately leave the file inventory untouched.
        sources.append((path, code.replace(b"100", b"101") if index == 0 and fault == "corrupt" else code))

    snapshot = sha256(json.dumps([policy, students], sort_keys=True, separators=(",", ":")).encode()).hexdigest()
    manifest = dict(course_key="py101-02" if fault == "course" else "py101-01", snapshot_id=snapshot,
                    as_of="2026-10-10T01:00:00.000000Z" if phase == "before" else "2026-10-10T02:00:00.000000Z",
                    policy=policy, assignments=[dict(assignment, rubric_version="v1")],
                    review_count=0, review_students=0, schema="autograde.semester-submissions.v1",
                    students=students, file_inventory=dict(schema="autograde.semester-files.v1", files=inventory))
    stream = BytesIO()
    with ZipFile(stream, "w") as target:
        target.writestr(_entry("manifest.json"), (json.dumps(manifest, ensure_ascii=False, separators=(",", ":")) + "\n").encode())
        target.writestr(_entry("grades.csv"), output.getvalue().encode("utf-8-sig"))
        for directory in directories:
            target.writestr(_entry(directory + "/"), b"")
        for name, code in sources:
            target.writestr(_entry(name), code)
    return stream.getvalue()
