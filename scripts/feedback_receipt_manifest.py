"""Reviewed offline receipt for release-specific Python classroom evaluations.

Only the eleven named files can enter the signed bytes. The source folder may
also contain other releases, working directories, and unrelated private data.
No file in it supplies a hash, a role, or an instruction to the verifier.
"""
from __future__ import annotations

from hashlib import sha256
import json
import os
from pathlib import Path

from . import build_institution_handoff as handoff

RELEASE = "R10.49.16"
GUIDED = "R10.49.17"
RELEASES = (RELEASE, GUIDED)
MANIFEST_SHA256 = "8fb881b6ca4a9609e0d163aea6dfa507e7b5c7a80c0b24493ed4232115852cdc"
_KIT = f"Autograde-Python-Classroom-{RELEASE}/"
_SERVER = f"Autograde-Python-Institution-{RELEASE}.zip"

# Source pins: python-feedback-delivery.md (including the reviewed kit's
# SHA256SUMS), python-feedback-workshop.md, python-institution-evidence-16.md.
# The row order is part of the signed manifest. Never select files by suffix.
_FILES = (
    ("student", _KIT + "faculty/student/Autograde-Student-Bicycle.zip", 6821025,
     "4614e32c2702bf38966547076e7cb3868ea5f72842f974c4762d1bbfbb2a8693"),
    ("instructor", f"Autograde-Python-Feedback-Workshop-{RELEASE}.html", 18305832,
     "46bc9cfef775ab5e262d3d0626608701c8064b6092633969f8712f1c56d92195"),
    ("instructor", _KIT + f"Autograde-Python-Demo-{RELEASE}-Instructor-Only.zip", 29412823,
     "891210769896e92b80dd6b6c9d797b1b7bdb50dd22ce32772d3407549138f935"),
    ("instructor", _KIT + "faculty/instructor-only/Autograde-Instructor-Bicycle.zip", 11620,
     "554cc31218cf2f53919c9f4f2d056ecd5f67b1960ba27a16d0ffd261aa54ba4a"),
    ("instructor", _KIT + "faculty/instructor-only/Autograde-Instructor-Python.zip", 4855,
     "95b387c44a63c9ef004a8f06d095bd8225c007bec6446f173f5becfddff8b03c"),
    ("institution", _KIT + "operations/" + _SERVER, 114854297,
     "6dcd92537f6fbd8427849d9e50995ab0c910f1791040f77e78cc9ef20b4c0a59"),
    ("institution", _KIT + "operations/Autograde-Ubuntu.pyz", 88175,
     "4e9a6bbde12f2b9ff5e61b3c3dcd89cf8d65a33446c42ba94d657f070c0f11f2"),
    ("institution", _KIT + "operations/Autograde-Classroom-Check.pyz", 483172,
     "53ecf7cf9ec68b807d75c2d18a30b315b0b4ae14f8bc1ae138ba3e43b7e31ef9"),
    ("institution", _KIT + "operations/Feedback-Check.pyz", 452942,
     "2efedf4e9f9aea1c04095552b76b781c6f0c7c1738530103c3dac75d11f2168b"),
    ("institution", _KIT + f"room/Autograde-Field-{RELEASE}.zip", 13793792,
     "b22a6820c11a03105cceab4bd3aefdd393ba75f28983b5c6d7f5dcfda3c39f89"),
    ("institution", f"Autograde-Python-{RELEASE}-review-v2.zip", 2818177,
     "0a0358a447b999d13c18084794d662360bda09e602022aafb10f29ab341af828"),
)
PATHS = {Path(relative).name: relative for _, relative, _, _ in _FILES}

# The >32 MiB institution ZIP is also checked in 8 MiB pieces by the browser.
_SERVER_CHUNKS = (
    "65746e94b2033840490b5da3c75beca3a6406f730351391432bcf9d5a26c92ee",
    "c63a764d9fd73440252504179290abd41d435307708fb593c30bfc8129a113a7",
    "bb9db4ea7107594e71a8c19bd54ef4c18acedc43b1198161b83fec291eb983cc",
    "f26524da2dfce202ceae2c8ea44df9e1f93cab944bcd47b6bc9f84e8f56e49f6",
    "ff02511de73ae00f6b1680cf7aba80c67b66efcd119d46d12e9bf8390217e43c",
    "78f10e102cb32a79fe56689a378be19c2f234e378ece04189f21663c275b8075",
    "e8d1c25d7c864e9b0d661eb54680057ad9ddc00c4af4262bfa1e994c1287f3ba",
    "10c7970dfa9d72227eface641bf7403d2ca65e716b51dc9611f705226516c2a8",
    "f101e7fabc8224bd600833bb39b7c377351e1d434c460462292839382afc6920",
    "e80a89c44cbf146cc24649dfecec9088409a6b8cda1f6eb075d0f603041c8f1c",
    "f7aabd9b9550e1f49d23d136a4077308813b6b4c6d1162bef5317d66d73058e9",
    "fd1d204ce17827a2f93fc6e60a3621a78c4a378ba05f54bb24691f6bb50b1e90",
    "821a7cdbb4a8e7d128933a6f32c1df9a522eb3c728bb19da2805a57f127d07f4",
    "d2ca20ef390a5db5d30ab493951d7ec7baa028009a81a396f85a52d9f6116309",
)


# R10.49.17 was reviewed separately. The workshop is bundled in the classroom
# tree. Both the demo ZIP and the server ZIP exceed the browser's 32 MiB limit.
GUIDED_MANIFEST_SHA256 = "a83593ee01466bee399967ddb76f5166a867634d3511fca91e120b9c3115a210"
_GUIDED_KIT = f"Autograde-Python-Classroom-{GUIDED}/"
_GUIDED_FILES = (
    ("student", _GUIDED_KIT + "faculty/student/Autograde-Student-Bicycle.zip", 6821025,
     "4614e32c2702bf38966547076e7cb3868ea5f72842f974c4762d1bbfbb2a8693"),
    ("instructor", _GUIDED_KIT + "faculty/workshop.html", 18305832,
     "46bc9cfef775ab5e262d3d0626608701c8064b6092633969f8712f1c56d92195"),
    ("instructor", _GUIDED_KIT + "Autograde-Python-Demo-R10.49.17-Instructor-Only.zip", 36550541,
     "cde7890060757219b7fb5e05b6bc49763d1c8ebe753b0c85d2973a8760ed021e"),
    ("instructor", _GUIDED_KIT + "faculty/instructor-only/Autograde-Instructor-Bicycle.zip", 11620,
     "554cc31218cf2f53919c9f4f2d056ecd5f67b1960ba27a16d0ffd261aa54ba4a"),
    ("instructor", _GUIDED_KIT + "faculty/instructor-only/Autograde-Instructor-Python.zip", 4855,
     "95b387c44a63c9ef004a8f06d095bd8225c007bec6446f173f5becfddff8b03c"),
    ("institution", _GUIDED_KIT + "operations/Autograde-Python-Institution-R10.49.17.zip", 114864618,
     "99da77a19a9dd241ef174596b011587aec7e2e6cc939ca5ab0e9e20d22f6d62b"),
    ("institution", _GUIDED_KIT + "operations/Autograde-Ubuntu.pyz", 88624,
     "82dcbdd72f01585ee0ff95f5d3ec73e221f54e1ed40a69883988bc2470f43455"),
    ("institution", _GUIDED_KIT + "operations/Autograde-Classroom-Check.pyz", 483366,
     "216301c2181963ed14e8a46f19cf3dd438f8301897a1f183d6aec40bba354013"),
    ("institution", _GUIDED_KIT + "operations/Feedback-Check.pyz", 454951,
     "6c6925441c7ef672a6cd0b3c6a851a616a44a44da066625cf566aafa9b52dc5a"),
    ("institution", _GUIDED_KIT + "room/Autograde-Field-R10.49.17.zip", 13794156,
     "45871453ef0665d1123dea6898821b8a6ceebde26648f583b453ee2d667c5664"),
    ("institution", f"Autograde-Python-{GUIDED}-review-v2.zip", 2818380,
     "69c8c6900213fea68eaeaf6a733263ef31c52f9200b97f8dae69b7ad24aba788"),
)
_GUIDED_CHUNKS = {
    "Autograde-Python-Demo-R10.49.17-Instructor-Only.zip": (
        "4a7e4e1576780e1ae42919152465025cc17fe598515b4f97b4626dc549eee393",
        "59243efac172332dc9cdd226a8dcaf1895f74364152d94515a3f803b35175288",
        "65cfb63d25250b3a849295e5b14af1606b9370856da71b129f3d8d9dad953d6c",
        "4b93edd6d8cc5320db59196370e89e2b251a630cd7cf260c78165bd6d7c7bbba",
        "32ba110ae0ef131aae96f565e8191f68bf735357acfa4bc30f3a9dc16d4eb05d",
    ),
    "Autograde-Python-Institution-R10.49.17.zip": (
        "1c9dbb9a3f2114f3beb46801b31f9416e1ac595abd1aaeb61e41b332c05af832",
        "a1f807932802ded34fea4716a539f43eaeec02eb008244fbf9a29cb88d2ccca4",
        "347d4471a8972f5c4e20280fbe5ca22562fba0af232120e5c4f4d3c1d0d2e5d8",
        "d30d63948d98d4e079202b3194d6177df3c9417128bcc398e08565d7fa75a0f7",
        "4c2ebd1909f74d1b06a0fefaaf50d0fb6eead5a3635f04c3be3bab212ca214d6",
        "4c8dac718f0c2ca286422778f4c6bb5e0674a753d808f3cc8d6a2a92026f9e48",
        "569fc87209d26c03063040027e02fc13d2e4ace918283d571b47ac0e035c377a",
        "ee57782748631f7cd37b3a534eb3153bdbe18f389a8681dd2077459fa6134c8a",
        "8d38d5579c6fdd80b0380582d60bcc78f19e0f17835f5cc8f6a388d50771440f",
        "f317bb240b730a29432ea089d711788214d60b719c5852031dd565222292d5fa",
        "504ac59d88c46cf8e0ad21e7ddde18fd6984171403e5497e7c79b7d90401b45e",
        "d4067809047ef56bb615531efb72644e813cc69791ad79b852cbd715b741adca",
        "59eebec364c4d965fdcd4efb7316dadbf37672c48163b8f3adeb2f3e7e3a1909",
        "eca0ffbd92043e5b29d447fe0b208b9fce336a5d5e779f694417535c8467d2eb",
    ),
}


def _pins(release):
    if release == RELEASE:
        return _FILES, {_SERVER: _SERVER_CHUNKS}, MANIFEST_SHA256
    if release == GUIDED:
        return _GUIDED_FILES, _GUIDED_CHUNKS, GUIDED_MANIFEST_SHA256
    raise ValueError("지원하는 수업 평가판을 선택하세요.")


def paths(release=RELEASE):
    files, _, _ = _pins(release)
    return {Path(relative).name: relative for _, relative, _, _ in files}


def pinned_manifest(release=RELEASE) -> bytes:
    """Return the canonical receiver-side bytes without needing the originals."""
    files, chunks, pin = _pins(release)
    rows = []
    for audience, relative, size, digest in files:
        name = Path(relative).name
        row = dict(name=name, release=release, audience=audience, size=size, sha256=digest)
        if name in chunks:
            row["chunks"] = list(chunks[name])
        rows.append(row)
    document = dict(schema="autograde.delivery.v1", production_approved=False, artifacts=rows)
    raw = (json.dumps(document, sort_keys=True, indent=2) + "\n").encode("ascii")
    if sha256(raw).hexdigest() != pin:
        raise ValueError("검토한 수업 배포 목록과 다릅니다.")
    for row in rows:
        handoff.CLI["_select"](raw, row["name"], row["audience"])
    return raw


def manifest(root: Path, release=RELEASE) -> bytes:
    """Publisher check. Re-read every reviewed file without executing or extracting it."""
    if os.name != "posix":
        raise ValueError("원본 대조는 macOS 또는 Ubuntu에서 실행하세요.")
    root = Path(root)
    base = Path(os.path.abspath(root))
    if base != root.resolve(strict=True):
        raise ValueError("연결 경로가 아닌 배포 원본 폴더를 지정하세요.")
    files, _, _ = _pins(release)
    raw = pinned_manifest(release)
    for (_, relative, size, digest), expected in zip(files, json.loads(raw)["artifacts"], strict=True):
        path = base / relative
        try:
            actual = handoff._record(path, (size, digest), release)
        except (ValueError, OSError) as error:
            raise ValueError(f"배포 파일의 이름, 경로와 원본을 확인하세요. {path.name}") from error
        # The shared reader labels all inputs as institution files by default.
        actual["audience"] = expected["audience"]
        if actual != expected:
            raise ValueError(f"검토한 배포 항목과 다릅니다. {path.name}")
    return raw
