"""Run only the exact institutional trial selected by a validated local profile."""
from __future__ import annotations

from hashlib import sha256
from io import BytesIO
import json
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit
from zipfile import ZipFile

from scripts.delivery_signature.verify import _regular
from scripts.deploy import deployment_config
from scripts.portal_setup import host
from scripts.portal_setup.host import require

VERSION = "R10.49.51"
SUMS_PIN = "24ae6ac9a880dfd654c075d8d49da0d75d95f6a3e6fd3f5fd2eb7e9c66fe400e"


def pins(content):
    require(sha256(content).hexdigest() == SUMS_PIN, "설치 도구의 원본 지문 목록이 다릅니다.")
    return {name: digest for digest, name in (line.split("  ") for line in content.decode("ascii").splitlines())}


def environment(work):
    env = {name: os.environ[name] for name in (
        "HOME", "USER", "LANG", "LC_ALL", "LC_CTYPE", "TZ", "DOCKER_HOST",
        "DOCKER_CONTEXT", "DOCKER_CONFIG", "SSL_CERT_FILE", "SSL_CERT_DIR") if name in os.environ}
    # Never search an extracted delivery directory, or inherit npm/pip targets.
    dirs = [p for p in os.environ.get("PATH", os.defpath).split(os.pathsep) if p.startswith("/")]
    cache = work / "class-kit"
    env.update(PATH=os.pathsep.join(dirs), TMPDIR=str(work), PYTHONDONTWRITEBYTECODE="1",
               PIP_NO_INDEX="1", PIP_DISABLE_PIP_VERSION_CHECK="1", PIP_NO_CACHE_DIR="1",
               PIP_FIND_LINKS=(cache / "wheels").as_uri(), PIP_CONFIG_FILE=os.devnull,
               npm_config_userconfig=os.devnull, npm_config_globalconfig=str(work / "global.npmrc"),
               npm_config_offline="true", npm_config_cache=str(cache / "npm"),
               npm_config_update_notifier="false", npm_config_fund="false", npm_config_audit="false",
               NEXT_TELEMETRY_DISABLED="1")
    return env


def unpack(path, expected, dest):
    with _regular(path) as (stream, size):
        require(0 < size <= 160 << 20, "ZIP 크기를 확인하세요.")
        payload = stream.read(size + 1)
    require(len(payload) == size and sha256(payload).hexdigest() == expected,
            "ZIP 지문이 다릅니다. 압축을 풀지 않은 해당 시험판의 원본 파일을 다시 준비하세요.")
    dest.mkdir(mode=0o700)
    with ZipFile(BytesIO(payload)) as z:
        for item in z.infolist():
            require(Path(item.filename).name == item.filename and "\\" not in item.filename and
                    item.filename not in (".", "..") and not item.is_dir(), "ZIP의 최상위 파일 구성이 다릅니다.")
            with (dest / item.filename).open("xb") as handle:
                handle.write(z.read(item))


def invoke(command, directory, env, *, timeout=90):
    with subprocess.Popen(command, cwd=directory, env=env, stdin=subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, start_new_session=True) as proc:
        try:
            out, err = proc.communicate(timeout=timeout)
        except BaseException:
            # pip and Next.js must not keep writing to a failed installation.
            # Do not release the process leader until the group has been stopped.
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            proc.wait()
            raise
        return subprocess.CompletedProcess(command, proc.returncode, out, err)


def deploy(work, env, method):
    source = work / "class-kit/Autograde-Institution-Python/source"
    result = invoke([sys.executable, "-ESB", "scripts/deploy/deploy.py", method,
                     "--profile", work / "profile.json"], source, env,
                    timeout=2100 if method == "install" else 90)
    try:
        data = json.loads((result.stderr if result.returncode else result.stdout).splitlines()[-1])
    except (IndexError, UnicodeError, ValueError):
        data = {}
    if result.returncode or data.get("ok") is not True:
        # Only classify known messages. Never display subprocess output, credentials or filenames.
        message = str(data.get("message", ""))
        for token, hint in (
                ("libatomic", "Ubuntu ARM64에서 libatomic1 설치와 Node.js 실행을 확인하세요."),
                ("Node.js", "Node.js 24.15 이상 24.x 또는 26.x 정식 버전을 사용하세요."),
                ("venv", "Python 3.12 가상환경과 ensurepip를 확인하세요. Ubuntu에서는 python3.12-venv가 필요합니다."),
                ("이미지", "로컬 채점 이미지와 설정한 저장소 이름, 다이제스트, CPU를 확인하세요."),
                ("Docker", "로컬 Linux Docker 엔진과 설치 계정 권한을 확인하세요."),
                ("npm", "웹 빌드에 실패했습니다. Node.js, npm, 남은 공간과 메모리를 확인하세요.")):
            if token in message:
                raise ValueError(hint)
        raise ValueError({"plan": "설정과 설치판이 일치하지 않습니다.",
                          "preflight": "설치 도구와 로컬 Docker 채점 이미지 상태를 확인하세요.",
                          "install": "설치가 중단됐습니다. 설치 폴더와 설치 기록을 보존하고 담당자에게 문의하세요."}[method])
    return data["result"]


class Flow:
    def __init__(self, action):
        self.data = dict(action=action, ok=False, release=VERSION, installed=False, inspected=False,
                         started=False, production_approved=False, signed=False, checks=[])

    def step(self, name, label, work):
        try:
            result = work()
        except (ValueError, OSError, subprocess.SubprocessError) as error:
            if isinstance(error, ValueError) and not isinstance(error, (UnicodeError, json.JSONDecodeError)):
                hint = str(error)
            elif isinstance(error, subprocess.TimeoutExpired):
                hint = "점검 시간이 초과됐습니다. 도구 실행 상태와 남은 공간을 확인하세요."
            else:
                hint = "경로와 접근 권한을 확인하세요. 기존 파일을 삭제하지 마세요."
            self.record(name, label, "error", hint)
            return False
        self.record(name, label, "pass", result)
        return True

    def record(self, name, label, status, hint):
        self.data["checks"].append(dict(code=name, label=label, status=status, message=hint))

    def finish(self):
        self.data["ok"] = not any(r["status"] == "error" for r in self.data["checks"])
        return self.data


def _prepare(media, env):
    result = invoke([sys.executable, "-ISB", "prepare.py", "--output", "../class-kit"], media, env, timeout=240)
    require(result.returncode == 0, "임시 폴더 공간과 ZIP의 서버 종류를 확인하세요.")


def _web_record(root):
    with _regular(root / "installation.json") as (stream, size):
        require(0 < size <= 8 << 20, "설치 기록의 크기를 확인하세요.")
        try:
            state = json.loads(stream.read(size + 1), object_pairs_hook=deployment_config._pairs,
                               parse_constant=deployment_config._constant)
        except (ValueError, RecursionError):
            raise ValueError("설치 기록을 읽을 수 없습니다.") from None
    require(isinstance(state, dict) and state.get("status") == "installed",
            "완료된 설치 기록이 없습니다. 서비스를 시작하지 말고 설치 중단 원인을 확인하세요.")
    digest = state.get("web_runtime_sha256")
    require(isinstance(digest, str) and re.fullmatch("[a-f0-9]{64}", digest),
            "설치 시점의 웹 빌드 지문을 확인할 수 없습니다.")
    return digest


def _inspect(media, env, root, profile, *, prepared=False):
    with _regular(root / "deployment.json") as (stream, size):
        require(0 < size <= 2 * deployment_config.MAX_PROFILE_BYTES, "설치된 설정 파일을 확인하세요.")
        try:
            installed = json.loads(stream.read(size + 1), object_pairs_hook=deployment_config._pairs,
                                   parse_constant=deployment_config._constant)
        except (ValueError, RecursionError):
            raise ValueError("설치된 설정 파일을 확인하세요.") from None
    require(json.dumps(installed, sort_keys=True) == json.dumps(profile, sort_keys=True),
            "설치된 설정과 입력한 설정이 다릅니다. 설치 때 사용한 설정을 지정하세요.")
    digest = _web_record(root)
    child = invoke([sys.executable, "-ISB", "prepare.py", "--inspect", root], media, env, timeout=240)
    if child.returncode == 1:
        raise ValueError("파일 차이가 있습니다. 서버를 열기 전에 원본 ZIP의 --inspect로 변경 경로를 확인하세요.")
    require(not child.returncode, "설치 폴더 및 파일 읽기 권한을 확인하세요.")
    info = json.loads(child.stdout)
    require(info.get("ok") is True and info.get("release") == VERSION, "설치 후 대조에 실패했습니다.")
    # Run the pinned check from the verified kit, never import from the installation.
    if not prepared:
        _prepare(media, env)
    trusted = media.parent / "class-kit/Autograde-Institution-Python/source/scripts/deploy"
    program = ("import sys\nfrom pathlib import Path\nsys.path.insert(0, str(Path.cwd()))\n"
               "from deploy import web_runtime_digest\nprint(web_runtime_digest(Path(sys.argv[1])))")
    result = invoke([sys.executable, "-ISB", "-c", program, root], trusted, env, timeout=120)
    require(result.returncode == 0 and result.stdout.strip() == digest.encode(),
            "Next.js 실행 파일 또는 웹 빌드가 설치 기록과 다릅니다. 서비스 시작 전에 확인하세요.")
    return info


def exercise(action, profile_path, kits, checksums, *, existing_proxy=False):
    result = Flow(action)
    data = result.data

    def load():
        target = host.machine()
        profile = host.profile_from(profile_path, target)
        edition = "google" if profile.get("google_client_enabled") else "standard"
        name = f"Autograde-Compact-{edition}-{target}.zip"
        data.update(edition=edition, target=target, archive=name, kit_sha256=checksums[name])
        return profile

    try:
        profile = load()
    except (OSError, ValueError) as exc:
        result.record("profile", "설치 설정", "error", str(exc) if isinstance(exc, ValueError)
                      else "classroom.json을 읽을 수 없습니다. 설정 파일과 실행 폴더를 확인하세요.")
        return result.finish()
    result.record("profile", "설치 설정", "pass", data["archive"])
    root = Path(profile["install_dir"])
    with TemporaryDirectory(prefix="ag-setup-") as tmp:
        work = Path(tmp).resolve(strict=True)
        media = work / "media"
        env = environment(work)
        path = kits / data["archive"]

        def read():
            require(path.is_file(), "압축을 풀지 않은 " + data["archive"] + " 파일을 준비하세요.")
            unpack(path, data["kit_sha256"], media)
            return "ZIP 전체가 이 도구에 고정된 시험판과 일치합니다."

        def inspect():
            info = _inspect(media, env, root, profile, prepared=action == "install")
            data.update(inspected=True, web_build_verified=True, checked_files=info["checked_files"],
                        checked_components=info["checked_components"])
            return f'설치 파일 {info["checked_files"]:,}개와 웹 빌드 지문을 대조했습니다. 수업 데이터는 검사하지 않습니다.'

        verified = result.step("archive", "설치 파일", read)
        if action == "inspect":
            if verified:
                result.step("inspect", "설치 대조", inspect)
            return result.finish()

        result.step("location", "설치 경로", lambda: host.location(root))
        result.step("ports", "내부 포트", lambda: host.listener(deployment_config.INTERNAL_PORTS))
        if existing_proxy:
            result.record("external", "기존 프록시", "manual", "포털·API의 인증서, 접근 대역, 포트는 기존 프록시 담당자가 확인하세요.")
        else:
            result.step("tls", "HTTPS 파일", lambda: host.tls(profile))
            ports = [urlsplit(profile[k]).port or 443 for k in ("web_url", "api_url")]
            try:
                hint = host.listener(ports, proxy=True)
            except PermissionError:
                result.record("proxy", "프록시 포트", "manual", "낮은 포트는 프록시 담당자가 확인하세요.")
            except ValueError as exc:
                result.record("proxy", "프록시 포트", "error", str(exc))
            else:
                result.record("proxy", "프록시 포트", "pass", hint)
        tools = result.step("binaries", "설치 도구", lambda: host.binaries(env))
        engine = result.step("docker", "채점 엔진", lambda: host.local_engine(env))

        def prepare():
            _prepare(media, env)
            (work / "profile.json").write_text(json.dumps(profile, ensure_ascii=False), encoding="utf-8")
            plan = deploy(work, env, "plan")
            require(plan["will_change"] is False and plan["http_server"] == "uvicorn-asgi"
                    and ("google_setup" in plan) == profile.get("google_client_enabled", False),
                    "설치 계획과 서버 종류가 다릅니다.")
            return "같은 Python 3.12로 설정과 오프라인 패키지를 준비했습니다."

        def preflight():
            info = deploy(work, env, "preflight")
            require(info.get("digest_verified") is True and info["will_change"] is False and
                    not info["grader_executed"], "채점 이미지와 준비 상태를 다시 확인하세요.")
            data.update(node=info["node_version"], grader_platform=info["runner_platform"])
            return "로컬 채점 이미지와 CPU를 확인했습니다. 채점은 실행하지 않았습니다."

        def install():
            host.location(root)
            state = deploy(work, env, "install")
            require(state["status"] == "installed" and state["started"] is False,
                    "설치 결과를 확인할 수 없습니다. 기존 폴더를 보존하세요.")
            data.update(installed=True)
            return "새 서버를 설치했습니다. 서비스는 시작하지 않았습니다."

        if verified and result.step("prepare", "설치 계획", prepare) and tools and engine:
            result.step("preflight", "설치 사전 검사", preflight)
        if action == "install" and result.finish()["ok"] and result.step("install", "서버 설치", install):
            result.step("inspect", "설치 대조", inspect)
    return result.finish()
