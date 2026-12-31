"""Reconcile R10.49.41 faculty, field, institution and exercise files using actual runs.

Run from a trusted source tree against the separately delivered local artifacts.
Does not start services, extract archives, sign them or make an operating decision.
"""
from __future__ import annotations

from argparse import ArgumentParser
from hashlib import file_digest, sha256
from io import BytesIO
import json
from pathlib import Path
import sys
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "src"), str(Path(__file__).resolve().parent)]
import check_transfer_media
from scripts import build_draft_room as room, build_publication_room as issued
from scripts import build_faculty_brief, build_teaching_demo as demo
from scripts import field_briefing, pack_python_classroom as setup
from scripts.classroom_draft_policy import DRAFT
from scripts.score_workshop.samples import DEFAULTS

INPUTS = ROOT / "scripts/distribution_inputs"
CURRENT = tuple(INPUTS / "classroom-4941" / n for n in ("trial41", "repeat41"))
PRIOR = tuple(INPUTS / "classroom-4940" / n for n in ("trial40", "repeat40"))
FACULTY = "Autograde-Python-Faculty-" + room.VERSION
TRUSTED_SETUP = "1eabfec5b0dde08b0589fb272d1966b3d3a64e8707af240d6837fe09616b71ac"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    require(path.is_file() and not path.is_symlink(), "Missing or linked file: " + path.name)
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def actual_measures(records):
    """Don't count replays as submissions or mix the standard brief and both editions."""
    require(len(records) == 4, "Two complete runs per edition required")
    order, trials = [], []
    for record in records:
        edition, arch, workers = field_briefing.identity(record, target=41)
        require((arch, workers) == ("aarch64", 4), "Incompatible trial hardware or worker count")
        run, = record["runs"]
        m = run["web_capacity"]
        order.append((edition, record["started_utc"]))
        trials.append(dict(edition=edition, trial=1 + len(trials) // 2, started_utc=record["started_utc"],
                           server_sha256=record["kit_sha256"], all_checks=len(run["checks"]),
                           web_retries=m["retries"], phases=run["phases"],
                           **{w: {"receipt": m[w+"_receipt_seconds"], "visible": m[w+"_visible_seconds"]}
                              for w in ("first", "final")}))
    require([edition for edition, _ in order] == ["standard", "google"] * 2
            and all(b[1] > a[1] for a, b in zip(order, order[1:])), "Unexpected or repeated run order")

    def group(chosen):
        ms = [record["runs"][0]["web_capacity"] for record in chosen]
        totals = {key: sum(m[key] for m in ms) for key in
                  ("submissions", "portal_results", "replays", "improved", "regressed",
                   "previous_verified", "verified_logouts", "practice_downloads", "verified_exports")}
        for key in ("receipt", "visible"):
            totals["longest_" + key] = max(m[wave + "_" + key + "_seconds"]["max"]
                                          for wave in ("first", "final") for m in ms)
        totals["over_30_seconds"] = totals["longest_visible"] > 30
        return totals

    return dict(trials=trials, all_editions=group(records), faculty_standard_only=group(records[::2]))


def exercise_digests(files):
    # Reconstruct the exact public HTML and ZIP bytes the embedded exercise chooser offers.
    payload = json.loads(files["workshop.html"].split(
        b'<script id="workshopData" type="application/json">', 1)[1].split(b"</script>", 1)[0])
    from base64 import b64decode
    fields = {}
    for row in payload["rows"]:
        key = row["kind"] + "-" + str(row["value"])
        require(key not in fields, "Repeated exercise")
        fields[key] = {kind: sha256(b64decode(row[kind], validate=True)).hexdigest()
                       for kind in ("instructor", "starter")}
        public = payload["before"] + row["studentJson"] + payload["tail"] + payload["footer"]
        fields[key]["practice"] = sha256(public.encode()).hexdigest()
    return fields


def check_exercises(folder, files):
    path = ROOT / "docs/operations/evidence/python-course-progression"
    verified = json.loads((path / "check.json").read_bytes())
    classes = json.loads((path / "classrooms.json").read_bytes())["assignments"]
    fields = exercise_digests(files)
    require(verified["check"] == "PASSED" and verified["sha256"] == sha256(files["workshop.html"]).hexdigest()
            and len(fields) == 22 and verified["variants"] == fields, "Wrong teaching workshop")
    student = folder / "student"
    expected = set()
    for i, (kind, value) in enumerate(DEFAULTS.items(), 1):
        key = f"{kind}-{value}"
        prefix = f"{i:02d}-{key}-"
        expected.update(prefix + k + ".zip" for k in ("starter", "practice"))
        teacher = folder / "instructor" / (prefix + "instructor.zip")
        require(fields[key]["instructor"] == digest(teacher) == classes[key]["instructor_sha256"]
                and classes[key]["submissions"] == [60, 100] and classes[key]["previous_best"] == 60,
                "Instructor example does not match classroom")
        require(fields[key]["starter"] == digest(student / (prefix + "starter.zip")), "Starter mismatch")
        with ZipFile(student / (prefix + "practice.zip")) as archive:
            require(archive.namelist() == ["Autograde-Python-Lab.html"], "Unexpected student ZIP layout")
            with archive.open(archive.namelist()[0]) as stream:
                require(file_digest(stream, "sha256").hexdigest() == fields[key]["practice"]
                        == classes[key]["student_html_sha256"], "Public lesson mismatch")
    require(not student.is_symlink() and {p.name for p in student.iterdir()} == expected
            and all(p.is_file() and not p.is_symlink() for p in student.iterdir()), "Unexpected student files")
    return dict(variants=len(fields), downloads=3 * len(fields), official_classroom_defaults=len(classes))


def check(*, root, faculty, brief, field, field_pin):
    records = room.load_measurements(CURRENT)
    report = actual_measures(records)
    media = field / (room.NAME + ".zip")
    components = {}
    members = check_transfer_media.check(media, field_pin, release=room.RELEASE, components=components)
    # Verify the two operator pages, including the correct checksum in the direct launch command.
    require((field / "START.html").read_bytes() == issued.operator_page(release=room.RELEASE, direct_hash=field_pin),
            "Direct commands do not match archive")
    summary = room.measurement_page(CURRENT, PRIOR)
    require((field / "RESULTS.html").read_bytes() == summary and
            members[room.NAME + "/RESULTS.html"] == sha256(summary).hexdigest(), "Field report mismatch")
    require(members[room.NAME + "/START.html"] == sha256(
        issued.operator_page(release=room.RELEASE)).hexdigest(), "Extracted launcher mismatch")
    files = demo.materials(root, records=CURRENT, baseline=PRIOR, target=41)
    require(files["results.html"] == demo.faculty_results(summary), "Faculty and field measurements differ")
    faculty_zip = faculty / (demo.NAME + ".zip")
    with ZipFile(faculty_zip) as archive:
        require(sorted(archive.namelist()) == sorted(demo.NAME + "/" + name for name in files),
                "Unexpected teaching files")
        for name, raw in files.items():
            require(archive.read(demo.NAME + "/" + name) == raw == (faculty / demo.NAME / name).read_bytes(),
                    "Faculty ZIP content mismatch: " + name)
    require((brief / (FACULTY + ".html")).read_bytes() == build_faculty_brief.handout(CURRENT, target=41).encode(),
            "Wrong instructor handout data")
    deployed = root / (setup.NAME + ".zip")
    require(digest(deployed) == TRUSTED_SETUP, "Unreviewed setup kit")
    with ZipFile(deployed) as install:
        for edition, pin in DRAFT.items():
            member, = [n for n in install.namelist() if n.endswith("/server/" + edition + ".tar.gz")]
            require(all(c["server/" + edition + ".tar.gz"] == pin for c in components.values())
                    and sha256(install.read(member)).hexdigest() == pin, "Trial and installation differ")
    return dict(version=room.VERSION, production_approved=False,
                scope="Ubuntu ARM64 synthetic web trials, two independent boots. Not school LAN, seats, IDE or external OAuth.",
                setup_sha256=TRUSTED_SETUP, field_sha256=field_pin, faculty_sha256=digest(faculty_zip),
                exercises=check_exercises(root / "Autograde-Python-Score-Exercises-1.0", files), **report)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=ROOT.parent / "output")
    parser.add_argument("--field", type=Path)
    parser.add_argument("--faculty", type=Path)
    parser.add_argument("--brief", type=Path)
    parser.add_argument("--field-pin", required=True)
    options = parser.parse_args()
    for key, name in (("faculty", FACULTY), ("brief", "pdf"), ("field", room.NAME)):
        if getattr(options, key) is None:
            setattr(options, key, options.root / name)
    print(json.dumps(check(**vars(options)), indent=2, ensure_ascii=False))
