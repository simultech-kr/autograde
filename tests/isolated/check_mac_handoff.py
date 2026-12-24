"""Offline Mac acceptance check for a pinned evaluation release. Never run a supplied verifier."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile

from playwright.sync_api import expect, sync_playwright


ROOT = Path(__file__).resolve().parents[2]
# Pinned outside the supplied media. Never derive these from the files under test.
LOCAL_TOOLS = runpy.run_path(str(ROOT / "scripts/check_semester_handoff.py"))["pins_for"]("R10.20")
BUILDS = {
    "R10.16": ("build_instructor_release_review.py", "5dc952cdfa34542ccdc8688f866dbc195765444a9deb6f4d4ef1c20eea69edcc"),
    "R10.18": ("build_semester_review.py", "2a14948bc9d93ab128424123c825e81a98f8cf5017066b64d4613b1043ac88dc"),
    "R10.19": ("build_semester_review.py", "2fb583f048c5f2083847b9dbd9df8c41cbe6a09170a331c8f084ceaf2a49161c"),
    "R10.20": ("build_semester_review.py", LOCAL_TOOLS["delivery.json"]),
}


def verified_inputs(folder, tmp, release):
    script, pin = BUILDS[release]
    builder = runpy.run_path(str(ROOT / "scripts" / script))
    options = {} if release == "R10.16" else {"release": release}
    roles = builder["_audiences"](release) if options else builder["AUDIENCES"]
    files = {name: (who, folder / who / name) for name, who in roles.items()}
    generated = builder["verifier_files"](files, **options)
    if release == "R10.20" and {name: sha256(data).hexdigest() for name, data in generated.items()} != LOCAL_TOOLS:
        raise ValueError("The offline verification tools do not match the reviewed R10.20 release")
    raw = generated["delivery.json"]
    if sha256(raw).hexdigest() != pin or json.loads(raw)["production_approved"] is not False:
        raise ValueError("Not the reviewed " + release + " evaluation release")
    for name, data in generated.items():
        builder["read_checked"](folder / "verification" / name, sha256(data).hexdigest(), len(data))
        # Run only our locally regenerated copy even if a file is swapped after comparison.
        (tmp / name).write_bytes(data)
    return raw, [(p, who) for who, p in files.values()]


def exercise(tmp, raw, cases, release):
    env = dict(HOME=str(tmp), PATH="/usr/bin:/bin", LC_ALL="C", SSH_ASKPASS_REQUIRE="never")

    def keygen(*args, data=None):
        return subprocess.run(["/usr/bin/ssh-keygen", *args], env=env, cwd=tmp, input=data,
                              capture_output=True, timeout=20, check=True).stdout

    keygen("-q", "-t", "ed25519", "-C", "disposable-offline-qa", "-N", "", "-f", "test")
    pin = keygen("-lf", "test.pub", "-E", "sha256").decode("ascii").split()[1]
    proof = keygen("-Y", "sign", "-n", "autograde-evaluation-v1@simultech-kr", "-f", "test", data=raw)
    (tmp / "test").unlink()
    (tmp / "test.sig").write_bytes(proof)
    expected = {r["name"]: r["sha256"] for r in json.loads(raw)["artifacts"]}
    teacher, student = (next(p for p, who in cases if who == role) for role in ("instructor", "student"))
    altered = tmp / student.name
    original = student.read_bytes()
    altered.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    reject = [(teacher, "student", "수령 대상이 다릅니다"),
              (student, "instructor", "수령 대상이 다릅니다"),
              (altered, "student", "파일 내용이 다릅니다")]
    if release != "R10.16":
        assert len(cases) == 15 and sum(who == "student" for _, who in cases) == 10
        assert sum(who == "instructor" for _, who in cases) == 4
        institution = next(p for p, who in cases if who == "institution")
        reject.extend([(institution, "student", "수령 대상이 다릅니다"),
                       (institution, "instructor", "수령 대상이 다릅니다"),
                       (student, "institution", "수령 대상이 다릅니다"),
                       (teacher, "institution", "수령 대상이 다릅니다")])
    uri = (tmp / "VERIFY.html").as_uri()
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        try:
            page = browser.new_page(locale="ko-KR", offline=True, service_workers="block")
            page.set_default_timeout(30000)
            errors, requests = [], []
            page.on("pageerror", lambda exc: errors.append(str(exc)))
            page.on("request", lambda req: requests.append(req.url))
            page.goto(uri)
            page.locator("#fingerprint").fill(pin)
            page.locator("#signature").set_input_files(tmp / "test.sig")
            for path, role, error in [*((p, who, None) for p, who in cases), *reject]:
                result = subprocess.run(
                    [sys.executable, "-ISB", "Autograde-Verify.pyz", "--artifact", path, "--audience", role,
                     "--signature", "test.sig", "--public-key", "test.pub", "--fingerprint", pin],
                    env=env, cwd=tmp, capture_output=True, timeout=60)
                assert result.returncode == int(bool(error)), (path.name, role)
                if not error:
                    assert release.encode("ascii") in result.stdout
                page.locator("#audience").select_option(role)
                page.locator("#artifact").set_input_files(path)
                expect(page.locator("#receipt")).to_be_hidden()
                expect(page.locator("#hash")).to_be_empty()
                page.locator("#verify").click()
                expect(page.locator("#result")).to_have_attribute(
                    "data-state", "failure" if error else "success", timeout=60000)
                if error:
                    expect(page.locator("#headline")).to_have_text(error)
                    expect(page.locator("#receipt")).to_be_hidden()
                else:
                    expect(page.locator("#checked")).to_contain_text(path.name)
                    expect(page.locator("#hash")).to_have_text(expected[path.name])
            assert not errors and requests == [uri]
            return dict(chrome=browser.version, cli=True, valid=len(cases), rejected=len(reject),
                        offline=True, production_approved=False, disposable_key=True, manifest_sha256=BUILDS[release][1])
        finally:
            browser.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--release", choices=BUILDS, default="R10.16")
    args = parser.parse_args()
    if not __debug__:
        parser.error("Do not disable assertions")
    with tempfile.TemporaryDirectory(prefix="ag-handoff-") as directory:
        temp = Path(directory).resolve()
        result = exercise(temp, *verified_inputs(args.folder.absolute(), temp, args.release), args.release)
    print(json.dumps(result, sort_keys=True))
