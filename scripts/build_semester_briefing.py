"""Stage a professor-only, offline introduction using reviewed synthetic material only."""
import argparse
from base64 import b64encode
from hashlib import sha256
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from zipfile import ZIP_STORED, ZipFile, ZipInfo


PREVIEW = "Autograde-Python-Faculty.html"
STUDENT = "Autograde-Python-02-signal.zip"
START = "시연-시작.html"
BUNDLE = "Autograde-Python-Professor-R10.21.zip"
SEMESTER_BUNDLE = "Autograde-Python-Professor-R10.22.zip"
FILES = {
    PREVIEW: "c5d00b1f00c54f112f2ef037ffe7eaf64229ca60c96f39f28395f28529a329e4",
    STUDENT: "ace0abe76e1c6bff21fc8bf2a4ced42581721f9e0aa673d145e4bc9a4717b42e",
    "overview.png": "8fb34c4b3409fab37cc9f03badf91fecfd5389ed5e24dfec295286da17841977",
    "schedule.png": "bab7ca5f7e50ffc830c2466da3e044ddaa7c2330aab5c16917fc614ccfd1185b",
    "score-3.png": "db134720f79324805cba4b79213f45bb25239db2cb1acf8d436e9a63fd27de89",
}
SEMESTER_FILES = {
    **FILES,
    "schedule.png": "e0a6d2fc4134131f6c5fc189149175a5417c9119510ea1136c25725890762a8a",
    "overview.png": "545a1ccb208caed62758754e85cf40bbd998711cf0210e3e6295efc43fb134a7",
    "validation-complete.png": "772850e2bc5c1e6c4cbe696c0007f765bfec34c778d0d9e347e4bb48a43cb196",
}


def verified(path, *, semester=False):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 24 << 20:
        raise ValueError("Expected a reviewed regular file")
    data = path.read_bytes()
    pins = SEMESTER_FILES if semester else FILES
    if sha256(data).hexdigest() != pins.get(path.name):
        raise ValueError(f"Unreviewed input: {path.name}")
    return data


def render(server, ide, *, semester=False):
    html = Path(__file__).with_name("semester_briefing.html").read_text(encoding="utf-8")
    plan = "semester_briefing_validation.html" if semester else "semester_briefing_schedule.html"
    html = html.replace("@PLAN@\n", Path(__file__).with_name(plan).read_text(encoding="utf-8"))
    html = html.replace("@RELEASE@", "R10.22" if semester else "R10.21")
    layout = Path(__file__).with_name("semester_briefing_validation.css")
    html = html.replace("@PLAN_STYLE@", layout.read_text(encoding="utf-8") if semester else "")
    style, = re.findall(r"<style>(.*?)</style>", html, flags=re.S)
    values = {"STYLE": sha256(style.encode()).digest(),
              "SCHEDULE": verified(server / "schedule.png", semester=semester),
              "OVERVIEW": verified(server / "overview.png", semester=semester),
              "SCORE": verified(ide / "score-3.png", semester=semester)}
    if semester:
        values["VALIDATED"] = verified(server / "validation-complete.png", semester=True)
    for name, data in values.items():
        token = f"@{name}@"
        if html.count(token) != 1:
            raise ValueError(f"Missing or repeated placeholder: {name}")
        html = html.replace(token, b64encode(data).decode("ascii"))
    return html.encode()


def build(delivery, server, ide, output, *, semester=False):
    if output.exists() or output.is_symlink():
        raise ValueError("Choose a new output folder")
    bundle = SEMESTER_BUNDLE if semester else BUNDLE
    entries = {START: render(server, ide, semester=semester),
               PREVIEW: verified(delivery / "instructor" / PREVIEW, semester=semester),
               STUDENT: verified(delivery / "student" / STUDENT, semester=semester)}
    with TemporaryDirectory(dir=output.parent) as directory:
        staging = Path(directory) / "briefing"
        staging.mkdir(mode=0o700)
        with ZipFile(staging / bundle, "x", compression=ZIP_STORED) as archive:
            for name, data in entries.items():
                (staging / name).write_bytes(data)
                member = ZipInfo(name, (2026, 12, 16, 0, 0, 0))
                member.create_system = 3
                member.external_attr = 0o100600 << 16
                archive.writestr(member, data)
        checksum = sha256((staging / bundle).read_bytes()).hexdigest()
        (staging / "SHA256SUMS").write_bytes(f"{checksum}  {bundle}\n".encode())
        staging.rename(output)
    return checksum


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("--semester", action="store_true", help="Include R10.22 private validation and release screens")
    for key in ("delivery", "server", "ide", "output"):
        parser.add_argument("--" + key, type=Path, required=True)
    try:
        options = parser.parse_args()
        print(build(**vars(options)), SEMESTER_BUNDLE if options.semester else BUNDLE)
    except (ValueError, OSError) as exc:
        parser.exit(1, f"{exc}\n")
