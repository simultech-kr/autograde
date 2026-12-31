"""Build the local presenter index without changing the reviewed packages."""
from argparse import ArgumentParser
from base64 import b64encode
from hashlib import sha256
import os
from pathlib import Path
import re
from unicodedata import normalize
from urllib.parse import quote

FIRST_CLASS = "Autograde-Python-First-Class"
PRESENTER = "Autograde-Python-Class-Mac-Ready"
EDITION = "operations/R10.49.23"
PORTABLE = "Autograde-Python-Portable-R10.49.24.zip"
PORTABLE_SHA = "7174f2c23ff16001938b33f007e121f30a1ff1eca427c3d7de044fbc7cfe219c"
TEMPLATE = Path(__file__).with_name("faculty_start.html")
# Each of these exact files was checked separately. The photo guide and
# portable editor cannot replace the institution's executable service.
MAC = {
    "START.html": "683d373b02046a9edaf03ae775f61fe4be4755f910d16c50c3097cef8cba07e9",
    "교수자 안내.md": "a498660283a9063d5e97310321fec851879cd4fb084d9c53c9062701ef8c45ba",
    "practice.html": "44edcbe3710ce2d4c23ed6f650f2241f2aab2d78a5680f8b897819677018b4e9",
    "walkthrough.html": "6eb67e408cff4378f1149c42b3ed459362bfd25aaa2c7d517969a2afb022ac78",
    "opening.html": "3adcec79d55444944d5b603ec9619d4cdf139f8aee6bc5a972446d510c5957cc",
    "MAKE-LESSON.html": "1120a4c6e3bfd3e61323b71f41cedbe59a3a57fd1de13ee79be54ede2bbf4521",
    "실행 환경 점검.command": "511f682431e9efe2223d5a01f30492f96bade78dda468a99e89fb0b1702a95cc",
    "Python 수업 시작.command": "7cd0757e09b72f6ab42bb9f4373422c274a109bd1413a56052ad79eb7a9606f2",
    PORTABLE: PORTABLE_SHA,
}
FACULTY = "Autograde-Python-Faculty-R10.49.25.zip"
LESSON = {
    FACULTY: "3900092812fc3c671ffdbebe95871f78246280a1fc783ea03b80539c0f74ae5e",
    "faculty/00-START-HERE.txt": "48ce4a995f6d5bfb3053aaa3a60d131f0648d2118d42a8689104ae054b128ae3",
    "faculty/Browser-Notices.zip": "0124b5a45e386d1c8e248d0b6f914b2f13ee5a3afef5ec8cbbb6fd52034c671b",
    "faculty/MAKE-LESSON.html": "6d450864ebfd7f0884e3b273aa15fcc77147018bc320a74631974029fe42d153",
    "faculty/SHA256SUMS": "c9c77577f52e3dc8db10f97ae094a0c7d20feaa1587659db7b11c4ee3163c533",
    "faculty/START.html": "86ca5e75b8281d0313c5163474455b9ac456afa301793ed61732188f1f59a773",
    "faculty/bicycle-120/instructor-only/Autograde-Instructor-Python.zip": "7579278a36842ea40aedae89e73289e5810011271616f4d12c98fb2e6374af90",
    "faculty/bicycle-120/student/Autograde-Python-Lab.zip": "bab5aecab2407b69e552af556c0fb6ecf9a633a6735911196aa5b8c736709248",
    "faculty/feedback.html": "fc753b52223ca6c4ce974ae3b57ebdb160eb6983301370c7173604addd8e116f",
    "faculty/opening.html": "3adcec79d55444944d5b603ec9619d4cdf139f8aee6bc5a972446d510c5957cc",
    "faculty/practice.html": "6dfa100d727935bdb586d35d0a694fb5cfcc0f2e297f499eeb2633cf5daa5e5b",
    "faculty/scores.html": "06596a8fcd5f7400bef20ffe10b3d1bfa5de52f3c9cb24ad266d35eb5b099827",
    "faculty/walkthrough.html": "ab89d6f3df9060f991ed76c9a162247765cb3bb12d6eb22244e4d107b0754aa0",
    "bicycle-120/scores.html": "06596a8fcd5f7400bef20ffe10b3d1bfa5de52f3c9cb24ad266d35eb5b099827",
    "feedback-24.html": "fc753b52223ca6c4ce974ae3b57ebdb160eb6983301370c7173604addd8e116f",
    "python-tests/MAKE-LESSON.html": "6d450864ebfd7f0884e3b273aa15fcc77147018bc320a74631974029fe42d153",
    "python-tests/Autograde-Python-Studio.zip": "9f7d56ca1e983578f4a96adf28b8f1d0c9599cc43c8a61bdc77dea089c841a9f",
    "bicycle-120/student/Autograde-Python-Lab.zip": "bab5aecab2407b69e552af556c0fb6ecf9a633a6735911196aa5b8c736709248",
    "bicycle-120/instructor-only/Autograde-Instructor-Python.zip": "7579278a36842ea40aedae89e73289e5810011271616f4d12c98fb2e6374af90",
    PORTABLE: PORTABLE_SHA,
}
READINESS = "operations/readiness-R10.49.24"
TOOLKIT = "Autograde-Classroom-Readiness-R10.49.24.zip"
TOOLS = {
    TOOLKIT: "07102b0d53af9225a30327efcb8df9210a8b9b2e40df552dcec8521dbc9085ce",
    "check_classroom_readiness.py": "515b047d7cf326ba539d0bbd60122d73eef83078016b61031f38659c2270fc8a",
    "Autograde-Rehearse.pyz": "8affbbc45f1f348c95f82459ff4b503490f5dde5ae683b52049f8fce17cebb63",
    "START.html": "fbf5c8246fc3854a5a74c59130974c39e3fae481ace8428717065e7c0e79331f",
    "README.md": "a777f85ba294aa0808f2674b5a31f567c4473d9744d3e36897d247645f07d25b",
    "SHA256SUMS": "663f673d6d5c893a93d64209a1eee796967ee2fab2123435c4c3979a3f44aeae",
}
RECEIVING = "operations/verification-R10.49.24"
VERIFY_KIT = "Autograde-Verify-R10.49.24.zip"
VERIFIERS = {
    VERIFY_KIT: "96442d02d46c013030d91543a575bd2e8e8bc7ccf3857f965cab4e86ebcac0f6",
    "Autograde-Verify.pyz": "32d28a07e00f4785a6458860d888dd265a0f208503574dc46100c4587c18d71d",
    "README.md": "481d1773b0b3ac692504a592a6319dbf6331421e2f2d02149f99e8808372e30e",
    "SHA256SUMS": "86f4da1e2e4c7a387a9a555d6a80387f55c036fe1499b0a2e91bfcbb8bf2533a",
    "VERIFY.html": "4a4887de6d447d542377e3fb48e30886990ba58240320155ae841e783b9525c5",
    "check_cohort_restore.py": "1db7bbd299035a9141a8612ed111d47aeb425a55d14c32a9d911108bb218a3ec",
    "delivery.json": "a7eb0439644e0c58f6162a612b9bcaca867aa7d911b30c7ee9dc9a3c5ab6c55b",
    "portable-notices.json": "3f28dbd724f864f22e7aa4bb4d1b940c67d47f05be196c2091c230b9a211f009",
}
COHORT = "operations/R10.49.24"
CURRENT = {
    "Autograde-Python-Cohort-R10.49.24.zip": "8dda4a0c611c21862e7ce2cad2c77f00833d6c6a2c83e7075e419f1065a90426",
    "README.md": "51df0dd076570c5da52e21449a5b98d32a8100e7f3b2fee3cb02246b4d63c148",
    "compare/SHA256SUMS": "efd39e9549a832a954a85ad640554f9b0330c5cc05a817389f0d3f5fa0730719",
    "시험 결과.md": "11e802522de42b2b30873435745feaa0b484ad7c6810f98f328e80174abf4475",
    "compare/Autograde-Compare.pyz": "6bfc27cf733fc79d15e7d824a756e69a4d62210d411e241eeb2d9acc2d4b1b35",
    "compare/START.html": "2d1f3bf8bcc4097a1f43c620a96e6e56f7dec1346ebcafba80e2163ee6ee0584",
    "compare/comparison.json": "890275e80bee218ad46fa38a3ca8c9bd893a273f2663cff9ce20d36c61a2fc3a",
    "compare/review-targets.json": "f73bea65679d8aa4878785dd0839d708d954846fb239c409d3c282ee2577f331",
    "Autograde-Compare-R10.49.24.zip": "cba89abd7712428f02ad47c22b748b0a52964d1540f0f9620f14442c4925496d",
}
INSTITUTION = {
    "교수자 시연.html": "3cac21fa162449bf68778cfa3258e9c12029bc8555225b7fd6b947a3bc1c4d8e",
    "README.md": "8b4a64832c575f80a21ae417b9623ca34a247db68f8c6f387eb39342a4b33ff5",
    "시험 결과.md": "9fc9e9c85a8d7ac53f98308dc83b51cb62c99648cf5a6c2c619e80533f5a66d5",
    "인수점검/기관 인수 절차.md": "0b77485f4eed25f7a04a7e67d7b7d236476e575599da6b08c5d90b27d5634b4a",
    "인수점검/근거검토/START.html": "51637f33b3fd40e739060471de1335d0dbe313cda8087b5c5b06b2e14f055170",
    "Autograde-Python-Delivery-R10.49.23.zip": "69b5c6ed834ffc8acbd8eb4326eb60f2fba9b4273f91aa55a19897dee76ecd69",
    "Autograde-Python-Review-R10.49.23.zip": "0bc8acabbdfe126983face3fb9763daddca7ef85458de53206e8198337369f34",
}
COMPARE = "operations/compare-R10.49.23"
INSPECTION = {
    "START.html": "1233aef317496255105424666cfb97a8615b4b0889ae139485395e1267fa05e7",
    "Autograde-Compare.pyz": "6021de5a13a82042e383239eea12c81587c9b0bf258e39783701b33e2e0631ea",
}
STUDIO = "operations/R10.49.25"
SERVER_FILES = {
    "시험 결과.md": "ba2201ae7b0dc65cd13e0481f1e7481faa364b9849d479c5b47a104056ab9156",
    # Pinned separately from the immutable Mac demonstration, which uses R10.49.24.
    "Autograde-Classroom-Readiness-R10.49.25.zip": "ef657c88f0bc9f0a684ac27b49c656376d62f0157547fbd036ce70832e6e7b96",
    "Autograde-Compare-R10.49.25.zip": "bf54f44873714cc31e3aaf40d385a41c6df855e77be70191bac23d20afc96797",
    "Autograde-Python-Institution-R10.49.25.zip": "89a347d4b937a7f292e4f4bfdfaf78141c4bd303c1f0874c58db9678947d78e1",
    "README.md": "244ab5eb129ef5130f0b8e6d834bc4ff617bb0a6be40e1c9454029a71df20cfa",
    "compare/Autograde-Compare.pyz": "079194073461cc7983f1c53b9391ed2e21e39c846fad7e24433b73087ae3d55c",
    "compare/SHA256SUMS": "9e25554cf85fec4575d4032ded7709f2d0b16d09a48d33c603e8e4a6743241fa",
    "compare/START.html": "1f430a21bae7195804d0d715f7637376705fdbbdc7211d5c56ad0156e7b725a3",
    "compare/comparison.json": "3c9d2478340fb7808fb0197a1d9addda79fc16818239de02cd8e224f5d6f3e6b",
    "compare/review-targets.json": "7fe80d97fbe2f178e79b556f1cb94b9a2ce08d00606068ad379dd8441545b9ee",
    "readiness/Autograde-Rehearse.pyz": "8affbbc45f1f348c95f82459ff4b503490f5dde5ae683b52049f8fce17cebb63",
    "readiness/README.md": "8e211a243ca6dcf61b789cf710af3000eaeaba5d7bcda26400b3e6f4d0592c7b",
    "readiness/SHA256SUMS": "6429c550de3a3cede4236c515e2244805c89c71d5e51f2d92e199ce1c0a3b99e",
    "readiness/START.html": "11f243811236601e3c7445b7a930d27d62bc20dc10243f00c8a656504b2db138",
    "readiness/check_classroom_readiness.py": "e65ccbe2d9c9af05bf0f5bec6a0474adab8add2d0b53fb0749618af515a14794",
    "verification/Autograde-Verify-R10.49.25.zip": "0faa17c9f51c5b6a7eca8655ad250bbb02cd0370c29a4f5816cda1a336207968",
    "verification/Autograde-Verify.pyz": "dfdaaff7fa53624adad7547c8d3bf83092332c1b8c39b798f1b9c7cc12161743",
    "verification/README.md": "9de47cfc86e1d6e6076cd533707f557108c27a9725f163e37ee90c1a2b0be583",
    "verification/SHA256SUMS": "e53241860e93ade015769df11c74545e903cace0c970978ecd142a69265af6a2",
    "verification/VERIFY.html": "4cd21f0a88d394c36f00350b8d0fe4b9ca78938f6f544e76b33ce642281edc3d",
    "verification/check_studio_restore.py": "bf820b9fbe93b70d137d95322a656689e62b2f3bf3744dbfab38b7c5bac13393",
    "verification/delivery.json": "e359ada48fb43caf0d0d75651670bea28c4099bb58fa9a5c7a3481e3db7b626a",
    "verification/studio-notices.json": "612f260ce9cfd3793e05d53b9b39797f8503c4fd86d5d2c28dbbef427235c3d7",
}
TEACHING = f"{STUDIO}/teaching"
TEACHING_KIT = "Autograde-Teaching-Verify-R10.49.25.zip"
TEACHING_FILES = {
    TEACHING_KIT: "e33dccc58f31613116c57904ea239806a05efc43f641357ef89edc2e364d47cd",
    "Autograde-Verify.pyz": "5e608ba8208614b4381e7300a28e2cd926f1246f0715efdfa3e538a5c0358979",
    "README.md": "46efc5217d5c5cdd27615b1691155a109c7cba785fba29a0e63d03095a2116bc",
    "SHA256SUMS": "3ca6beed9098c6ee40f5efd7cde1c3a0ad2b9ced79a22424c1b02bfa59c37a48",
    "VERIFY.html": "185d402da8cc1edf81fc27dbaea0f46dda914a02d3432257422ecdfb9c43a99e",
    "delivery.json": "0f0c265127c11956229766c23b5fdd2c1a2c6f4f85dfa4bf76e4fa8c0d98e314",
    "구성 검토.md": "02cbe9a2a3933cceb2f42578a5e6623b708bc93ab7e1c5a809267440d1bded1d",
}
LINKS = {
    "faculty": "faculty/START.html",
    "faculty-zip": FACULTY,
    "faculty-copy": f"{TEACHING}/VERIFY.html#instructor",
    "student-copy": f"{TEACHING}/VERIFY.html#student",
    "teaching-tools": f"{TEACHING}/{TEACHING_KIT}",
    "scores": "bicycle-120/scores.html",
    "studio-server": f"{STUDIO}/Autograde-Python-Institution-R10.49.25.zip",
    "studio-comparison": f"{STUDIO}/Autograde-Compare-R10.49.25.zip",
    "studio-readiness": f"{STUDIO}/Autograde-Classroom-Readiness-R10.49.25.zip",
    "studio-receive": f"{STUDIO}/verification/VERIFY.html#institution",
    "studio-verifiers": f"{STUDIO}/verification/Autograde-Verify-R10.49.25.zip",
    "studio-guide": f"{STUDIO}/README.md",
    "studio-check": f"{STUDIO}/compare/START.html",
    "studio-ready": f"{STUDIO}/readiness/START.html",
    "studio-results": f"{STUDIO}/시험 결과.md",
    "studio-restore": f"{STUDIO}/verification/README.md",
    "practice": f"../{PRESENTER}/practice.html#check",
    "teaching": f"../{PRESENTER}/walkthrough.html#p1",
    "grading": f"../{PRESENTER}/walkthrough.html#p11",
    "opening": f"../{PRESENTER}/opening.html#grant",
    "editor": "python-tests/MAKE-LESSON.html",
    "editor-portable": "python-tests/Autograde-Python-Studio.zip",
    "sample-public": "bicycle-120/student/Autograde-Python-Lab.zip",
    "sample-private": "bicycle-120/instructor-only/Autograde-Instructor-Python.zip",
    "live": f"../{PRESENTER}/START.html#mac",
    "feedback": "feedback-24.html",
    "portable": PORTABLE,
    "receive": f"{RECEIVING}/VERIFY.html",
    "receive-office": f"{RECEIVING}/VERIFY.html#institution",
    "verification-tools": f"{RECEIVING}/{VERIFY_KIT}",
    "backup": f"{RECEIVING}/README.md",
    "cohort": f"{COHORT}/README.md",
    "inspection": f"{COHORT}/compare/START.html",
    "ready": f"{READINESS}/START.html",
    "toolkit": f"{READINESS}/{TOOLKIT}",
    "trial": f"{COHORT}/시험 결과.md",
    "review": f"{EDITION}/교수자 시연.html",
    "evidence": f"{EDITION}/인수점검/근거검토/START.html",
    "handoff": f"{EDITION}/인수점검/기관 인수 절차.md",
    "guide": f"{EDITION}/README.md",
    "results": f"{EDITION}/시험 결과.md",
    "compare": f"{COMPARE}/START.html",
}


def _read(file):
    if (not file.is_file() or file.resolve() != file or file.stat().st_nlink != 1
            or file.stat().st_size > 24 * 1024 * 1024):
        raise ValueError(f"원본 파일과 폴더 위치를 확인하세요. {file.name}")
    return file.read_bytes()


def _pinned_path(base, name):
    file = base / name
    if file.name.isascii():
        return file
    if file.parent.resolve() != file.parent:
        raise ValueError(f"원본 폴더 위치를 확인하세요. {file.name}")
    matches = [p for p in file.parent.iterdir() if normalize("NFC", p.name) == file.name]
    if len(matches) != 1:
        raise ValueError(f"파일이 없거나 한글 이름이 중복됩니다. {file.name}")
    # Keep links stable on macOS. On byte-sensitive filesystems use the
    # actual spelling of a file copied from a decomposing filesystem.
    return file if file.exists() else matches[0]


def render(root: Path) -> bytes:
    folder = root / FIRST_CLASS
    page = TEMPLATE.read_text(encoding="utf-8")
    if sorted(re.findall(r'href="([^"]*)"', page)) != sorted(f"@@{key}@@" for key in LINKS):
        raise ValueError("시연 화면의 링크를 확인하세요.")
    for base, files in ((root / PRESENTER, MAC), (folder, LESSON), (folder / EDITION, INSTITUTION),
                        (folder / COMPARE, INSPECTION), (folder / COHORT, CURRENT), (folder / READINESS, TOOLS),
                        (folder / RECEIVING, VERIFIERS), (folder / STUDIO, SERVER_FILES),
                        (folder / TEACHING, TEACHING_FILES)):
        for name, pin in files.items():
            actual = _pinned_path(base, name)
            data = _read(actual)
            if sha256(data).hexdigest() != pin:
                raise ValueError(f"검증한 판과 다른 파일입니다. {name}")
            for key, url in LINKS.items():
                path, _, fragment = url.partition("#")
                if Path(os.path.normpath(folder / path)) == base / name:
                    if fragment and f'id="{fragment}"'.encode() not in data:
                        raise ValueError(f"시연 위치를 확인하세요. {name}")
                    resolved = url.replace((base / name).name, actual.name)
                    page = page.replace(f"@@{key}@@", quote(resolved, safe="/#"))
    style, = re.findall(r"<style>(.*?)</style>", page, re.S)
    page = page.replace("@@style@@", b64encode(sha256(style.encode()).digest()).decode())
    if "@@" in page:
        raise ValueError("검증하지 않은 링크가 있습니다.")
    return page.encode()


def build(root: Path, *, check=False) -> Path:
    root = Path(os.path.abspath(root))
    target = root / FIRST_CLASS / "START.html"
    payload = render(root)
    if check:
        if _read(target) != payload:
            raise ValueError("시작 화면이 검증한 내용과 다릅니다.")
    else:
        with target.open("xb") as stream:
            stream.write(payload)
    return target


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, required=True, help="Folder containing the two presenter folders.")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    os.umask(0o077)
    try:
        print(build(args.root, check=args.check))
    except FileExistsError:
        parser.error("기존 시작 화면은 덮어쓰지 않습니다. --check로 현재 상태를 확인하세요.")
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
