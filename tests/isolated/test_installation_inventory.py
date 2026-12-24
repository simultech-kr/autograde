"""Check pinned standalone installers on a disposable host."""
from contextlib import ExitStack
from hashlib import sha256
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

import pytest

ROOT = Path(__file__).resolve().parents[2]
R98 = "52c7f942840ec99a52ddd26fde82bc618a91c32fa8842ab4799bddcbec6c19fc"
R104 = "bcf704bf59d4403dbd4478fd38ea4d1ca5a557db9ac965cb21ca7e29b3e4e1b4"
R108 = "0b817534bff5c518949477f023ecf6ca88109e6e23fbdd98c49ccf7128785d44"
R1010 = "9921739bf5c122c980d89ecbe2c5a3d0e38c06368a0f0cc703f95a0bbc4464f4"
R1011 = "b0a1243eb175ec4c4946b9949a3a802105a6cb2c436f7fd1e1cd742325b8fea1"
R1022 = "23f6801483cf242c9c9b06d29d9c11912bea3129174ee2d6ca828fb84c4fec70"
R1023 = "f7edc8796c2a6e48c7d2157b5abbe3e0cd86b288dd45f557399a795d6a604c99"
R1032 = "7d2c12db8f0af030da37e2b9d77adc82e7ecd1b98a8f7051f7b25d20886106e5"
R1033 = "fc83b6f71e2f02a74695dba2d2e2e3472f7a5f31f279ad86402ad849d66f7fd6"
R1034 = "eb33d4385a05abd1831bcbed01c1a385857abedb263d504c2fdd2101d76227a9"
R1035 = "cef5def4adee5cd9b5d2c7044144f8666de25ab6f17fd2f0299919781a5f7493"
R1036 = "1a2da37fb68813e0bf3aca106abd97f89368747287b4a96f9c98094e83a0330e"
R1037 = "39c34287dd8ad88161106f0cde92162e1e6559a6078dffe1eab47c97629e8948"
R1038 = "0a1dbed2e923d268f9ef8adba9c71b2365a0b52f468279689aa6599c7bbdfd24"
R1039 = "bf0879a828adf9ece0623f41b50c0f17f3027dedf2e1368e0a622100e033ab3a"
R1040 = "de1d7cd37e43acb28ffb517458fa2f16b9617b2b275ad06172ce23340dad7e54"
R1041 = "b366d72ac9eeeec0a0398a2a471b9802202832b58af788bf35089c7497932844"
R1042 = "1d089cfe8f484e0608f8362d008e795b9a0929de846954757d7a1ca9943eb2f5"
R1047 = "40173da9e1d9fa5b4f6327c9431aeb7dff69e3a7f1911bb1321bad63f4b44b9d"
R1048 = "2aaa94aa7a026416c1c536a8cfa6365533830664dbe52ed04eb11571ec7ee895"
R10481 = "e7b921160a03e1a2ced11b39f750ae249bb72a4edf711aed16cf850988775d30"
GRADE_PINS = {
    R1047: ("c62814367e16d3d30500fa40f7f90abdaf9f3b458c4ca37679ea565ab32a0204",
            "10b5b4c58aa141866351297269fd052ce4e7cd2258438d728520a02e17cc3e2f"),
    R1048: ("7d520ee30984f75cd1078081cbef7fcf937f6d3a90fa1085c88ed91d3811e039",
            "9aa4d555ab1edd3c6d29592785ddd554aebe3c98740a1ac5361f064ea44c4431"),
    R10481: ("cd66b111eb592e7f0d7fe431841d0886ae05be31b42ae519b907bd8b85a724fa",
             "9aa4d555ab1edd3c6d29592785ddd554aebe3c98740a1ac5361f064ea44c4431"),
}
RELEASES = {R98: "R9.8", R104: "R10.4", R108: "R10.8", R1010: "R10.10", R1011: "R10.11",
            R1022: "R10.22", R1023: "R10.23", R1032: "R10.32", R1033: "R10.33", R1034: "R10.34",
            R1035: "R10.35", R1036: "R10.36", R1037: "R10.37", R1038: "R10.38", R1039: "R10.39",
            R1040: "R10.40", R1041: "R10.41", R1042: "R10.42", R1047: "R10.47", R1048: "R10.48",
            R10481: "R10.48.1"}
LAB = "release/Autograde-Python-Lab.zip"


def test_installation_inventory_reports_and_recovers_from_local_changes(request, isolated_image, tmp_path):
    digest = request.config.getoption("--candidate-sha256")
    if (not request.config.getoption("--rehearse-institution-install")
            or digest not in RELEASES or os.name != "posix"
            or sys.version_info[:2] != (3, 12)):
        pytest.skip("Requires a pinned installation rehearsal on a disposable Python 3.12 server")
    from classroom_https import LOOPBACK, _certificate
    from test_python_institution_install import _extract_release

    kit = Path(request.config.getoption("--candidate-archive"))
    env = dict(os.environ, NEXT_TELEMETRY_DISABLED="1", PIP_DISABLE_PIP_VERSION_CHECK="1")
    # Full-system CPU emulation slows Next.js and file hashing. Only extend the
    # test harness watchdogs, keeping the shipped installer's limits intact.
    emulated = env.pop("AUTOGRADE_QEMU_REHEARSAL", None) == "1"
    env.pop("PYTHONPATH", None)
    env.pop("VIRTUAL_ENV", None)
    with tempfile.TemporaryDirectory(prefix="autograde-inspect-", dir="/tmp") as tmp:
        stage = Path(tmp).resolve()
        root = stage / "school"
        app = stage / "Autograde-Inspect.pyz"
        src = _extract_release(kit, digest, stage / "reference")
        if digest in GRADE_PINS:
            manifest = src / ".autograde-source-manifest.json"
            wheel, = (src / "release").glob("*.whl")
            assert tuple(sha256(p.read_bytes()).hexdigest() for p in (manifest, wheel)) == GRADE_PINS[digest]
        _certificate(stage)
        env["SSL_CERT_FILE"] = str(stage / "ca.pem")
        # This test installs files but never starts a service or binds a port.
        web, api = 24081, 24080
        platform = "macos" if sys.platform == "darwin" else "ubuntu"
        values = json.loads((src / f"config/deployment/institution-{platform}.example.json").read_text())
        values.update(install_dir=str(root), tls_certificate=str(stage / "leaf.pem"), tls_key=str(stage / "leaf.key"),
                      runner_image=isolated_image, web_url=f"https://{LOOPBACK}:{web}",
                      api_url=f"https://{LOOPBACK}:{api}", allowed_cidrs=["127.0.0.1/32"])
        profile = stage / "profile.json"
        profile.write_text(json.dumps(values))
        subprocess.run([sys.executable, "-B", src / "scripts/deploy/deploy.py", "install", "--profile", profile],
                       env=env, cwd=src, check=True, timeout=1800 if emulated else 450, capture_output=True)
        variant = {R1011: ["--recovery"], R1022: ["--semester"], R1023: ["--opening"],
                   R1032: ["--browser"], R1033: ["--renewal"], R1034: ["--browser-setup"],
                   R1035: ["--faculty-editor"], R1036: ["--draft-editor"],
                   R1037: ["--verified-stop"], R1038: ["--faculty-studio"],
                   R1039: ["--semester-check"], R1040: ["--receipt-recovery"],
                   R1041: ["--resume-practice"], R1042: ["--cafe-review"],
                   R1047: ["--grade-continuity"], R1048: ["--grading-budget"],
                   R10481: ["--student-continuity"]}.get(digest, [])
        subprocess.run([sys.executable, "-ISB", ROOT / "scripts/build_installation_review.py", *variant, "--output", app],
                       cwd=stage, env=env, check=True, timeout=90 if emulated else 20, capture_output=True)
        if digest == R1022:
            assert sha256(app.read_bytes()).hexdigest() == "055765eddf4a018a333935c69ad1800c1c7f5fda344482dfbbf9dba200dca07f"
        if digest == R1023:
            assert sha256(app.read_bytes()).hexdigest() == "ff54cec407c7e35fee77fc91ef3b0ae0b8c67d95ec8fc2977be01aef4fb24a3c"
        if digest == R1032:
            assert sha256(app.read_bytes()).hexdigest() == "6bde39cbe2f90ba76e6d947ea40112ebef9baa64a900d4bdb0c3708bfebb89c8"
        if digest == R1033:
            assert sha256(app.read_bytes()).hexdigest() == "ba82ff9f9700d01047f7e98935f8af6b85041045a9b5ca3e8ec84c539c8a3794"
        if digest == R1034:
            assert sha256(app.read_bytes()).hexdigest() == "a13a07cfb5864b83ddbd447fb80b8a20785625ff0196b93de3372c04acf3d84f"
        if digest == R1035:
            assert sha256(app.read_bytes()).hexdigest() == "73950c2ec21b0ad14c05ae4bf691204797cb12115ccf5c94de0812a93c2a833e"
        if digest == R1036:
            assert sha256(app.read_bytes()).hexdigest() == "60c3fa68b529301b9cec80a418a6660ba6f1d0149c41dad841fba1b87af5b7b6"
        if digest == R1037:
            assert sha256(app.read_bytes()).hexdigest() == "eb183fc87e1e7d5ff5412f9b615e9b160467b865e629bc1ff48f1b538a381bc8"
        if digest == R1038:
            assert sha256(app.read_bytes()).hexdigest() == "ec63265bbdddeeb6c44a741920bdc11af7ea91966fc3c73bb37c118b2071231c"
        if digest == R1039:
            assert sha256(app.read_bytes()).hexdigest() == "599763e339849da83f14c989170c22ae1c996460aa89fddc33ecdd2994613642"
        if digest == R1040:
            assert sha256(app.read_bytes()).hexdigest() == "ec0a3f7c229f7e5766ad69c1b0a230a5093feca04d6ce43137622a4ff01d2404"
        if digest == R1041:
            assert sha256(app.read_bytes()).hexdigest() == "96b7d4a219f348d84af4b232c44ec7553a88965db1ae73778d4781f6b5513a92"
        if digest == R1042:
            assert sha256(app.read_bytes()).hexdigest() == "6e07fb042fe98d928fbfcfde069c5dacf00647777e7c4dbebd141804a3e8194b"
        if digest == R1047:
            assert sha256(app.read_bytes()).hexdigest() == "59a2666841d2beb0fc6c8d042d98069ed7edecb10cc5d533401802f1b8af04f6"
        if digest == R1048:
            assert sha256(app.read_bytes()).hexdigest() == "58316b0e624998698dc9f380ab6c219909515d5fa82ca6712c17264782955dac"
        if digest == R10481:
            assert sha256(app.read_bytes()).hexdigest() == "22c7cf465bbcd8f8dc5145665425966f0b7353ff70e8b02a8e2dca29db3f0f9b"
        (root / "data/private.csv").write_text("INTERNAL-CANARY")
        (stage / "installation_review.py").write_text("raise RuntimeError('untrusted import')")

        def examine(folder, expected):
            out = tmp_path.resolve() / folder
            audit = subprocess.run([sys.executable, "-ISB", app, "--kit", kit, "--root", root, "--output", out],
                                   cwd=stage, env=env, capture_output=True, timeout=240 if emulated else 45)
            assert audit.returncode == expected, audit.stderr
            assert (out / "components.cdx.json").is_file() is (expected == 0)
            result = {p.name: p.read_bytes() for p in out.iterdir()}
            assert b"INTERNAL-CANARY" not in b"".join(result.values()) and str(stage).encode() not in b"".join(result.values())
            for line in result["SHA256SUMS"].decode().splitlines():
                digest, name = line.split("  ")
                assert sha256(result[name]).hexdigest() == digest
            return result

        initial = examine("installed", 0)
        inventory = json.loads(initial["inventory.json"])
        bom = json.loads(initial["components.cdx.json"])
        assert inventory["passed"] and inventory["kit_sha256"] == digest
        assert inventory["release"] == RELEASES[digest]
        if digest == R1023:
            assert inventory["source_commit"] == "9c0f42a728e61a482218f58b37a1839aeb36dc19"
        if digest == R1032:
            assert inventory["source_commit"] == "80fe0fcbea02b9b29d126e6dbe44591b1820caf9"
            assert inventory["source_count"] == 338
        if digest == R1033:
            assert inventory["source_commit"] == "4dd1462ebe6ba2d5e9b8f5146aef53c87168cd8a"
            assert inventory["source_count"] == 338
        if digest == R1034:
            assert inventory["source_commit"] == "ac9c8bd153d40a71ae4803ef7d6b0050c1506ee7"
            assert inventory["source_count"] == 338
        if digest == R1035:
            assert inventory["source_commit"] == "df363c1c2e34c7a932f8e36d5b1a7fd5b3efb941"
            assert inventory["source_count"] == 343
        if digest == R1036:
            assert inventory["source_commit"] == "c24a2146414a2fdad437671d8c62b840021a0849"
            assert inventory["source_count"] == 344
        if digest == R1037:
            assert inventory["source_commit"] == "44d9b328c001e26cc89882d52f6fd1301886ab12"
            assert inventory["source_count"] == 344
        if digest == R1038:
            assert inventory["source_commit"] == "082e5f1459162f7d9eaae781186afb8d05383d82"
            assert inventory["source_count"] == 351
        if digest == R1039:
            assert inventory["source_commit"] == "a13e3d6b718fdd7268ed91ca7259ed2df187c6f4"
            assert inventory["source_count"] == 358
        if digest == R1040:
            assert inventory["source_commit"] == "46b6c568b2db397c6196e05a305d4c78fb5564a6"
            assert inventory["source_count"] == 358
        if digest == R1041:
            assert inventory["source_commit"] == "4612d36b6514c70dd867698aa28a63d2a00899c1"
            assert inventory["source_count"] == 358
        if digest == R1042:
            assert inventory["source_commit"] == "995cc69cacead234348d84fe08b4808d35fbae85"
            assert inventory["source_count"] == 359
        if digest == R1047:
            assert inventory["source_commit"] == "2faf7b91b626e0e998918b09a47a8465c6dddc54"
            assert inventory["source_count"] == 364
        if digest == R1048:
            assert inventory["source_commit"] == "8aebce6f2314aefb9172fb226a3fe88e7f0cd4cf"
            assert inventory["source_count"] == 364
        if digest == R10481:
            assert inventory["source_commit"] == "c56ceb98ef36b897864f56f532bbdd4c6a4cb79f"
            assert inventory["source_count"] == 364
        assert inventory["trial"] is (digest not in (
            R1032, R1033, R1034, R1035, R1036, R1037, R1038, R1039, R1040, R1041, R1042, *GRADE_PINS))
        assert inventory["production_approved"] is False
        assert inventory["source_count"] == len(json.loads((src / ".autograde-source-manifest.json").read_text()))
        if digest != R98:
            assert inventory["practice_lab"]["matched"]
            assert inventory["practice_lab"]["expected_sha256"] == sha256((src / LAB).read_bytes()).hexdigest()
            assert inventory["practice_lab"]["path"] == "source/" + LAB
        else:
            assert "practice_lab" not in inventory
            assert inventory["source_count"] == 311
        assert bom["specVersion"] == "1.6" and bom["metadata"]["component"]["name"] == "school-autograde"
        assert len(bom["components"]) + 1 == sum(
            row["status"] in ("present", "tool") for row in inventory["components"])

        with ExitStack() as restore:
            changed_sources = ["README.md"] + ([LAB] if digest != R98 else [])
            module = "workshops/python_bicycle/starter/main.py"
            absent = []
            if digest == R1010:
                changed_sources = [LAB, "src/autograde/instructor_case_table.py"]
                module = "instructor_case_batch.py"
            elif digest == R1011:
                changed_sources = [LAB, "src/autograde/restore_students.py"]
                module = "restore_students.py"
            elif digest in GRADE_PINS:
                # Check the installed grader independently of the student UI
                # and the archived sources used to import and schedule lessons.
                module = "platform_grader.py"
                changed_sources = [f"src/autograde/{name}.py" for name in (
                    "instructor_check_feedback", "instructor_term_import", "operations_readiness",
                    "platform_bundle_worker", "python_term_import",
                )] + ["scripts/deploy/upgrade_compatibility.py", "web/src/features/student/StudentPortal.tsx",
                      "web/src/features/student/scoreboard.ts"]
                absent = ["src/autograde/python_term_archive.py", "src/autograde/instructor_term_import_browser.py",
                          "web/src/features/student/SubmissionDeadline.tsx"]
                if digest in (R1048, R10481):
                    module = "fixed_stdio_grader.py"
                    changed_sources += ["src/autograde/assignment_admin_grader.py", "src/autograde/instructor_web.py",
                                        "src/autograde/grading_recovery.py", "scripts/deploy/upgrade_release.py"]
                    absent += ["src/autograde/instructor_grading_recovery.py"]
                if digest == R10481:
                    changed_sources += ["web/src/features/student/PracticeLaunch.tsx"]
                    absent += ["web/src/features/student/student.module.css"]
                for name in absent:
                    target = root / "source" / name
                    restore.callback(target.write_bytes, target.read_bytes())
                    target.unlink()
            elif digest == R1042:
                # Lose the source bank while altering the copy Python really
                # reads. The student portal decoder must also be accounted for.
                module = "workshops/python_cafe.json"
                changed_sources = [f"src/autograde/{name}.py" for name in (
                    "python_workshop", "instructor_web", "submission_review", "instructor_feedback", "platform_state",
                )] + ["scripts/deploy/upgrade_compatibility.py"]
                absent = ["src/autograde/" + module, "src/autograde/instructor_assignment_style.py",
                          "web/src/features/student/practicePackage.ts"]
                for name in absent:
                    target = root / "source" / name
                    restore.callback(target.write_bytes, target.read_bytes())
                    target.unlink()
            elif digest == R1041:
                module = "python_lab_browser.py"
                changed_sources = ["src/autograde/" + module, "web/src/features/student/PracticeLaunch.tsx",
                                   "web/src/features/student/PythonSubmission.tsx"]
                absent = ["web/src/features/student/practicePackage.ts",
                          "src/autograde/workshops/faculty/studio_notices.json"]
                for name in absent:
                    target = root / "source" / name
                    restore.callback(target.write_bytes, target.read_bytes())
                    target.unlink()
            elif digest == R1040:
                module = "instructor_assignment_handoff.py"
                changed_sources = [
                    "src/autograde/" + module, "src/autograde/instructor_student_preview.py",
                    "src/autograde/python_lab_browser.py", "src/autograde/python_lab_export.py",
                    "web/src/features/student/StudentPortal.tsx", "web/src/features/student/client.ts",
                ]
                absent = ["web/src/features/student/PendingReceipt.tsx", "web/src/features/student/StudentScores.tsx"]
                for name in absent:
                    target = root / "source" / name
                    restore.callback(target.write_bytes, target.read_bytes())
                    target.unlink()
            elif digest == R1039:
                # Exercise the semester route, archive builder and all six
                # local checker files, plus the installed worker in site-packages.
                module = "workshops/semester/worker.js"
                changed_sources = [f"src/autograde/{name}" for name in (
                    "platform_http.py", "instructor_download_web.py", "instructor_semester_web.py",
                    "instructor_submission_downloads.py", "semester_results.py", "semester_check.py",
                    "workshops/semester/check.js", "workshops/semester/zip.js", module,
                )]
                absent = [f"src/autograde/workshops/semester/{name}" for name in (
                    "check.html", "check.css", "reconcile.js",
                )]
                for name in absent:
                    target = root / "source" / name
                    restore.callback(target.write_bytes, target.read_bytes())
                    target.unlink()
            elif digest == R1038:
                # Alter the renderer, download route and scripts. Remove the
                # template, stylesheet and notices, leaving the student lab intact.
                module = "workshops/faculty/studio_runner.js"
                changed_sources = [f"src/autograde/{name}" for name in (
                    "instructor_web.py", "python_faculty_studio.py", "workshops/faculty/faculty_studio.js",
                    "workshops/faculty/faculty_student_export.js", module,
                )]
                absent = [f"src/autograde/workshops/faculty/{name}" for name in (
                    "faculty_studio.css", "faculty_studio.html", "studio_notices.json",
                )]
                for name in absent:
                    target = root / "source" / name
                    restore.callback(target.write_bytes, target.read_bytes())
                    target.unlink()
            elif digest == R1037:
                # Check both the installed child process and the supervisor
                # independently from the unchanged practice environment.
                module = "pilot_portal_cli.py"
                changed_sources = ["src/autograde/" + module, "scripts/deploy/deploy.py",
                                   "scripts/deploy/supervisor.py"]
                absent = ["scripts/deploy/upgrade_compatibility.py", "scripts/deploy/upgrade_release.py",
                          "scripts/deploy/upgrade_backup.py"]
                for name in absent:
                    target = root / "source" / name
                    restore.callback(target.write_bytes, target.read_bytes())
                    target.unlink()
            elif digest == R1036:
                # Simulate a stale installed editor and missing shared-PC guidance
                # independently from changes to the complete source snapshot.
                module = "workshops/faculty/author_draft.js"
                changed_sources = [f"src/autograde/{name}" for name in (
                    "assignment_admin.py", "instructor_semester_web.py", "python_faculty.py",
                    "workshops/faculty/editor.html", module,
                )]
                absent = [f"web/src/features/student/{name}" for name in (
                    "PracticeEditor.tsx", "StudentPortal.tsx", "student.module.css",
                )]
                for name in absent:
                    target = root / "source" / name
                    restore.callback(target.write_bytes, target.read_bytes())
                    target.unlink()
            elif digest == R1035:
                module = "python_faculty.py"
                changed_sources = [f"src/autograde/{name}" for name in (
                    "instructor_assignment_style.py", "instructor_student_preview.py", "instructor_web.py",
                    "python_faculty.py", "python_lab_browser.py", "workshops/faculty/author_archive.js",
                    "workshops/faculty/author_assessment.js", "workshops/faculty/author_read.js",
                    "workshops/faculty/editor.html",
                )]
                absent = [f"web/src/features/student/{name}" for name in (
                    "PracticeEditor.tsx", "practicePackage.ts", "practiceEditor.module.css",
                )]
                for name in absent:
                    target = root / "source" / name
                    restore.callback(target.write_bytes, target.read_bytes())
                    target.unlink()
            elif digest == R1034:
                # Alter all six server sources and remove all six student files
                # touched by this release. The independent lab must still match.
                module = "python_web_submission.py"
                changed_sources = [f"src/autograde/{name}.py" for name in (
                    "instructor_assignment_handoff", "instructor_web", "python_lab_sharing",
                    "python_web_policy", "python_web_submission", "student_portal_api",
                )]
                absent = [f"web/src/features/student/{name}" for name in (
                    "PythonSubmission.tsx", "StudentHome.tsx", "StudentPortal.tsx", "StudentScores.tsx",
                    "client.ts", "scoreboard.ts",
                )]
                for name in absent:
                    target = root / "source" / name
                    restore.callback(target.write_bytes, target.read_bytes())
                    target.unlink()
            elif digest in (R1032, R1033):
                module = "python_web_submission.py"
                changed_sources = [LAB, "src/autograde/" + module, "web/src/features/student/PracticeEditor.tsx",
                                   "web/src/app/python-lab/frame/route.ts"]
                if digest == R1033:
                    changed_sources += ["src/autograde/instructor_assignment_handoff.py",
                                        "web/src/features/student/StudentPrivacy.tsx"]
                absent = ["web/src/features/student/pythonRunner.ts"]
                target = root / "source" / absent[0]
                restore.callback(target.write_bytes, target.read_bytes())
                target.unlink()
            elif digest in (R1022, R1023):
                module = "instructor_draft_browser.py" if digest == R1023 else "python_semester.py"
                changed_sources = [LAB, "src/autograde/" + module]
                absent = ["src/autograde/instructor_semester_picker.py"]
                for target in (root / "source" / absent[0],
                               root / ".venv/lib/python3.12/site-packages/autograde/workshops/python_semester.json"):
                    restore.callback(target.write_bytes, target.read_bytes())
                    target.unlink()
            for target in [*(root / "source" / name for name in changed_sources),
                           root / "source/web/node_modules/react/package.json",
                           root / ".venv/lib/python3.12/site-packages/autograde" / module]:
                data = target.read_bytes()
                restore.callback(target.write_bytes, data)
                if target.suffix == ".json":
                    target.write_text(json.dumps(dict(json.loads(data), version="99-INTERNAL-CANARY")))
                else:
                    target.write_bytes(data + b"\n# INTERNAL-CANARY\n")
            diff = json.loads(examine("differences", 1)["inventory.json"])
            assert not diff["passed"] and diff["changed_sources"] == sorted(changed_sources + absent)
            if digest != R98:
                assert diff["practice_lab"]["matched"] is (digest in (
                    R1034, R1035, R1036, R1037, R1038, R1039, R1040, R1041, R1042, *GRADE_PINS))
            assert {c["name"] for c in diff["components"] if c["status"] == "mismatch"} == {"react", "school-autograde"}
        assert examine("restored", 0) == initial
