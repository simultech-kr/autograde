"""Private pipe from the Mac instructor app to one disposable loopback classroom."""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import runpy
import select
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import threading

TEACHER = "b8a046a7083e5383cbcb812478d4acd20c4405d456edc09d329d2fb3508fdd51"
IDE = "180b023866c7393dc9c0144e45bd7604453223de8c527c4b204e5b44f5825096"
CDHASH = "9c24f4642936a706a1388c8b5146cf86fc85fbc490269cc99e7edfa4102e16bb"
IMAGE = "docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6"
TOPICS = {"studio", "signal", "route", "votes"}
APP = "Autograde IDE.app"


class Failure(Exception):
    pass


def require(condition, reason):
    if not condition:
        raise Failure(reason)


def private_folder(path):
    path.mkdir(mode=0o700, exist_ok=True)
    mode = path.lstat()
    require(path.resolve() == path and stat.S_ISDIR(mode.st_mode) and mode.st_uid == os.getuid()
            and mode.st_mode & 0o077 == 0, "cache")


@contextlib.contextmanager
def exclusive(base):
    private_folder(base)
    with contextlib.ExitStack() as stack:
        descriptor = os.open(base, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
        stack.callback(os.close, descriptor)
        try:
            fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Failure("busy") from error
        yield


def unpack(archive, directory, expected):
    # Verify the exact copy passed to ditto, including when the app runs from a read-only volume.
    require(not archive.is_symlink() and archive.is_file() and 0 < archive.stat().st_size < 700 << 20,
            "package")
    copy = directory / "source.zip"
    with archive.open("rb") as source, copy.open("xb+") as target:
        shutil.copyfileobj(source, target)
        target.seek(0)
        require(hashlib.file_digest(target, "sha256").hexdigest() == expected, "package")
    subprocess.run(["/usr/bin/ditto", "-x", "-k", copy, directory], check=True, timeout=420,
                   stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL)
    copy.unlink()


def verify_app(app):
    require(app.is_dir() and app.resolve() == app, "ide")
    meta = subprocess.run(["/usr/bin/codesign", "--display", "--verbose=4", app],
                          capture_output=True, timeout=15, stdin=subprocess.DEVNULL)
    require(meta.returncode == 0 and ("CandidateCDHashFull sha256=" + CDHASH).encode() in meta.stderr.splitlines(), "ide")
    check = subprocess.run(["/usr/bin/codesign", "--verify", "--deep", "--strict", app],
                           capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
    require(check.returncode == 0, "ide")


def publish_new(candidate, app):
    if sys.platform != "darwin":  # Test fixtures on non-Mac CI
        require(not os.path.lexists(app), "busy")
        os.rename(candidate, app)
        return
    # Apple's RENAME_EXCL also protects an empty directory created at the last instant.
    import ctypes
    rename = ctypes.CDLL(None).renamex_np
    rename.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint)
    rename.restype = ctypes.c_int
    if rename(os.fsencode(candidate), os.fsencode(app), 0x00000004) != 0:
        raise Failure("busy" if os.path.lexists(app) else "cache")


def install(resources, cache, notify):
    folder = cache / CDHASH
    private_folder(folder)
    app = folder / APP
    if not os.path.lexists(app):
        notify("install")
        with tempfile.TemporaryDirectory(dir=folder, prefix=".new-") as temp:
            unpack(resources / "IDE.zip", Path(temp), IDE)
            candidate = Path(temp) / APP
            verify_app(candidate)
            require(not os.path.lexists(app), "busy")
            publish_new(candidate, app)
    notify("signature")
    verify_app(app)
    return app


def pin_engine():
    # A change of Docker's default context must not redirect this class after
    # preflight. Only the class process and its grading children see this setting.
    try:
        host = subprocess.run(
            ["docker", "context", "inspect", "--format", "{{.Endpoints.docker.Host}}"],
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            check=True, text=True, timeout=10).stdout.strip()
        home = Path(pwd.getpwuid(os.getuid()).pw_dir)
        sockets = {home / ".docker/run/docker.sock", Path("/var/run/docker.sock"),
                   Path("/private/var/run/docker.sock")}
        require(host in {"unix://" + str(path) for path in sockets}, "prepare")
        require(Path(host.removeprefix("unix://")).is_socket(), "prepare")
    except (OSError, KeyError, subprocess.SubprocessError, UnicodeError) as exc:
        raise Failure("prepare") from exc
    os.environ.pop("DOCKER_CONTEXT", None)
    os.environ["DOCKER_HOST"] = host


def prepare(server):
    pin_engine()
    job = server / "scripts/prepare-python-demo.command"
    try:
        result = subprocess.run([job, "--prepare-only"], cwd=server, timeout=420,
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                stderr=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as error:
        raise Failure("timeout") from error
    require(result.returncode == 0, "prepare")
    pin = server / "build/python-class-demo/image.txt"
    require(pin.read_text(encoding="ascii").strip() == IMAGE, "image")
    packages = server / ".venv/lib/python3.12/site-packages"
    require(packages.is_dir() and packages.resolve() == packages, "prepare")
    # This process starts with -I -B -S. No local checkout, global site or .pth hooks.
    sys.path[:0] = [str(server / "scripts"), str(packages)]


class Channel:
    """No course URL in the shell arguments, diagnostics, preferences or log."""
    def __init__(self, output, *, library=False, browser=False):
        self.output = output
        self.detached = False
        self.buffer = b""
        self.library = library
        self.browser = browser
        self.sending = threading.Lock()

    def send(self, event, **fields):
        if self.detached:
            return
        try:
            with self.sending:
                print(json.dumps(dict(event=event, **fields), separators=(",", ":")), file=self.output, flush=True)
        except OSError:
            self.detached = True

    def read(self, seconds=0):
        if self.detached:
            return "detached"
        if b"\n" not in self.buffer and select.select([0], [], [], seconds)[0]:
            data = os.read(0, 128)
            if not data or len(self.buffer) + len(data) > 256:
                self.detached = True
                return "detached"
            self.buffer += data
        if b"\n" in self.buffer:
            line, self.buffer = self.buffer.split(b"\n", 1)
            if line == b"finish":
                return "finish"
        return None


def wait_for_close(channel, lesson):
    while not lesson.ended.is_set():
        command = channel.read(.25)
        if command == "detached":
            break
        if command == "finish":
            code, _ = lesson.invoke("/finish")
            if code == 409:
                channel.send("seatOpen")
            elif code not in (200, 410, 507):
                raise Failure("finish")


def native_text(content, *, library=False):
    # Only presentation copy changes. Keep the original signed teaching inputs untouched.
    if library:
        replacements = (
            ('<div id="emptyLessons"', """<section class="note" id="personal" hidden>
<div class="actions"><strong id="libraryStatus" role="status"></strong>
<a id="privateDrafts" target="_blank" rel="noopener noreferrer">비공개 초안 열기 ↗</a></div>
<p class="muted">과제 편집 화면에서 저장한 내용과 정답을 이 Mac에 보관합니다. 삭제한 과제는 보관함에서도 사라집니다.
다음 수업에서 일정을 확인하고 다시 검증해야 공개할 수 있습니다.</p></section>
<div id="emptyLessons" """.rstrip()),
            ("$('end').disabled=busy;", """$('end').disabled=busy;
  $('personal').hidden=!data.library;
  if(data.library) {
    $('privateDrafts').href=data.course+'/instructor/assignments?visibility=draft';
    text('libraryStatus',data.library.problem?'보관 실패 · 저장 공간과 파일 위치를 확인한 뒤 다시 저장하세요.':
         '내 과제 이어 쓰기 · '+data.library.count+'개 보관 중');
    $('libraryStatus').className=data.library.problem?'warn':'ok';
  }"""),
            ("종료하면 작성 중인 코드, 과제와 초안, 모의 학생의 제출 기록이 삭제됩니다. 필요한 파일을 먼저 받으세요.",
             "편집 화면에서 먼저 저장하세요. 직접 저장한 과제와 정답은 이 Mac에 남습니다. 미저장 입력, 학생 코드와 점수는 삭제됩니다."),
            ("else if(error.message==='409')text('message',action==='finish'?",
             "else if(action==='finish'&&error.message==='507')text('message','과제를 보관하지 못해 수업을 유지합니다. 파일 위치와 저장 공간을 확인하고 다시 종료하세요.');"
             "else if(error.message==='409')text('message',action==='finish'?"),
            ("$('app').remove();", "$('personal').remove();$('app').remove();"),
        )
        for before, after in replacements:
            require(content.count(before.encode()) == 1, "package")
            content = content.replace(before.encode(), after.encode())
    return content.replace("실행 중인 Mac 터미널에서 R을 입력하고 Enter를 누르세요.".encode(),
                           "Autograde Class 앱에서 ‘교수자 화면 열기’를 누르세요.".encode()).replace(
        "터미널에서 시연이 실행 중인지 확인하세요.".encode(),
        "Autograde Class 앱에서 수업이 진행 중인지 확인하세요.".encode()).replace(
        "text('launch',active?'시연 IDE 실행 중':".encode(),
        "text('launch',data.seat==='starting'?'시연 IDE 준비 중':active?'시연 IDE 실행 중':".encode())


def use_native_instructions(*, library=False):
    import python_demo_console as console

    class ClassWindowHandler(console.ConsoleHandler):
        def reply(self, status, content=None, *, nonce=None):
            if nonce is not None and status == 200:
                content = native_text(content, library=library)
            return super().reply(status, content, nonce=nonce)
    # The interpreter is dedicated to one local course. The original handler owns
    # the request checks, nonce, no-store headers and all JSON responses.
    console.ConsoleHandler = ClassWindowHandler


def library_path():
    home = Path.home()
    support = home / "Library/Application Support"
    try:
        require(home.is_absolute() and home.resolve() == home and support.resolve() == support, "library")
        support.mkdir(mode=0o700, exist_ok=True)
        root = support / "info.cbchoi.autograde.class"
        private_folder(root)
        return root / "Assignments.aglibrary"
    except (Failure, RuntimeError, OSError) as error:
        raise Failure("library") from error


def teach(channel, topic, teacher, app):
    import demo_python_class as demo
    import python_demo_console as console
    from autograde.python_lab_browser import PAGE, read_template

    seat = console.DemoSeat(app)
    if channel.read():
        return
    channel.send("grading")
    with demo.classroom(IMAGE) as session:
        admin = session[5]
        page = read_template(teacher / "student/Autograde-Python-Lab.html")
        dest = admin.paths.root / "python-lab"
        dest.mkdir(mode=0o700)
        (dest / PAGE).write_bytes(page)
        del page
        assignment = demo.rehearse_lab(*session, topic=topic)
        # The example is regenerated on every run and never goes into the
        # personal library. It must not consume one of the instructor's ten slots.
        admin.demo_sample_id = assignment
        if channel.read():
            return
        lesson = console.Lesson(session, assignment, demo.claim, seat, demo.submit_example,
                                demo.StudentWork, guided=False)
        saved = None
        if channel.library:
            try:
                module = runpy.run_path(str(Path(__file__).with_name("Library.py")))
                saved = module["LibrarySession"](library_path(), channel, admin, lesson)
            except Exception as error:
                raise Failure("library") from error
        with console.console(lesson) as url:
            channel.send("ready", url=url)
            try:
                wait_for_close(channel, lesson)
            finally:
                if saved is not None:
                    saved.disconnect()
            channel.send("closing")
    require(not admin.paths.root.exists(), "finish")
    require(seat.status in (("manual",) if channel.browser else ("ready", "cleaned")), "seatCleanup")


def run(channel, topic, resources, cache):
    require(topic in TOPICS and sys.version_info[:2] == (3, 12), "python")
    if channel.read():
        return
    with exclusive(cache), tempfile.TemporaryDirectory(prefix="ag-class-", dir="/private/tmp") as tmp:
        scratch = Path(tmp)
        # The course, venv, scripts and all per-run temporary files are ephemeral.
        # Do not change the real OS home or point the Docker client at an arbitrary endpoint.
        tempfile.tempdir = os.environ["TMPDIR"] = tmp
        channel.send("class")
        unpack(resources / "Teacher.zip", scratch, TEACHER)
        if channel.read():
            return
        # Only the packaged synthetic class has a browser editor. It submits
        # to the same isolated grading service. No IDE files or seat are opened.
        app = None if channel.browser else install(resources, cache, channel.send)
        if channel.read():
            return
        channel.send("prepare")
        teacher = scratch / "Autograde-Python-Class"
        prepare(teacher / "teacher/server")
        if not channel.read():
            use_native_instructions(library=channel.library)
            teach(channel, topic, teacher, app)


def main():
    os.umask(0o077)
    if (len(sys.argv) < 2 or sys.argv[1] not in TOPICS
            or sys.argv[2:] not in ([], ["--library"], ["--browser"], ["--library", "--browser"])
            or not sys.flags.isolated or not sys.flags.no_site):
        return 2
    if not stat.S_ISFIFO(os.fstat(1).st_mode) or not stat.S_ISFIFO(os.fstat(0).st_mode):
        return 2
    # Keep the protocol on a private descriptor. Suppress ordinary demo output including
    # classroom details and subprocess messages before importing the teaching modules.
    channel = Channel(os.fdopen(os.dup(1), "w"), library="--library" in sys.argv[2:],
                      browser="--browser" in sys.argv[2:])
    for number in (1, 2):
        with open(os.devnull, "w") as sink:
            os.dup2(sink.fileno(), number)
    def detached(*_):
        channel.detached = True
    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, detached)
    try:
        run(channel, sys.argv[1], Path(__file__).resolve().parent,
            Path.home() / "Library/Caches/info.cbchoi.autograde.class")
    except Failure as error:
        channel.send("failure", kind=str(error))
        return 1
    except Exception:
        channel.send("failure", kind="runtime")
        return 1
    channel.send("finished")
    return 0


if __name__ == "__main__":
    sys.exit(main())
