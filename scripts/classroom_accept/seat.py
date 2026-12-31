"""Anonymous classroom HTTPS check. Run beside room.json with Python 3.12 -ISB."""
from datetime import UTC, datetime
from hashlib import sha256
import http.client
from http.cookies import CookieError
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import stat
import sys
import threading
import time
from urllib.parse import urlsplit

from scripts.deploy.deployment_config import _constant, _origin, _pairs
from scripts.inspection import routes
from scripts.portal_health import engine

RELEASE = "3405e7cc80d5"
LIMIT = 4096
DEADLINE = 90
SYSTEMS = {"win32": "windows", "darwin": "macos", "linux": "linux"}
FIELDS = {"schema", "release", "edition", "target", "ticket", "checked_at", "web_url", "api_url", "assets"}
STAMP = "%Y-%m-%dT%H:%M:%SZ"
LABELS = {"api": "채점 API", "api_route": "IDE 경로", "web": "웹 서버",
          "instructor_login": "교수자 로그인", "student_bootstrap": "학생 로그인 준비",
          "next": "포털 서비스", "instructor_portal": "교수자 화면", "student_portal": "학생 화면"}
TIPS = {"connection": "기관 주소와 이 좌석의 네트워크 연결을 확인하세요.",
        "tls": "PC 시각과 학교 인증서의 이름·신뢰 설정을 확인하세요.",
        "timeout": "응답이 지연됩니다. 연결 상태와 서버 부하를 확인하세요.",
        "response": "담당자에게 해당 경로의 응답과 프록시 설정 확인을 요청하세요.",
        "assets": "포털 화면 파일이 다르거나 누락됐습니다. 배포 버전과 캐시를 확인하세요."}


def encode(row):
    return (json.dumps(row, sort_keys=True, separators=(",", ":"), ensure_ascii=True, allow_nan=False)
            + "\n").encode("ascii")


def _require(value):
    if not value:
        raise ValueError


def _now():
    return datetime.now(UTC).replace(microsecond=0)


def _fresh(room, now):
    stamp = room["checked_at"]
    _require(isinstance(stamp, str) and re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z", stamp))
    created = datetime.strptime(stamp, STAMP).replace(tzinfo=UTC)
    if not -60 <= (now - created).total_seconds() < 900:
        raise TimeoutError


def _load(path, match):
    info = path.lstat()
    _require(stat.S_ISREG(info.st_mode) and 0 < info.st_size <= LIMIT and info.st_nlink == 1
             and not getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0) | getattr(os, "O_BINARY", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        current = os.fstat(stream.fileno())
        _require(stat.S_ISREG(current.st_mode) and current.st_size == info.st_size)
        raw = stream.read(LIMIT + 1)
    _require(len(raw) == info.st_size and sha256(raw).hexdigest() == match)
    data = json.loads(raw.decode("ascii"), object_pairs_hook=_pairs, parse_constant=_constant)
    _require(isinstance(data, dict) and set(data) == FIELDS and raw == encode(data))
    _require(data["schema"] == "autograde.seat-request.v1" and data["release"] == RELEASE
             and data["edition"] in ("standard", "google")
             and data["target"] in ("ubuntu-amd64", "ubuntu-arm64", "macos-arm64")
             and isinstance(data["ticket"], str) and re.fullmatch("[a-f0-9]{32}", data["ticket"]))
    assets = data["assets"]
    _require(isinstance(assets, dict) and set(assets) == set(engine.SHELLS)
             and all(isinstance(v, str) and re.fullmatch("[a-f0-9]{64}", v) for v in assets.values()))
    _require(_origin(data["web_url"], "web_url") != _origin(data["api_url"], "api_url"))
    _fresh(data, _now())
    return data


def _context():
    # Do not export session keys through ambient development settings.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    if sys.platform == "darwin" and not context.cert_store_stats()["x509_ca"]:
        paths = ssl.get_default_verify_paths()
        if (not paths.cafile and not paths.capath and paths.openssl_cafile_env not in os.environ
                and paths.openssl_capath_env not in os.environ and os.path.isfile("/etc/ssl/cert.pem")):
            context.load_verify_locations("/etc/ssl/cert.pem")
    return context


def _route(name, room, context):
    # routes._get folds all failures into False. Keep the transport diagnosis
    # while sharing the exact paths, body limits and entry-cookie checks.
    service, path = routes.PATHS[name]
    origin = urlsplit(room[service + "_url"])
    connection = http.client.HTTPSConnection(origin.hostname, origin.port, context=context, timeout=5)
    try:
        connection.request("GET", path, headers={"Accept-Encoding": "identity"})
        return "ok" if routes._read(connection.getresponse(), name, room["api_url"]) else "response"
    except TimeoutError:
        return "timeout"
    except ssl.SSLError:
        return "tls"
    except OSError:
        return "connection"
    except (ValueError, RecursionError, CookieError, http.client.HTTPException):
        return "response"
    finally:
        connection.close()


def _status(value):
    code = value.removeprefix("js_").removeprefix("css_")
    if code in ("connection", "tls", "timeout", "ok"):
        return code
    if value.startswith(("js_", "css_", "assets_")) or value == "too_many_assets":
        return "assets"
    return "response"


def inspect(room, *, tls_context=None):
    context = tls_context if tls_context is not None else _context()
    _require(context.check_hostname and context.verify_mode == ssl.CERT_REQUIRED)
    checks = {name: _route(name, room, context) for name in routes.PATHS}
    results, pages = engine._round(urlsplit(room["web_url"]), context, None)
    checks["next"] = _status(results["health"])
    for role in engine.SHELLS:
        code = _status(results[role])
        if code == "ok" and sha256(encode(pages[role])).hexdigest() != room["assets"][role]:
            code = "assets"
        checks[role + "_portal"] = code
    _require(set(checks) == set(LABELS))
    return checks


def _check(path, match, deadline):
    # DNS resolution is not bounded by socket timeouts on every platform.
    # A timed-out daemon must never publish a file or write to the terminal.
    result = []

    def worker():
        try:
            room = _load(path, match)
            checks = inspect(room)
            now = _now()
            _fresh(room, now)
            result.append((now.strftime(STAMP), checks))
        except Exception as error:
            result.append(error)

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    thread.join(max(0, deadline - time.monotonic()))
    if thread.is_alive() or time.monotonic() >= deadline:
        raise TimeoutError
    if not result or isinstance(result[0], Exception):
        raise result[0] if result else ValueError()
    return result[0]


def _save(folder, row, raw):
    name = f"seat-{row['seat']}-{row['run']}.json"
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0)
        with os.fdopen(os.open(folder / name, flags, 0o600), "wb") as output:
            output.write(raw)
        print("점검 결과 파일", name, file=sys.stderr)
    except OSError:
        print("파일을 저장할 수 없습니다. 출력된 JSON 한 줄을 점검 화면에 복사하세요.", file=sys.stderr)


def main():
    end = time.monotonic() + DEADLINE
    if (sys.version_info[:2] != (3, 12) or sys.platform not in SYSTEMS or not sys.flags.isolated
            or not sys.flags.no_site or not sys.flags.dont_write_bytecode
            or os.name == "posix" and (not os.getuid() or os.getuid() != os.geteuid())):
        print("일반 계정에서 Python 3.12와 -ISB 옵션으로 실행하세요.", file=sys.stderr)
        return 2
    if (len(sys.argv) != 4 or sys.argv[1] not in ("A", "B") or sys.argv[2] != "--match"
            or not re.fullmatch("[a-f0-9]{64}", sys.argv[3])):
        print("사용법  Python 3.12 -ISB Seat.pyz A 또는 B --match 점검화면의64자지문", file=sys.stderr)
        return 2
    seat, _, match = sys.argv[1:]
    try:
        folder = Path(sys.argv[0]).resolve(strict=True).parent
        checked_at, checks = _check(folder / "room.json", match, end)
    except TimeoutError:
        print("점검 시간이 지났습니다. PC 시각을 확인하고 새 요청으로 다시 점검하세요.", file=sys.stderr)
        return 2
    except (ValueError, OSError, RuntimeError, TypeError, KeyError):
        print("Seat.pyz 옆의 room.json과 관리 화면의 점검 지문을 확인하세요.", file=sys.stderr)
        return 2
    row = dict(schema="autograde.seat-result.v1", seat=seat, room=match, checked_at=checked_at,
               os=SYSTEMS[sys.platform], run=secrets.token_hex(16), checks=checks,
               ok=all(value == "ok" for value in checks.values()), production_approved=False)
    raw = encode(row)
    _save(folder, row, raw)
    sys.stdout.buffer.write(raw)
    for name, value in checks.items():
        if value != "ok":
            print(LABELS[name], "·", TIPS[value], file=sys.stderr)
    return 0 if row["ok"] else 1
