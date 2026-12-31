"""Invoked only by check-x86.sh inside its offline, unprivileged amd64 container."""
from hashlib import file_digest
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from zipfile import ZipFile


def digest(path):
    with path.open("rb") as source:
        return file_digest(source, "sha256").hexdigest()


def invoke(entry, *args, rejected=False):
    result = subprocess.run([sys.executable, "-ISB", entry, *args], timeout=120,
                            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, encoding="utf-8")
    if result.returncode != int(rejected) or "Traceback" in result.stdout:
        raise RuntimeError(f"{entry.name} exited {result.returncode}: {result.stdout[:1000]}")
    return result.stdout


def room_name(names):
    """Validate the entire transfer layout, including both edition/CPU pairings."""
    roots = {name.split("/")[0] for name in names if name != "__main__.py"}
    assert len(roots) == 1
    top = roots.pop()
    assert re.fullmatch(r"Autograde-Ubuntu-Field-R10\.49\.(?:38|39|40|41|44|45|46|48|49|50)", top)
    files = {"check-lab.py", "README.md", "START.html", "RESULTS.html", "SHA256SUMS"}
    for cpu in ("amd64", "arm64"):
        files.update({f"{cpu}/{top}-{cpu}.zip", f"{cpu}/README.md", f"{cpu}/START.html"})
        files.update(f"offline/{edition}/ubuntu-{cpu}.zip" for edition in ("standard", "google"))
    expected = {"__main__.py"} | {f"{top}/{name}" for name in files}
    assert set(names) == expected and len(names) == len(expected)
    return top


def clean():
    assert not any(Path.home().glob("autograde-test-*"))
    assert not any(Path("/tmp").glob("autograde-lab-*"))


def exercise(entry, edition, wheels, version):
    # The outer CLI defaults to verification. It invokes prepare.pyz --verify-only.
    label = {"standard": "표준판", "google": "Google 연동판"}[edition]
    checked = invoke(entry, "--edition", edition)
    print(checked, end="")
    assert "아직 서버와 채점기를 실행하지 않았습니다." in checked
    assert "결과 폴더" not in checked
    clean()
    refused = invoke(entry, "--edition", edition, "--rehearse", "--workers", "4", rejected=True)
    for result in (checked, refused):
        assert f"amd64 · {version} · {label}" in result, result
        assert f"파일 확인 완료 · Python {wheels}개 · npm 68개" in result, result
    prefix = Path.home() / f"autograde-test-{version.split('.')[-1]}-{edition}-"
    assert f"모의 학생 20명 · 채점 작업자 4개 · 결과 폴더 {prefix}" in refused, refused
    assert "컨테이너 밖의 Ubuntu 시험 장비에서 실행하세요." in refused, refused
    clean()
    print(f"{entry.name} {edition} verification OK · rehearsal blocked inside Docker")


def main(trusted):
    if not __debug__ or not sys.flags.isolated or not Path("/.dockerenv").is_file():
        raise RuntimeError("Run with check-x86.sh")
    os.umask(0o077)
    release = platform.freedesktop_os_release()
    assert (release["ID"], release["VERSION_ID"]) == ("ubuntu", "24.04")
    assert platform.machine() == "x86_64" and sys.version_info[:2] == (3, 12)
    assert os.geteuid() == 1000 and not Path("/var/run/docker.sock").exists()
    # Docker Desktop can expose dormant tunnel devices even with --network none.
    # Check actual interfaces, routes and state rather than counting sysfs files.
    devices = {line.split(":")[0].strip() for line in Path("/proc/net/dev").read_text().splitlines()[2:]}
    assert "lo" in devices
    for name in devices - {"lo"}:
        assert (Path("/sys/class/net") / name / "operstate").read_text().strip() == "down"
    assert not Path("/proc/net/route").read_text().splitlines()[1:]
    assert all(line.split()[-1] == "lo" for line in Path("/proc/net/ipv6_route").read_text().splitlines())
    print(release["PRETTY_NAME"], platform.machine(), platform.python_version(), "uid 1000 · offline")
    with TemporaryDirectory() as folder:
        work = Path(folder)
        archive = work / "room.zip"
        with archive.open("xb") as out:
            shutil.copyfileobj(sys.stdin.buffer, out, 1 << 20)
        assert digest(archive) == trusted
        print("Verified room SHA-256", trusted)
        with ZipFile(archive) as z:
            top = room_name(z.namelist())
            z.extractall(work)
        root = work / top
        version = top.split("-")[-1]
        sums = (root / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
        assert len(sums) == 14
        actual = {str(item.relative_to(root)): digest(item) for item in root.rglob("*")
                  if item.is_file() and item.name != "SHA256SUMS"}
        assert actual == {name: pin for pin, name in (row.split("  ") for row in sums)}
        print("Verified all 14 extracted files")
        kit = work / "kit"
        with ZipFile(root / "amd64" / (top + "-amd64.zip")) as payload:
            payload.extractall(kit)
        for edition, wheels in (("standard", 17), ("google", 25)):
            exercise(archive, edition, wheels, version)
            exercise(root / "check-lab.py", edition, wheels, version)
            bundle = root / "offline" / edition / "ubuntu-amd64.zip"
            result = json.loads(invoke(kit / "prepare.pyz", "--verify-only", "--edition", edition, "--bundle", bundle))
            assert result == dict(target="ubuntu-amd64", edition=edition, release=version,
                                  sha256=digest(bundle), wheels=wheels, npm_tarballs=68,
                                  mode="verify-only", production_approved=False)
            print(json.dumps(result, sort_keys=True))
        swapped = root / "offline/google/ubuntu-amd64.zip"
        mismatch = invoke(kit / "prepare.pyz", "--verify-only", "--edition", "standard",
                          "--bundle", swapped, rejected=True)
        assert "SHA-256 불일치" in mismatch, mismatch
        print("Rejected Google bundle in standard edition")
    print("OK · 4 offline checks, 4 guarded refusals, 2 verified payloads · no live grading")


if __name__ == "__main__":
    main(sys.argv[1])
