"""Rebind the reviewed two-wave capacity probe to the .62 Classroom installer."""
from hashlib import sha256
import json

from scripts import build_classroom62 as room
from scripts.qa_files import _require


def _replace(source, before, after):
    _require(source.count(before) == 1, "Review the Ubuntu capacity driver before rebinding")
    return source.replace(before, after)


def capacity_drivers():
    # first_class.capacity_driver(62) belongs to a different, update-only test.
    # Reuse the complete, checked native probe with the two CPU adaptations.
    from scripts.build_station61 import capacity_drivers as previous

    files = previous()
    poll = "tests/isolated/refresh_capacity.py"
    setup = "tests/isolated/check_capacity_release.py"
    _require(sha256(files[poll]).hexdigest() == "c69e0420f432968fa69b7489bbdf84d5fc27f9fd875ae24e327479ec0d37e890"
             and sha256(files[setup]).hexdigest() == "19d86a1b85bb0bc83202713113655750c5a8256ebab3824ecfae4820b40f9e89",
             "Review the native Ubuntu pressure probe")
    # Never expose the old VM-only CLI. The station owns the lock and the private paths.
    driver = files[poll].split(b"\ndef main():", 1)[0]
    driver = _replace(driver, b"import ide_release as spec", b"import receipt_install as spec")
    driver = _replace(driver, b"Ubuntu ARM64 guest only. Measure publication-to-HTTPS lag for both .61 waves.",
                      b"Measure publication-to-HTTPS lag for both .62 classroom waves.")
    files[poll] = driver
    # The outer station has already authenticated the complete ZIP and retained
    # its three server members. Recheck the compact before importing its wheel.
    probe = files[setup].split(b"\ndef main():", 1)[0]
    start = probe.index(b'    name = f"Autograde-Server-')
    end = probe.index(b"    with ZipFile(BytesIO(compact))", start)
    probe = _replace(probe, probe[start:end], b'''    name = f"Autograde-Compact-{edition}-{target}.zip"
    sums = _read(ROOT / "docs/testing/assets/compact62/SHA256SUMS", 4096)
    if sha256(sums).hexdigest() != release.SUMS_PIN:
        raise ValueError("Wrong compact inventory")
    compact = _read(media / "server" / name, 160 << 20)
    if f"{sha256(compact).hexdigest()}  {name}" not in sums.decode("ascii").splitlines():
        raise ValueError("Unexpected classroom compact")
''')
    probe = _replace(probe, b"selected = account.inputs(media, stage, number, edition, target)",
                     b"from scripts.station62_trial import inputs\n"
                     b"        selected = inputs(media, stage, number, edition, target)")
    listing = room.common.checked(room.DELIVERY, room.DELIVERY_PIN, 16 << 10)
    pins = {row["name"]: row["sha256"] for row in json.loads(listing)["artifacts"] if "-ubuntu-" in row["name"]}
    _require(set(pins) == {room.filename(f"ubuntu-{cpu}", ed)
                           for cpu in ("amd64", "arm64") for ed in room.EDITIONS}, "Review classroom delivery pins")
    probe = _replace(probe, b'TARGET = "macos-arm64"', b"TARGET = None\nCLASSROOMS = " + repr(pins).encode("ascii"))
    probe = _replace(probe, b'spec.DELIVERIES[f"Autograde-Server-{spec.VERSION}-{edition}-{target}.zip"]',
                     b'CLASSROOMS[f"Autograde-Classroom-{spec.VERSION}-{edition}-{target}.zip"]')
    files[setup] = probe
    for name, source in files.items():
        compile(source, name, "exec")
    return files
