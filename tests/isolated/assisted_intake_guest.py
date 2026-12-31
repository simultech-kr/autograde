"""Exercise the copyable commands as printed, using only the synthetic delivery."""
from hashlib import file_digest
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import platform
import subprocess
import sys


class Commands(HTMLParser):
    def __init__(self):
        super().__init__()
        self.blocks = []
        self.current = None

    def handle_starttag(self, tag, attrs):
        if tag == "pre":
            assert self.current is None
            self.current = ""

    def handle_data(self, data):
        if self.current is not None:
            self.current += data

    def handle_endtag(self, tag):
        if tag == "pre":
            self.blocks.append(self.current)
            self.current = None


def digest(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def probe(folder, arch):
    assert not sys.flags.optimize and sys.flags.isolated and sys.flags.no_site and os.getuid() != 0
    mac = arch == "macos"
    if mac:
        assert sys.platform == "darwin" and platform.machine() == "arm64"
    else:
        assert platform.freedesktop_os_release()["VERSION_ID"] == "24.04" and os.getuid() == 1000
        # Docker Desktop exposes down tunnel devices in an isolated namespace.
        # Verify the only enabled interface and both route tables.
        links = [p for p in Path("/sys/class/net").iterdir() if p.is_dir()]
        assert [p.name for p in links if int((p / "flags").read_text(), 16) & 1] == ["lo"]
        assert all((p / "operstate").read_text().strip() == "down" for p in links if p.name != "lo")
        assert len(Path("/proc/net/route").read_text().splitlines()) == 1
        assert all(r.split()[-1] == "lo" for r in Path("/proc/net/ipv6_route").read_text().splitlines())
        assert not Path("/var/run/docker.sock").exists()
        assert platform.machine() == {"arm64": "aarch64", "amd64": "x86_64"}[arch]
    pin = (folder / "test.pin").read_text(encoding="ascii")
    wrong = pin[:7] + ("A" if pin[7] != "A" else "B") + pin[8:]
    desk = folder / "desk"
    page = Commands()
    page.feed((desk / "START.html").read_text())
    page.close()
    assert len(page.blocks) == 8
    sums = digest(desk / "SHA256SUMS")
    assert sums == (folder / "test.sums").read_text(encoding="ascii")
    manifest = json.loads((desk / "delivery.json").read_bytes())
    items = {item["name"]: item["sha256"] for item in manifest["artifacts"]}

    def run(command, inputs=(), *, expected=0):
        env = dict(HOME=str(folder), LANG="en_US.UTF-8" if mac else "C.UTF-8",
                   PATH=str(Path(sys.executable).parent) + ":/usr/bin:/bin")
        trial = subprocess.run(["/bin/bash", "--noprofile", "--norc", "-c", command], env=env,
                               input="".join(str(s) + "\n" for s in inputs).encode(), cwd=desk,
                               timeout=90, capture_output=True)
        assert trial.returncode == expected and not trial.stderr, ("handoff command", trial.returncode)
        return trial.stdout.decode()

    hash_cmd, list_cmd = page.blocks[2:4] if mac else page.blocks[:2]
    assert run(hash_cmd).split()[0] == sums
    assert run(list_cmd).count(": OK") == 3
    summary = {}
    common = "Autograde-Portal-Maintenance-6927bcf50145"
    for edition, fresh, command in zip(("standard", "google"), page.blocks[4:6], page.blocks[6:], strict=True):
        package = folder / ("incoming " + edition)
        dest = folder / ("준비 폴더 " + edition)
        original = {p.name: digest(p) for p in package.iterdir()}
        assert len(original) == 4
        rejected = run(command, (package, wrong, dest), expected=1)
        assert not dest.exists() and wrong not in rejected and str(folder) not in rejected
        confirmed = run(command, (package, pin, dest))
        assert confirmed.count("확인 완료") == 2 and dest.is_dir()
        assert all(not f.is_symlink() and not f.stat().st_mode & 0o077 for f in (dest, *dest.rglob("*")))
        files = [p for p in dest.rglob("*") if p.is_file()]
        assert len(files) == 5
        server = f"Autograde-Portal-{edition}.zip"
        setup = dest / "Autograde-Portal-Review-6927bcf50145/candidate/portal" / server
        assert digest(setup) == original[server] == items[server] and original[common + ".zip"] == items[common + ".zip"]
        for name in ("Mac.html", "START.html"):
            guide = (dest / common / name).read_text()
            assert "$media/" + str(setup.relative_to(dest)) in guide and "$media/" + common in guide
        initial = folder / ("첫 설치 " + edition)
        declined = run(fresh, (package, wrong, initial), expected=1)
        assert not initial.exists() and wrong not in declined and str(folder) not in declined
        ready = run(fresh, (package, pin, initial))
        count = 499 if edition == "standard" else 500
        install = initial / "Autograde-Institution-Python"
        assert ready.count("확인 완료") == 2 and str(count) in ready and "START-HERE.md" in ready
        assert list(initial.iterdir()) == [install] and (install / "START-HERE.md").is_file()
        assert all(not f.is_symlink() and not f.stat().st_mode & 0o077 for f in (initial, *initial.rglob("*")))
        sums_file = install / "SHA256SUMS"
        recorded = {s.split("  ", 1)[1]: s.split("  ", 1)[0] for s in sums_file.read_text().splitlines()}
        assert len(recorded) == count - 1
        source = {p.relative_to(install).as_posix(): digest(p) for p in install.rglob("*") if p.is_file()}
        assert source == dict(recorded, SHA256SUMS=digest(sums_file))
        run(fresh, (package, pin, initial), expected=1)
        assert source == {p.relative_to(install).as_posix(): digest(p) for p in install.rglob("*") if p.is_file()}
        before = {p: digest(p) for p in files}
        run(command, (package, pin, dest), expected=1)
        assert {p: digest(p) for p in dest.rglob("*") if p.is_file()} == before
        assert {p.name: digest(p) for p in package.iterdir()} == original
        summary[edition] = dict(server_sha256=digest(setup), updater_sha256=digest(
            dest / common / "Autograde-Update-6927bcf50145.pyz"), prepared_files=len(files),
            initial_files=count, initial_manifest=digest(sums_file), guide_commands=True, original_unchanged=True, wrong_fingerprint_refused=True, overwrite_refused=True)
    return dict(arch=arch, machine=platform.machine(), release=platform.mac_ver()[0] if mac else "24.04",
                python=platform.python_version(), desk_sha256=sums, editions=summary, synthetic=True, installed=False,
                institutional_approval=False, production_approved=False)


if __name__ == "__main__":
    print(json.dumps(probe(Path.cwd(), sys.argv[1]), sort_keys=True))
