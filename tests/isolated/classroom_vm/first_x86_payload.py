"""Bind the first classroom exercise to real Ubuntu x86-64 guests on the offline TCG builder."""
from hashlib import sha256
from pathlib import Path
import subprocess

import check_amd_boot as amd
import first_class_payload as common
import fresh_node24 as runtime
from scripts.institution_receiving.receive import _write
from scripts.portal_installer.field_report import image
from scripts.qa_files import _read, _require

HERE = Path(__file__).resolve().parent
ERROR = "AMD64 시험 준비와 입력 지문을 확인하세요."
change = common.change
move = common.move

# Only a disposable, stopped OS template receives packages over the network.
# Test inputs and the backup never enter that container. The QEMU guest host
# is a separate, networkless container and receives the template over stdin.
BUS = r"""set -euo pipefail
export DEBIAN_FRONTEND=noninteractive
test "$(dpkg --print-architecture)" = amd64
apt-get -o Acquire::Retries=2 -o Acquire::http::Timeout=30 -o APT::Update::Error-Mode=any update -qq
apt-get install -q -y --no-install-recommends dbus=1.14.10-4ubuntu4.2
apt-get clean
rm -rf /var/lib/apt/lists/*
test -x /usr/bin/dbus-daemon
test -s /usr/lib/systemd/system/dbus.socket
test -s /usr/lib/systemd/system/dbus.service
"""


def system(work, folder, paths):
    engine = runtime.profile.engine
    token = engine.stamp(work)
    guest, host = engine.Engine(token, "amd64"), engine.Engine(token, "arm64")
    with guest.container(engine.image(work, guest), "bash", "-c", BUS, online=True) as source:
        proc = subprocess.run([*guest.command, "start", "-a", source], env=guest.env, capture_output=True, timeout=900)
        status = guest.inspect("container", source)["State"]
        _require(proc.returncode == status["ExitCode"] == 0 and status["Status"] == "exited",
                 "Ubuntu 시험 이미지의 D-Bus 패키지 설치와 버전을 확인하세요.")
        with engine.machine(host, engine.image(work, host)) as item:
            for path in paths:
                host.docker("cp", str(path), f"{item}:/{path.name}")
            with (folder / "guest.log").open("xb") as log:
                engine.stream(guest, source, host, item, log)
            host.docker("cp", f"{item}:/home/ubuntu/machine/report.raw", str(folder / "report.raw"))


def machine():
    runtime.check_profile()
    # One boot per machine. Never reuse the installed filesystem on the destination.
    files = amd.machine()
    raw = amd.change(files["assemble"], b'for turn in 1 2; do\n    echo "[TCG] cold start $turn"\n    setpriv',
                     b"exec setpriv")
    raw = amd.change(raw, b'    test "$(dd if=report.raw bs=1 skip=$((8192*turn)) count=1 status=none)" = "{"\ndone\n', b'')
    files["assemble"] = amd.change(raw, b"truncate -s 16G system.raw",
                                   b"rm -f root/var/lib/dbus/machine-id root/etc/machine-id\n"
                                   b": >root/etc/machine-id\ntruncate -s 16G system.raw")
    return files


def materials(media, edition):
    _require(edition in common.EDITIONS, ERROR)
    release = common.FIRST_CLASS
    files = common.operations.tools(release=release)
    files.update(common.recovery.tools())
    files[f"Autograde-Portal-{edition}.zip"] = common.operations.reviewed(media, release=release)[edition]
    files[common.installer.NAME] = common.installer.build(release=release)
    files["Autograde-Runtime-amd64.zip"] = common.installer.runtime(media, "amd64")
    guest = change(common.boot_program(edition), "aarch64", "x86_64")
    files["boot_candidate.py"] = change(guest, "arm64", "amd64", 2)
    helper = _read(HERE / "offline_install_guest.py", 32768)
    files["offline_install_guest.py"] = change(helper, "    assert b'\"account_created\": true' in captured",
        """    assert b'"account_created": true' in captured
    with (HOME / ".password").open("xb") as private:
        private.write(password)""")
    for path in (HERE / "first_class_lesson.py", HERE.parents[2] / "scripts/demo_python_class.py",
                 *(HERE.parent / (m + ".py") for m in ("first_class_publications", "institution_capacity",
                      "institution_capacity_export", "python_class_load", "seat_publications"))):
        files[path.name] = _read(path, 128 << 10)
    lesson = change(files["first_class_lesson.py"], "aarch64", "x86_64")
    split = image("arm64").replace("sha256:", 'sha256:"\n         "')
    files["first_class_lesson.py"] = change(lesson, split, image("amd64"))
    for key, body in files.items():
        if key.endswith(".py"):
            compile(body, key, "exec", dont_inherit=True)
    return files


PLATFORM = '''    assert os.uname().machine == "x86_64" and run("dpkg", "--print-architecture") == "amd64"
    assert Path("/sys/devices/system/cpu/online").read_text().strip() == "0-1"
    assert sorted(os.listdir("/sys/class/net")) == ["lo"]
    assert run("/opt/node/bin/node", "--version") == "v24.18.0"
    assert run("/opt/node/bin/node", "-p", "process.arch") == "x64"
    assert run("docker", "version", "--format", "{{.Server.Os}}/{{.Server.Arch}}") == "linux/amd64"
    assert not run("docker", "ps", "-aq") and not run("docker", "image", "ls", "-aq")
    print("[guest] Ubuntu 24.04 x86_64 linux/amd64 v24.18.0 systemd lo 2", flush=True)
    with DISK.open("rb") as disk:'''


def instrument(files):
    """Keep the real installers unchanged. Serialize installation within the TCG harness."""
    candidate = change(files["boot_candidate.py"], "    proc = subprocess.run(args, capture_output=True, stdin=subprocess.DEVNULL, timeout=815)",
        '''    if len(args) >= 4 and args[2] in (INSTALL, RESTORE) and args[3] == "install":
        args = ["/usr/bin/taskset", "-c", "0", *args]
    proc = subprocess.run(args, capture_output=True, stdin=subprocess.DEVNULL, timeout=2100)''')
    candidate = change(candidate, '        raise RuntimeError("Unexpected process exit")',
        '''        print("[diagnostic] exit", proc.returncode, file=sys.stderr)
        for label in ("SIGABRT", "SIGSEGV", "SIGILL", "SIGBUS", "SIGKILL", "SIGTERM", "SIGTRAP",
                      "TimeoutExpired", "CalledProcessError", "ValueError", "RuntimeError", "PermissionError",
                      "ENOSPC", "ENOMEM", "EAGAIN", "next build", "Failed to compile", "out of memory",
                      "Generating static pages", "Creating an optimized production build", "Collecting page data",
                      "Trace/breakpoint trap", "Illegal instruction", "Segmentation fault", "Bus error"):
            if label.encode() in proc.stderr:
                print("[diagnostic]", label, file=sys.stderr)
        raise RuntimeError("Unexpected process exit")''')
    compile(candidate, "boot_candidate.py", "exec", dont_inherit=True)
    return {**files, "boot_candidate.py": candidate}


# The sparse image is assembled under umask 077. Only normalize the
# generated ID inside the sealed disposable guest, before any installation.
GUEST_MACHINE = '''    assert QA_ONLY and os.getuid() == 0 and Path("/dev/vda").stat().st_rdev == Path("/").stat().st_dev
    import stat
    with open("/etc/machine-id", "rb", opener=lambda name, flags: os.open(name, flags | os.O_NOFOLLOW)) as identity:
        info = os.fstat(identity.fileno())
        assert stat.S_ISREG(info.st_mode) and info.st_uid == 0 and info.st_nlink == 1
        assert stat.S_IMODE(info.st_mode) in (0o600, 0o444)
        value = identity.read(34)
        assert len(value) == 33 and value[-1:] == bytes([10]) and int(value[:32], 16)
        os.fchmod(identity.fileno(), 0o444)
    assert run(*USER, "/usr/bin/cat", "/etc/machine-id") == value[:-1].decode("ascii")
'''


def controller(files, prior, edition):
    payload = common.controller(instrument(files), prior, edition)
    # Recovery requires the non-root installer to query systemd over the system bus.
    code = change(payload["controller.py"], '    with DISK.open("rb") as disk:', PLATFORM)
    code = change(code, '    fields = second_host() if PRIOR else first()', '''    assert Path("/run/dbus/system_bus_socket").is_socket()
    assert run(*USER, "/usr/bin/systemctl", "show", "dbus.service", "--property=ActiveState") == "ActiveState=active"
    fields = second_host() if PRIOR else first()''')
    step = "    fields = second_host() if PRIOR else first()"
    code = change(code, step, GUEST_MACHINE + step)
    code = change(code, "timeout=1050", "timeout=4500", 2)
    code = change(code, "timeout=670", "timeout=1400")
    # Gather counts only, never process arguments or the kernel journal.
    code = change(code, '        raise ValueError("Command result " + str(job.returncode))', '''        kernel = subprocess.run(["/usr/bin/dmesg"], capture_output=True, timeout=10)
        if not kernel.returncode:
            print("[diagnostic] oom-kill", kernel.stdout.count(b"oom-kill:"),
                  "segfault", kernel.stdout.count(b"segfault at"), flush=True)
        print("[diagnostic] free MiB", os.statvfs(HOME).f_bavail * os.statvfs(HOME).f_frsize // (1 << 20), flush=True)
        raise ValueError("Command result " + str(job.returncode))''')
    code = change(code, '    fields.update(score=', '    assert not run("docker", "ps", "-aq")\n    fields.update(score=')
    compile(code, "controller.py", "exec", dont_inherit=True)
    payload["controller.py"] = code
    return payload


def observe(work, folder, node, bundle, step):
    folder.mkdir(mode=0o700)
    marker = amd.MARK + sha256(bundle["controller.py"]).hexdigest().encode() + b"\n"
    amd.boot.package(bundle, folder)
    with (folder / "report.raw").open("r+b") as stream:
        stream.truncate(move.LIMIT)
    # The engine copies its writable result back to the host. Keep the
    # initial seal distinct so that no staged input can be overwritten.
    seed = folder / "seed"
    seed.mkdir(mode=0o700)
    (folder / "report.raw").rename(seed / "report.raw")
    files = machine()
    files["node.tgz"] = amd.boot.vm.checked(node, runtime.NODE_PIN, runtime.NODE_SIZE)
    for key, body in files.items():
        _write(folder / key, body)
    paths = [folder / key for key in files] + [folder / "input.tar", seed / "report.raw"]
    def stamps():
        return [sha256(_read(p, 300 << 20)).hexdigest() for p in paths]
    before = stamps()
    print("Ubuntu 24.04 AMD64", folder / "guest.log", flush=True)
    system(work, folder, paths)
    _require(stamps() == before and set(folder.iterdir()) ==
             set(paths[:-1]) | {seed, folder / "report.raw", folder / "guest.log"}, ERROR)
    from first_x86_verify import compact, decode
    disk = _read(folder / "report.raw", move.LIMIT)
    log = _read(folder / "guest.log", 2 << 20)
    evidence = dict(raw=disk[8192:16384].rstrip(b"\0").decode(), serial=compact(log.decode()))
    row = decode(evidence, step)
    _require("[field] program-" + sha256(bundle["controller.py"]).hexdigest() in evidence["serial"].splitlines(), ERROR)
    transfer = disk[move.OFFSET:move.OFFSET + row.get("length", 0)]
    _require(disk == marker.ljust(8192, b"\0") + evidence["raw"].encode().ljust(move.OFFSET - 8192, b"\0")
             + transfer.ljust(move.LIMIT - move.OFFSET, b"\0")
             and (step or sha256(transfer).hexdigest() == row["transfer"]), ERROR)
    return evidence, row, transfer, sha256(log).hexdigest()
