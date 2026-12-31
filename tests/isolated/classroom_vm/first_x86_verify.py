"""Validate the two independent QEMU first-class hosts without starting a guest.

The guest report and console are untrusted. Only the closed event sequence and
canonical, field-checked receipts may cross into the retained test records.
"""
from datetime import datetime, timezone
from hashlib import sha256
import json
import re
from types import SimpleNamespace

from first_class_payload import EDITIONS, EVENTS, FIRST_CLASS, PROFILE, installer, lesson, move
from scripts.portal_installer import emergency
from scripts.portal_installer.field_report import image
from scripts.qa_files import _require
from scripts.ubuntu_boot.reboot_check import encode

ERROR = "Ubuntu AMD64의 기동, 복원 기록과 재제출 점수를 확인하세요."
GUEST = "[guest] Ubuntu 24.04 x86_64 linux/amd64 v24.18.0 systemd lo 2"
TCG = "[TCG] disk prepared"
QEMU = "QEMU emulator version 8.2.2"
END = "reboot: Power down"
PHASES = {"checked-source": "source", "sealed": "reserve", "rehearsed": "rehearse",
          "restored": "restore", "verified": "verify"}
COUNTS = dict(published=1, results=1, receipts=1)


def _check(ok):
    _require(ok, ERROR)


def _digest(doc):
    return sha256(encode(doc)).hexdigest()


def _source(doc):
    transfer, publication = doc["transfer"], doc["publications"]
    _check(set(publication) == set(emergency.review.GROUPS) and all(map(emergency.pin, publication.values())))
    config = transfer["installation"]
    edition = config["edition"]
    _check(edition in EDITIONS)
    # Bind the manifest, runner image and installation path as well as the CPU
    # label. Relabelling an ARM source report must not satisfy this transcript.
    key = PROFILE.manifests[edition]
    configuration = emergency.check.digest([f"/home/ubuntu/server-{edition}", "classroom-" + key[:16],
                                              key, image("amd64"), False])
    values = {k: transfer[k] for k in ("archive", "source_check", "content", "origin")}
    _check(all(map(emergency.pin, values.values())))
    installation = dict(release=FIRST_CLASS, cpu="amd64", edition=edition, rubrics=False, configuration=configuration)
    expected = dict(schema=1, phase="source", installation=installation, machine=values["origin"],
                    counts=COUNTS, production_approved=False, **values)
    _check(encode(doc) == encode(dict(version=2, transfer=expected, publications=publication)))
    return edition


def _recovery(doc, phase):
    # Check the single-host schema before any receipt is saved, even when a
    # replacement VM has not yet been started. The two chains are joined below.
    snapshot, when = doc["snapshot_id"], doc["created_at"]
    _check(re.fullmatch(r"[0-9]{8}T[0-9]{6}Z-[0-9a-f]{12}", snapshot)
           and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,6})?Z", when)
           and datetime.strptime(snapshot[:16], "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
           <= datetime.fromisoformat(when))
    pins = {k: doc[k] for k in ("archive_sha256", "source_sha256", "closure_sha256", "previous_sha256",
                                "origin", "machine")}
    _check(all(map(emergency.pin, pins.values())) and doc["edition"] in EDITIONS)
    action = "restore" if phase == "verify" else phase
    expected = dict(schema="autograde.emergency.v1", phase=action, release=FIRST_CLASS, edition=doc["edition"],
                    cpu="amd64", snapshot_id=snapshot, created_at=when, counts=COUNTS, production_approved=False,
                    access_review_confirmed=action == "restore", **pins)
    _check(encode(doc) == encode(expected))
    return doc["edition"]


def _console(serial):
    _check(type(serial) is str and 0 < len(serial) <= 65536 and serial.endswith("\n"))
    lines = serial.replace("\r\n", "\n").split("\n")[:-1]
    _check(lines[0] == TCG and re.fullmatch(re.escape(QEMU) + r"(?: \(Debian 1:8\.2\.2\+ds-0ubuntu1\.[0-9]+\))?",
                                           lines[1]))
    if lines[2] == "Copyright (c) 2003-2023 Fabrice Bellard and the QEMU Project developers":
        del lines[2]
    _check(lines[2] == GUEST and re.fullmatch(r"\[field\] program-[0-9a-f]{64}", lines[3])
           and re.fullmatch(r"(?:\[ *[0-9]{1,6}\.[0-9]{6}\] )?reboot: Power down", lines[-1]))
    lines[1], lines[-1] = QEMU, END
    step = 0 if lines[4] == "[boot] installing" else 1
    it = iter(lines[4:])
    docs, editions = {}, set()
    for event in EVENTS[step]:
        line = next(it)
        if event == "blocked-reserve" and re.fullmatch(r"Waiting for the offline clock ([0-9]{1,2}|1[01][0-9]|120)", line):
            line = next(it)
        if event.startswith("graded-"):
            edition, = [name for name in EDITIONS if line == "[lesson] " + encode(lesson(name, step))[:-1].decode()]
            editions.add(edition)
            line = next(it)
        if event in PHASES:
            phase = PHASES[event]
            tag = "[report]" if phase == "source" else "[recovery]"
            doc = json.loads(line.split(" ", 3)[3])
            _check(type(doc) is dict and line == f"{tag} {phase} {_digest(doc)} {encode(doc)[:-1].decode()}")
            editions.add(_source(doc) if phase == "source" else _recovery(doc, phase))
            docs[phase] = doc
            line = next(it)
        _check(line == "[boot] " + event)
    proof = next(it)
    _check(re.fullmatch(r"\[boot\] proof-[0-9a-f]{64}", proof) and list(it) == [END] and len(editions) == 1)
    return SimpleNamespace(serial="\n".join(lines) + "\n", step=step, edition=editions.pop(), docs=docs,
                           program=lines[3].split("-")[1], proof=proof.split("-")[1])


def _parse(serial):
    try:
        return _console(serial)
    except (IndexError, KeyError, AttributeError, StopIteration, RecursionError, TypeError, ValueError):
        raise ValueError(ERROR) from None


def compact(serial):
    """Discard approved QEMU boilerplate. Reject unknown lines instead of archiving them."""
    return _parse(serial).serial


def _read(evidence, step):
    _check(type(step) is int and step in (0, 1) and type(evidence) is dict and set(evidence) == {"raw", "serial"})
    host = _parse(evidence["serial"])
    raw = evidence["raw"]
    _check(host.step == step and type(raw) is str and 0 < len(raw) < 8192
           and sha256(raw.encode()).hexdigest() == host.proof)
    try:
        row = json.loads(raw)
    except (RecursionError, ValueError):
        raise ValueError(ERROR) from None
    fields = {"boot", "cert", "machine", "transfer"} | (set() if step else {"archive", "proof"})
    _check(type(row) is dict and set(row) == fields | {"docker", "systemd", "score",
                                                     "checked_receipts" if step else "length"}
           and all(emergency.pin(row[key]) for key in fields)
           and type(row["docker"]) is str and re.fullmatch(r"[0-9]{1,3}\.[0-9]{1,3}\.[0-9]{1,3}", row["docker"])
           and type(row["systemd"]) is int and row["systemd"] == 255
           and type(row["score"]) is int and row["score"] == (100, 60)[step]
           and raw.encode() + b"\n" == encode(row))
    if step:
        _check(type(row["checked_receipts"]) is int and row["checked_receipts"] == 2)
        rehearsal, restore = host.docs["rehearse"], host.docs["restore"]
        _check(restore == host.docs["verify"] and restore["previous_sha256"] == _digest(rehearsal)
               and restore["machine"] != restore["origin"])
    else:
        source, reserve = host.docs["source"], host.docs["reserve"]
        _check(type(row["length"]) is int and 0 < row["length"] < move.LIMIT - move.OFFSET
               and row["archive"] == source["transfer"]["archive"] == reserve["archive_sha256"]
               and row["proof"] == _digest(source) == reserve["previous_sha256"] == reserve["source_sha256"]
               and source["transfer"]["origin"] == reserve["origin"] == reserve["machine"])
    return row, host


def decode(evidence, step):
    return _read(evidence, step)[0]


def verify(edition, evidence, inputs):
    """Require two distinct clean boots, one sealed handoff, and five linked receipts."""
    _check(edition in EDITIONS and type(evidence) is list and len(evidence) == 2
           and type(inputs) is list and len(inputs) == 2)
    (a, original), (b, target) = [_read(row, i) for i, row in enumerate(evidence)]
    _check(original.edition == target.edition == edition and a["transfer"] == b["transfer"]
           and a["docker"] == b["docker"] and all(a[key] != b[key] for key in ("boot", "cert", "machine")))
    for pins, host in zip(inputs, (original, target), strict=True):
        _check(type(pins) is dict and all(map(emergency.pin, pins.values()))
               and pins.get("controller.py") == host.program and pins.get(installer.NAME) == PROFILE.installer
               and pins.get(f"Autograde-Portal-{edition}.zip") == PROFILE.archives[edition]
               and pins.get("Autograde-Runtime-amd64.zip") == installer.PINS["amd64"]
               and "Autograde-Runtime-arm64.zip" not in pins and "transfer.tar.gz" not in pins)
    _check(original.program != target.program and {**inputs[0], "controller.py": target.program} == inputs[1])
    docs = {**original.docs, **target.docs}
    reports = {phase: _digest(doc) for phase, doc in docs.items()}
    reserve = docs["reserve"]
    # Rebuild each receipt from the original backup, its ledger and its predecessor.
    for phase, previous in (("reserve", "source"), ("rehearse", "reserve"), ("restore", "rehearse")):
        machine = reserve["origin"] if phase == "reserve" else docs["rehearse"]["machine"]
        expected = emergency.record(phase, docs["source"], reserve, reports["source"], reserve["closure_sha256"],
                                    machine, reports[previous])
        _check(encode(docs[phase]) == encode(dict(expected, release=FIRST_CLASS)))
    return dict(passed=True, synthetic=True, production_approved=False, physical_server_verified=False,
                actual_google_signin=False, edition=edition, release=FIRST_CLASS, guests=2,
                source_data_transferred=False, simulated_access_review=True, source_manifest=PROFILE.manifests[edition],
                system="Ubuntu 24.04 AMD64", interfaces=["lo"], distinct_machines=True, distinct_certificates=True,
                emulated=True, arch="amd64", node="v24.18.0", vcpus=2, qemu="8.2.2",
                docker=a["docker"], systemd=a["systemd"], verified_receipts=b["checked_receipts"],
                admin_resumed=True, pending_start_refused=True, previous_best=100, current=60,
                steps=EVENTS, inputs=inputs, reports=reports,
                evidence=[dict(raw=row["raw"], serial=host.serial)
                          for row, host in zip(evidence, (original, target), strict=True)])
