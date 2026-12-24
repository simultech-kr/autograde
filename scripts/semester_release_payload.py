"""Read-only, offline inspection of the reviewed R10.18–R10.20 teaching trials.

Pins are independent of the submitted media, its manifests and its build tools.
The known ad-hoc CodeDirectory identifies this build only. It does not establish
Developer ID, notarization, an authorized vendor or production readiness.
"""
from __future__ import annotations

from hashlib import sha256
from pathlib import Path
import struct
import sys
from typing import NamedTuple
import zipfile

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

import instructor_release_payload as mac


ARCHIVE = "Autograde-Class-Mac-arm64.zip"
SIZE = 688_373_933
SHA256 = "6e4838fe6d4fe3f1fd127fe5ce88712aaf46cb3acc77002d8529f2df6ba7d4c2"
APP_CODE = "2427c6ef7032a4f174f09e905b540d501c4469ecc39da9c4e50ecb0887314898"
TEACHER = "b8a046a7083e5383cbcb812478d4acd20c4405d456edc09d329d2fb3508fdd51"
IDE = "180b023866c7393dc9c0144e45bd7604453223de8c527c4b204e5b44f5825096"
LAB = "977834131912361fe2cb2753da340e841537bf7e932b58db28d1634c15bfa49c"
GUIDE = "8d52f1abc3de86999b0b4b72b6655f0aa35b47742f8dce3d277d1a5e019ecbaa"
PACK = "Autograde-Python-Semester-Teacher.zip"
PACK_SIZE = 68_318_269
SEMESTER = "81455d46adc91bc499dbf80dab31f91f17cc1c9f15df6bb6192c5d85384594a6"

CONTENTS, RESOURCES = mac.CONTENTS, mac.RESOURCES
LAUNCHER, SEAL, INFO = mac.LAUNCHER, mac.SEAL, mac.INFO
CATALOG = RESOURCES + "Semester/"
DIRECTORIES = mac.DIRECTORIES | {CATALOG, CATALOG + "student/", CATALOG + "instructor/"}
_BUNDLE = {
    "CFBundleIdentifier": "info.cbchoi.autograde.class",
    "CFBundleExecutable": "AutogradeClass",
    "CFBundlePackageType": "APPL",
    "CFBundleShortVersionString": "10.18.0",
    "CFBundleVersion": "1018",
    "LSMinimumSystemVersion": "13.0",
}

# Both the instructor pack and the app contain these exact, separate role exports.
STUDENT = {
    "01-studio": "437b02ab212d197f202e51aae428bab14061e0fd4ab35be83095339437cea9c0",
    "02-signal": "ace0abe76e1c6bff21fc8bf2a4ced42581721f9e0aa673d145e4bc9a4717b42e",
    "03-route": "80976cef81749936ca6a33de1ebd07a80fba4a49b5ff8c79f693823ca5512446",
    "04-votes": "b649ae14424d6c99c582e550503dd381f44afc879b3dbc77e1c7e244f3f52b65",
    "05-labels": "dd048dfd4c096332932581b3b627ca70143119ca9dc8d55c5c4dfdbebb543afa",
    "06-attendance": "2f6d0f4e0ae63bc739e5836cc4c459688b5a6a474782bfc5e98ec32f4b4e6f80",
    "07-ranking": "f4584e3531c71748eb63cb180e8bcf05715ea971a07bad21883087edb646baed",
    "08-grid": "f0adb06de168812c1c0afec275c0b082841687cf9c59957783879b6bf887d4ea",
    "09-undo": "81d871bd47e3e5b91ef8be56a19d1f6798f308e8e2378eba8ca3180f720d0eea",
    "10-summary": "8d75803bf274a3d2e3a3ada42f85e7312297d4cd40eaa97ef92cef41f55443e6",
}
INSTRUCTOR = {
    "01-studio": "2ef2676562ccc58ca938b3a747225fadaf7ce5d52d055cc568c2ba04f49840bf",
    "02-signal": "8f6d6408a750fbcefc10cf9608324ad014a235477f67639dbf4be67197607866",
    "03-route": "788222b3c61a4e789a7449d244025703c6c5366ed6744459703781ad084d65d8",
    "04-votes": "423e67fdfa5a86c00bb93ef5c7473c797b6f5690c87d675e8713755f50be44fe",
    "05-labels": "ad5dd65c13d4d211c20a6a22225c3e30e9290805380de459e03a007cc3a46c20",
    "06-attendance": "921217ddbbc0b1820c94ce9f2dd4c04703f6e19a7eee9299504c8565304d8448",
    "07-ranking": "29d3b5b74936f2f497ebd74394a678ebc091575504cef323b6f860e8aaee86f0",
    "08-grid": "5da6b0f72e92150d12d99560e7212dba4c76a7adfc9aa8475962d4f6844355e9",
    "09-undo": "c6610b6ac2f2f134cc4b3b7e7e2e8272d2aa42476ca8481b6a8881c514225395",
    "10-summary": "5c45ac0ca12d89a02d71a2c933382fc22d40ff00e2d84f43adc655456a4a5c04",
}
_LESSON_SIZES = {  # student ZIP, instructor ZIP
    "01-studio": (6_849_975, 5_182),
    "02-signal": (6_849_913, 5_305),
    "03-route": (6_849_871, 5_181),
    "04-votes": (6_850_020, 5_796),
    "05-labels": (6_850_007, 5_464),
    "06-attendance": (6_850_278, 5_933),
    "07-ranking": (6_850_158, 5_926),
    "08-grid": (6_850_270, 6_306),
    "09-undo": (6_850_209, 6_193),
    "10-summary": (6_850_339, 6_652),
}
_EXPORTS = {
    "instructor/START.html": (85_096, "10c2ff2eb7161ae2950a572562ef6cbed647fcc0abb19c37df7144b9fd2f3a13"),
    **{f"student/Autograde-Python-{slug}.zip": (_LESSON_SIZES[slug][0], pin) for slug, pin in STUDENT.items()},
    **{f"instructor/{slug}-all.zip": (_LESSON_SIZES[slug][1], pin) for slug, pin in INSTRUCTOR.items()},
}
_FILES = {
    INFO: (1_035, "7306c08df0fe294e347b26a42634c6fffba834b910c8155dcc2eaaeaca863028"),
    SEAL: (10_792, "00f96337d5148eb220bb8b9e6939c806c37e3de3018fcc69b23d1272874cdf52"),
    LAUNCHER: (796_400, "ae065b280ad08a4dfbba7857151185834b3e90099e984f9b49c8b05ec9bd487d"),
    RESOURCES + "Teacher.zip": (57_705_291, TEACHER),
    RESOURCES + "IDE.zip": (615_951_023, IDE),
    RESOURCES + "Lab.html": (18_264_063, LAB),
    RESOURCES + "START.html": (189_513, GUIDE),
    RESOURCES + "Class.icns": (122_050, "2d4e231e11a4cfc6bf5d84a84a9d802c3d5251391c7680568b09715d955d4e14"),
    RESOURCES + "Classroom.py": (15_806, "aae9a2f9cbe7cc79e95c86312a5bc2ee26cb841d24c4297a553eb07badf7d331"),
    RESOURCES + "Library.py": (15_943, "2cbbb2156c7a65e42d78209c0532de4544fdd523631174d97c009ef3cba31196"),
    RESOURCES + "01-studio.html": (310, "48a98873f01bae2ccd4f2437e74468e90ab640222b9e088b2217e86c741e206b"),
    RESOURCES + "02-signal.html": (310, "12b0ee2dd7562f550dab8362222ba6bf4fda4288b3dea73252fa68d987ff66a6"),
    RESOURCES + "03-route.html": (308, "eb9d694d3f93ea43dad9494a958b9a300cfd49bf28e0882dd8973f00f0382523"),
    RESOURCES + "04-votes.html": (308, "fec29ef788323e5a9f8b6dd08ca0b473803b90ce5e81ced4f08b4e6042b920f1"),
    **{CATALOG + name: pin for name, pin in _EXPORTS.items()},
}


def _check_code(raw: bytes, expected: str, release: str):
    """Check only the reviewed thin arm64 layout after verifying the complete launcher digest."""
    # The rebuilt R10.20 launcher has two additional signed pages. Select the
    # measured layout from the trusted profile, never from unauthenticated bytes.
    if release == "R10.20":
        start, size, envelope, cd_size = 825_616, 1920, 1908, 1852
    elif release in ("R10.18", "R10.19"):
        start, size, envelope, cd_size = 794_544, 1856, 1844, 1788
    else:
        raise ValueError("Unknown Mac launcher release")
    # Final LC_CODE_SIGNATURE command and the embedded signature's primary CodeDirectory slot.
    if (len(raw) != start + size or struct.unpack_from("<II", raw) != (0xFEEDFACF, 0x0100000C)
            or struct.unpack_from("<4I", raw, 5232) != (29, 16, start, size)):
        raise ValueError("Unexpected Mac launcher layout")
    signature = raw[start:]
    if struct.unpack_from(">5I", signature) != (0xFADE0CC0, envelope, 3, 0, 36):
        raise ValueError("Unexpected Mac code signature slot")
    directory = signature[36:36 + cd_size]
    if (struct.unpack_from(">II", directory) != (0xFADE0C02, len(directory))
            or sha256(directory).hexdigest() != expected):
        raise ValueError("Mac launcher CodeDirectory mismatch")


class _Media(NamedTuple):
    """Select a reviewed inventory explicitly, never from an untrusted bundle version."""
    release: str
    SIZE: int
    SHA256: str
    APP_CODE: str
    files: dict
    bundle: dict
    ide_release: str
    ide_version: str

    # Identical archives and paths across all semester trials.
    ARCHIVE, CONTENTS, RESOURCES = ARCHIVE, CONTENTS, RESOURCES
    STUDENT, INSTRUCTOR, LAB, SEMESTER = STUDENT, INSTRUCTOR, LAB, SEMESTER

    @property
    def TEACHER(self):
        return self.files[RESOURCES + "Teacher.zip"][1]

    @property
    def IDE(self):
        return self.files[RESOURCES + "IDE.zip"][1]

    @property
    def GUIDE(self):
        return self.files[RESOURCES + "START.html"][1]

    def validate(self, path: Path) -> dict:
        """Return the R10.16 inventory schema without extracting, importing or running app files."""
        with mac._verified_source(path, self.SIZE, self.SHA256) as source, zipfile.ZipFile(source) as archive:
            members = mac._contents(archive, DIRECTORIES, self.files, self.bundle)
            _check_code(archive.read(LAUNCHER), self.APP_CODE, self.release)
        return dict(schema="autograde.mac.payload.v1", release=self.release, filename=ARCHIVE,
                    sha256=self.SHA256, bytes=self.SIZE,
                    bundle_id=self.bundle["CFBundleIdentifier"], version=self.bundle["CFBundleShortVersionString"],
                    build=self.bundle["CFBundleVersion"], minimum_macos=self.bundle["LSMinimumSystemVersion"],
                    teacher_release=self.release, ide_release=self.ide_release, ide_version=self.ide_version,
                    members=members, directory_count=len(DIRECTORIES), approved_for_production=False)

    def validate_delivery(self, root: Path) -> dict:
        root = Path(root)
        report = self.validate(root / "mac" / ARCHIVE)
        _check_delivery(root, report)
        return report


# The changed launcher, resource seal and five other app files were measured
# independently. The other 28 files, including both sets of lessons, are identical.
R1019 = _Media(
    release="R10.19", SIZE=688_393_030,
    SHA256="2743e8abad0026ef9fb32e13e1e5b89514ee085c9e072534f424d95ac8f36c3c",
    APP_CODE="18ceb92d77dd90003eb4130bcef55ef1c922704bafc1b4d57a3ef14dafa72ddd",
    files={
        **_FILES,
        INFO: (1_035, "78bbd79c1a96afe80e8e7a720db1b0ae2142d74cd802a89549a78d1e9b8b6a5f"),
        SEAL: (10_792, "3c690449c9fde9d1762c55b6a1d40d13fdde713bcf6bd118db8b1b9974ddb8f8"),
        LAUNCHER: (796_400, "ea1f4f25f0877f477241df8931a04567240a6e002f3662334658447e0f18fe2a"),
        RESOURCES + "Teacher.zip": (57_705_717, "9eb9c0ba477cb9d3dc24fe162b3fe8b138d3db4aaf86431d9bb0fdda02cc53f6"),
        RESOURCES + "IDE.zip": (615_951_973, "8b78a91cad94e66306e0d20e08d3149f80a28619cbd78747e71206deb46d289b"),
        RESOURCES + "START.html": (189_857, "f050e300f6f87952c47d47ebb0af0ea4a6ac4050106ad1b62bf3953c5d7cbfe9"),
        RESOURCES + "Classroom.py": (15_806, "876512ea676169b7b1aa37e3d97148372766a11671378ebfd56d420df275410a"),
    },
    bundle=dict(_BUNDLE, CFBundleShortVersionString="10.19.0", CFBundleVersion="1019"),
    ide_release="R10.19", ide_version="0.5.37",
)


R1020 = _Media(
    release="R10.20", SIZE=688_434_092,
    SHA256="7a202f87bdfa40a7846aabcb54bcc5c4f42afa8f543c6c992b42735405934f7a",
    APP_CODE="666c8d5a3fa2c676a52e6a196924bc30b16795f2c3228228a839db2a99ec19d4",
    files={
        **_FILES,
        INFO: (1_035, "2ddc9657208e2fe322385fbb8594f3241d2f30e6836a287b193dcf1e814dcb0e"),
        SEAL: (10_792, "518dd613605f4d05eef7ab321044c490fd9a6b1d1eaa46157fa03f1ce9d331b4"),
        LAUNCHER: (827_536, "0c827c514ffdb20c4428b35cd19e50c7a8c32e1df55215b2c8de5c371e2c425e"),
        RESOURCES + "Teacher.zip": (57_706_554, "b583bde251c4b29d941e1abce30ea7a6ae06c2b5990112b41ea583a6535c51d1"),
        RESOURCES + "IDE.zip": (615_952_680, "3d64528ba9e554093b299aa1f8bc0ce93071e28767bae046ab530206d7aaff07"),
        RESOURCES + "START.html": (190_617, "0a972f7f6c7f1ec4f332ea977c2f9efd61ee2cf7121775081df2b770559488ab"),
        RESOURCES + "Classroom.py": (15_806, "deb9d746141871fb8b580032d537c105fe16a57655a27e9b54aefac2ec5bcadd"),
    },
    bundle=dict(_BUNDLE, CFBundleShortVersionString="10.20.0", CFBundleVersion="1020"),
    ide_release="R10.20", ide_version="0.5.38",
)


def _r1018() -> _Media:
    return _Media("R10.18", SIZE, SHA256, APP_CODE, _FILES, _BUNDLE, "R10.14", "0.5.36")


def validate(path: Path) -> dict:
    return _r1018().validate(path)


def validate_delivery(root: Path) -> dict:
    return _r1018().validate_delivery(root)


def _check_delivery(root: Path, report: dict) -> None:
    """Also compare the app to both sets of handouts and the independent teacher pack."""
    members = report["members"]
    folder = root / "semester"
    guide = members[RESOURCES + "START.html"]
    with mac._verified_source(root / "mac/START.html", guide["bytes"], guide["sha256"], "Mac guide"):
        pass
    with (mac._verified_source(folder / PACK, PACK_SIZE, SEMESTER, "semester pack") as source,
          zipfile.ZipFile(source) as pack):
        expected = [*_EXPORTS, "README.md", "SHA256SUMS"]
        if sorted(pack.namelist()) != sorted(expected):
            raise ValueError("Unexpected or duplicate semester pack member")
        for role in ("student", "instructor"):
            names = {name.split("/")[1] for name in _EXPORTS if name.startswith(role + "/")}
            role_path = folder / role
            if role_path.resolve(strict=True) != role_path.absolute() or {p.name for p in role_path.iterdir()} != names:
                raise ValueError("Unexpected semester folder: " + role)
        for name in _EXPORTS:
            item = members[CATALOG + name]
            with pack.open(name) as nested:
                if mac._digest(nested, item["bytes"]) != item["sha256"]:
                    raise ValueError("Semester pack mismatch: " + name)
            with mac._verified_source(folder / name, item["bytes"], item["sha256"], name):
                pass
