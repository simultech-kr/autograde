"""The test-only relay may reconstruct just the pinned examples and inert seat comments."""
from collections import Counter
from pathlib import Path
import json
import sys

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "tests/isolated"))
try:
    import check_ubuntu_class as check
finally:
    sys.path.pop(0)


COURSE = ROOT / "src/autograde/workshops/python_bicycle/instructor"
SOURCES = {name: (COURSE / (name + ".py")).read_bytes() for name in check.SOURCES}
DRIVER = (ROOT / "src/autograde/fixed_stdio_container_driver.py").read_bytes()


def expected(index, suffix):
    code = SOURCES["partial"]
    if suffix != "-":
        code += b"\n# " + suffix.encode() + b"\n"
    return {"main.py": code, "stdin.in": check.INPUTS[index-1], "empty.in": b"", "driver.py": DRIVER,
            "request.json": json.dumps({"language":"python", "stage":"python_first" if index==1 else "run",
                                        "seconds":2}).encode()}


@pytest.mark.parametrize("mode,tag", [("web", "a"*16), ("feedback", "d"*20), ("web", "-")])
@pytest.mark.parametrize("index", range(1, 6))
def test_release_byte_contract(mode, tag, index):
    data = expected(index, tag)
    # The historical relay may only run the original packaged adapter. Check
    # the new one independently, without authorizing it in an older release.
    assert check.oci.DRIVER == "a89e4f144ccd60c89ed257835a69501ae8d8d8431ff4159c801a56b57ef47fba"
    assert check.oci.digest(DRIVER) == "8b0b1e62766984986625102c19b6767b6068f8708e9d669589e9d6ce54d4db31"
    assert check.oci.digest(SOURCES["partial"]) == check.SOURCES["partial"]
    assert check.rebuild(mode, SOURCES, DRIVER, ["partial", tag, str(index), check.oci.fingerprint(data)]) == data


@pytest.mark.parametrize("key", ["main.py", "stdin.in", "empty.in", "driver.py", "request.json", "extra"])
def test_unreviewed_bytes_are_not_permitted(key):
    data = expected(1, "-")
    data[key] = b"not an approved fixture"
    with pytest.raises(ValueError):
        check.rebuild("web", SOURCES, DRIVER, ["partial", "-", "1", check.oci.fingerprint(data)])


@pytest.mark.parametrize("tag", ["a"*20, "x"*16, "0"*15, "b"*16+"\n", "b"*15+" ", "extra\ncode", ""])
def test_rejects_other_nonce_and_non_comments_even_if_the_digest_matches(tag):
    data = expected(2, tag)
    with pytest.raises(ValueError):
        check.rebuild("web", SOURCES, DRIVER, ["partial", tag, "2", check.oci.fingerprint(data)])


@pytest.mark.parametrize("mode", check.NONCE)
def test_all_answer_counts_must_match_even_if_the_number_of_cases_is_correct(mode):
    counts = Counter()
    for i in "12345":
        for name in ("solution", "negative"):
            counts[(name, "-", i)] += 1
        for name in ("solution", "partial"):
            if mode == "web":
                counts[(name, "-", i)] += 1
            for n in range(20):
                counts[(name, ("%x" % n).zfill(check.NONCE[mode]), i)] += 1
    check.validate_runs(mode, counts)
    key = ("partial", "0" * check.NONCE[mode], "5")
    del counts[key]
    with pytest.raises(ValueError):
        check.validate_runs(mode, counts)
    counts[("partial", "e" * check.NONCE[mode], "5")] += 1
    with pytest.raises(ValueError):
        check.validate_runs(mode, counts)



@pytest.mark.parametrize("change", ["ok", "mount", "background", "platform", "id", "label", "missing"])
def test_image_check_before_creating_disposable_class(monkeypatch, change):
    image, runid = "sha256:" + "7" * 64, "e" * 24
    config = {"Labels": {"autograde.qa": runid}}
    details = {"Id": image, "Config": config, "Os": "linux", "Architecture": "amd64"}
    if change == "mount":
        config["Volumes"] = {"/tmp": {}}
    if change == "background":
        config["Healthcheck"] = {"Test": ["CMD", "true"]}
    if change == "platform":
        details["Architecture"] = "arm64"
    if change == "id":
        details["Id"] = "sha256:" + "0" * 64
    if change in {"label", "missing"}:
        config["Labels"] = {"autograde.qa": "other"} if change == "label" else None

    def inspect(cmd, timeout):
        assert cmd == ["docker", "image", "inspect", image]
        return json.dumps([details]).encode()

    monkeypatch.setattr(check.stage.subprocess, "check_output", inspect)
    for marker in (None, runid):
        if change == "ok" or (marker is None and change in {"label", "missing"}):
            check.stage.validate_image(image, runid=marker)
        else:
            with pytest.raises(ValueError):
                check.stage.validate_image(image, runid=marker)

