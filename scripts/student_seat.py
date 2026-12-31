"""One local Chrome profile per shared-seat session. No remote control or account access."""
from __future__ import annotations

from html import escape
import os
from pathlib import Path
import re
import secrets
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
import time

from public_check_entry import origin

SESSION = ".autograde-seat-session"
PACKAGE = "Autograde-Student-Seat.pyz"
HELP = f"""Autograde 공용 PC · 학생 포털

담당자  python3.12 -ISB {PACKAGE} --setup https://포털주소 새설치폴더
학생    새 설치 폴더의 시작 아이콘을 엽니다.

이 PC에 설치된 Chrome과 Python 3.12를 사용합니다.
주소에는 HTTPS 도메인 또는 IP와 포트만 입력하세요.
비밀번호, 경로, 수령 코드와 학번은 받지 않습니다.
일반 Chrome 창은 건드리지 않습니다. 실습을 마치면 포털에서 로그아웃한 뒤
실습용 Chrome을 완전히 종료하고 정리 완료 안내를 확인하세요."""


def _portal(value):
    url = origin(value)
    # Chrome treats a final numeric label as IPv4. Do not accept a URL
    # interpreted differently by the operator's browser or a shell.
    host = url[8:].split(":")[0]
    if not host.startswith("[") and re.search(r"(?:^|\.)(?:[0-9]+|0x[a-f0-9]+)\.?$", host):
        if not re.fullmatch(r"[0-9]+(?:\.[0-9]+){3}", host):
            raise ValueError
    return url


def landing(portal=None):
    if portal is None:
        body = """<h1>새 실습 창을 준비하고 있습니다</h1>
<p>시작 버튼이 나타날 때까지 기다리세요. 30초가 지나도 보이지 않으면 이 창을 닫고 담당자에게 알려 주세요.</p>"""
    else:
        address = escape(_portal(portal))
        body = f"""<h1>이 자리에서 실습 시작하기</h1>
<p>주소가 수업 안내와 일치하고 새 Chrome 창에 시크릿 표시가 있는지 확인하세요. 다른 학생의 이름이 보이면 입력을 멈추고 교수자에게 알리세요.</p>
<div class="url">{address}</div>
<a id="enter" href="{address}/app/student" rel="noreferrer">학생 포털 열기 <span aria-hidden="true">→</span></a>
<section><h2>자리를 떠나기 전에</h2>
<ol><li>점수나 접수번호를 확인하고 <b>로그아웃</b>하세요.</li>
<li>저장한 파일과 휴지통을 확인하고 IDE와 실습용 Chrome을 완전히 종료하세요. Mac에서는 ⌘Q를 누르세요.</li>
<li>시작 창에서 <b>정리 완료</b>를 확인하세요. 오류가 보이면 자리를 넘기지 마세요.</li></ol></section>"""
    refresh = '' if portal else '<meta http-equiv="refresh" content="1">'
    return f"""<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="referrer" content="no-referrer">{refresh}<title>공용 PC 실습 · Autograde</title>
<style>*{{box-sizing:border-box}}body{{margin:0;background:#f4f6fa;color:#172338;font:17px/1.65 system-ui,sans-serif;word-break:keep-all;overflow-wrap:anywhere}}
main{{margin:clamp(16px,6vh,72px) auto;max-width:620px;padding:clamp(20px,5vw,44px);background:white;border:1px solid #d8dfea;border-radius:16px}}
header{{font-size:16px;font-weight:700;color:#204892;display:flex;justify-content:space-between;flex-wrap:wrap}}
h1{{font-size:clamp(26px,4vw,34px);letter-spacing:-.04em;line-height:1.35;margin:32px 0 12px}}p,ol{{margin:0;color:#414f63}}
.url{{font-family:monospace;background:#f1f4f9;padding:12px 16px;border-radius:6px;margin:20px 0 12px;word-break:break-all}}
a{{padding:13px 18px;color:white;display:flex;justify-content:space-between;background:#174ba9;font-weight:650;border-radius:7px;text-decoration:none}}
a:hover{{background:#123d89}}a:focus-visible{{outline:3px solid #0b6855;outline-offset:4px}}section{{border-top:1px solid #d8dfea;margin-top:30px}}
h2{{font-size:19px;margin:24px 0 8px}}ol{{font-size:16px;padding-left:1.4em}}li{{padding-bottom:6px}}b{{color:#14233c}}</style></head>
<body><main><header><span>Autograde</span><span>공용 PC 실습</span></header>{body}</main></body></html>"""


def chrome_path():
    if sys.platform == "darwin":
        paths = [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome")]
    elif sys.platform == "win32":
        paths = [Path(os.environ[key]) / "Google/Chrome/Application/chrome.exe"
                 for key in ("ProgramFiles", "ProgramFiles(x86)") if os.environ.get(key)]
    elif sys.platform == "linux":
        paths = [Path("/usr/bin/google-chrome-stable"), Path("/opt/google/chrome/google-chrome")]
    else:
        raise ValueError
    for path in paths:
        if path.is_absolute() and path.is_file() and os.access(path, os.X_OK):
            return path
    raise FileNotFoundError


def start(command):
    # No debugging endpoint, Playwright, client logging, TLS override or
    # remote-control pipe. A browser window belongs to the student.
    return subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                            stderr=subprocess.DEVNULL, shell=False, close_fds=True)


def _directory(path):
    info = path.lstat()
    if not stat.S_ISDIR(info.st_mode) or path.is_junction() or path.resolve(strict=True) != path:
        raise ValueError
    return info


def _unchanged(path, initial):
    return os.path.samestat(initial, _directory(path))


def run(portal: str, home: Path, chrome: Path) -> int:
    url = _portal(portal)
    home = home.resolve(strict=True)
    slot = home / SESSION
    try:
        slot.mkdir(mode=0o700)
    except FileExistsError:
        print("시작 중단 · 실습용 Chrome이 열려 있거나 지난 정리가 끝나지 않았습니다.\n"
              "이전 학생의 창이 보이면 사용하지 말고 담당자에게 알리세요. 다른 창에서 새로 로그인하지 마세요.")
        return 2
    # A crash or interruption leaves the slot reserved. Never remove a slot
    # from an earlier run or traverse an unknown profile on the next start.
    initial = _directory(slot)
    work = Path(tempfile.mkdtemp(prefix="window-", dir=slot))
    workspace = _directory(work)
    marker = work / ".owner"
    mark = secrets.token_bytes(32)
    marker.write_bytes(mark)
    profile = work / "chrome"
    welcome = work / "start.html"
    welcome.write_text(landing(), encoding="utf-8")
    profile.mkdir(mode=0o700)
    fresh = _directory(profile)

    def owned():
        return (_unchanged(slot, initial) and _unchanged(work, workspace) and _unchanged(profile, fresh)
                and stat.S_ISREG(marker.lstat().st_mode) and marker.stat().st_size == 32
                and marker.read_bytes() == mark)

    command = [str(chrome), "--user-data-dir=" + str(profile), "--incognito", "--new-window",
               "--no-first-run", "--no-default-browser-check", "--disable-background-mode", welcome.as_uri()]
    print("공용 PC 실습  ·  " + url + "\n이 창을 닫지 마세요. 로그아웃 후 실습용 Chrome을 완전히 종료하세요.", flush=True)
    opened = False
    try:
        proc = start(command)
    except OSError:
        proc = None
    if proc is not None:
        until = time.monotonic() + 25
        while proc.poll() is None:
            if (profile / "Local State").is_file() and (profile / "Default").is_dir():
                if not owned():
                    raise ValueError
                ready = work / "ready.html"
                with ready.open("x", encoding="utf-8") as stream:
                    stream.write(landing(url))
                ready.replace(welcome)
                opened = True
                break
            if time.monotonic() >= until:
                print("전용 프로필을 확인할 수 없습니다. 실습용 Chrome을 종료하고 담당자에게 알리세요.", flush=True)
                break
            time.sleep(0.2)
        if proc.wait() != 0:
            print("Chrome이 비정상 종료됐습니다. 이 자리를 사용하지 말고 담당자에게 정리를 요청하세요.")
            return 3
    if not owned():
        raise ValueError
    # Only the newly claimed child can be deleted; leave any unexpected files
    # in the enclosing directory intact. rmtree never follows directory links.
    shutil.rmtree(work)
    slot.rmdir()
    if not opened:
        print("시작 중단 · 전용 Chrome 창을 확인하지 못했습니다. 설치 상태와 학교의 Chrome 정책을 확인하세요.")
        return 4
    print("정리 완료 · 실습용 Chrome 임시 프로필을 지웠습니다.\n"
          "서버 로그아웃, 다운로드 파일, 클립보드와 IDE 종료는 별도로 확인하세요.")
    return 0


def shortcut(interpreter, package, platform):
    args = [str(interpreter), "-ISB", str(package)]
    if any(any(ord(c) < 32 or ord(c) == 127 for c in arg) for arg in args):
        raise ValueError
    if platform == "darwin":
        return "Autograde.command", "#!/bin/sh\n" + shlex.join(args) + '\nprintf "\\n[Enter]  닫기  "\nread -r answer\n'
    if platform == "linux":
        # Avoid interpolating desktop entry field codes and shell escapes.
        if any(re.search(r'[%$"\\\x60]', arg) for arg in args):
            raise ValueError
        action = " ".join('"' + part + '"' for part in args)
        return "autograde-student.desktop", (
            "[Desktop Entry]\nType=Application\nName=Autograde 학생 실습\nComment=공용 PC 전용 Chrome 열기\n"
            "Icon=google-chrome\nCategories=Education;\nTerminal=true\nExec=" + action + " --wait\n")
    if platform == "win32":
        if any(re.search(r'[%!"^&|<>]', arg) for arg in args):
            raise ValueError
        return "Autograde.cmd", '@echo off & chcp 65001 >nul\r\n"' + args[0] + '" -ISB "' + args[2] + '" --wait\r\n'
    raise ValueError


def install(source: Path, portal: str, target: Path):
    portal = _portal(portal)
    if not source.is_file() or source.suffix != ".pyz":
        raise ValueError
    chrome_path()
    if target.name in ("", ".", ".."):
        raise ValueError
    target = target.parent.resolve(strict=True) / target.name
    package = target / PACKAGE
    filename, icon = shortcut(Path(sys.executable), package, sys.platform)
    target.mkdir(mode=0o700)
    with package.open("xb") as dest, source.open("rb") as src:
        shutil.copyfileobj(src, dest)
    with (target / "portal.txt").open("x", encoding="ascii") as f:
        f.write(portal)
    with (target / filename).open("x", encoding="utf-8", newline="") as f:
        f.write(icon)
    (target / filename).chmod(0o700)
    print("시작 파일  " + str(target / filename))
    print("연결할 포털  " + portal + "/app/student")
    if sys.platform == "linux":
        print("이 시작 파일을 ~/.local/share/applications/ 에 복사하면 앱 목록에서 실행할 수 있습니다.")
    print("설치 폴더를 이동하지 마세요. 학생 로그인 전에 전용 프로필과 시크릿 표시를 확인하세요.")


def main(argv):
    if argv in (["-h"], ["--help"]):
        print(HELP)
        return 0
    if sys.version_info < (3, 12):
        print("Python 3.12 이상에서 실행하세요.")
        return 1
    try:
        source = Path(sys.argv[0]).resolve(strict=True)
        if len(argv) == 3 and argv[0] == "--setup":
            install(source, argv[1], Path(argv[2]))
            return 0
        if argv not in ([], ["--wait"]):
            raise ValueError
        config = source.with_name("portal.txt")
        if not config.exists():
            print(HELP)
            return 1
        if not stat.S_ISREG(config.lstat().st_mode) or config.stat().st_size > 2048:
            raise ValueError
        return run(config.read_text(encoding="ascii"), Path.home(), chrome_path())
    except FileExistsError:
        print("기존 폴더와 파일은 변경하지 않습니다. 새 설치 폴더를 지정하세요." if argv[:1] == ["--setup"]
              else "작업 중단 · 이전 창이 닫혔는지 확인한 후 담당자에게 정리를 요청하세요.")
    except FileNotFoundError:
        print("Chrome의 시스템 설치와 설치 상위 폴더를 확인하세요. 실습 중이면 담당자에게 정리 확인을 요청하세요.")
    except (ValueError, OSError, RuntimeError, KeyboardInterrupt):
        print("작업 중단 · 포털 HTTPS 주소, 폴더 권한, 임시 프로필과 남은 Chrome 창을 담당자가 확인해야 합니다.")
    return 1


if __name__ == "__main__":
    result = main(sys.argv[1:])
    if sys.argv[1:] == ["--wait"] and sys.stdin.isatty():
        try:
            input("\n[Enter]  닫기  ")
        except (KeyboardInterrupt, EOFError):
            pass
    raise SystemExit(result)
