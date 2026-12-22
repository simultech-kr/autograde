"""Read-only Linux grading-engine check, using the same bounded executor as grading."""
from __future__ import annotations

import shutil
import subprocess

from .platform_grader import SubprocessExecutor
from .platform_runner_image import RunnerImageAvailabilityChecker, RunnerImageAvailabilityError


_INFO_FORMAT = {'docker': '{{.OSType}}', 'podman': '{{.Host.OS}}'}
_MESSAGES = {
    'ok': ('Linux 채점 엔진이 응답했습니다.', ''),
    'cli_missing': ('채점 엔진 실행 파일을 찾을 수 없습니다.', '채점 서비스 계정의 PATH와 실행 파일 설치를 확인하세요.'),
    'permission_denied': ('채점 서비스 계정에 실행 또는 연결 권한이 없습니다.', '채점 서비스 계정의 런타임 실행 권한과 소켓 접근 설정을 확인하세요.'),
    'unavailable': ('채점 엔진과 통신할 수 없습니다.', '설정한 런타임의 실행 상태와 서비스 계정의 연결 대상을 확인하세요.'),
    'timeout': ('채점 엔진 응답 시간이 초과되었습니다.', '엔진 부하와 연결 상태를 확인한 뒤 다시 점검하세요.'),
    'unexpected_platform': ('Linux 채점 엔진 응답을 확인하지 못했습니다.', 'Linux 컨테이너를 사용할 수 있는 런타임에 연결했는지 확인하세요.'),
}


def _probe_code(runtime):
    executable = shutil.which(runtime)
    if executable is None:
        return 'cli_missing'
    result = SubprocessExecutor().run(
        [executable, 'info', '--format', _INFO_FORMAT[runtime]],
        timeout_seconds=3, max_stdout_bytes=128, max_stderr_bytes=4096,
    )
    if result.timed_out:
        return 'timeout'
    if result.returncode != 0:
        diagnostic = result.stderr.lower()
        if any(label in diagnostic for label in (b'permission denied', b'access denied', b'operation not permitted')):
            return 'permission_denied'
        return 'unavailable'
    if result.stdout_truncated or result.stdout.strip() != b'linux':
        return 'unexpected_platform'
    return 'ok'


def check_grading_engine(runtime):
    if runtime not in _INFO_FORMAT:
        raise ValueError('Docker or Podman is required for the grading engine probe')
    try:
        code = _probe_code(runtime)
    except FileNotFoundError:
        code = 'cli_missing'
    except PermissionError:
        code = 'permission_denied'
    except (subprocess.TimeoutExpired, TimeoutError):
        code = 'timeout'
    except (OSError, subprocess.SubprocessError, RuntimeError):
        code = 'unavailable'
    summary, action = _MESSAGES[code]
    return {'runtime': runtime, 'code': code, 'summary': summary, 'action': action}


_IMAGE_MESSAGES = {
    'ok': ('서버에 저장된 Linux 이미지의 SHA-256이 설정과 일치합니다. Python 3.12 실행은 별도 검증이 필요합니다.', ''),
    'runner_image_invalid_reference': ('교수자 검증 이미지 설정이 올바르지 않습니다.',
        '운영 CSV의 instructor_runner_image에 승인한 이미지 이름과 @sha256: 뒤 64자리 값을 함께 지정하세요.'),
    'runner_image_missing': ('서버에서 교수자 검증 이미지를 찾지 못했습니다.',
        '채점 서비스 계정으로 instructor_runner_image에 지정한 이미지를 미리 내려받고 다시 점검하세요.'),
    'runner_image_digest_mismatch': ('저장된 이미지의 SHA-256이 설정과 다릅니다.',
        '승인한 이미지의 RepoDigests와 instructor_runner_image를 대조하고 해당 이미지를 다시 준비하세요.'),
    'runner_image_platform_mismatch': ('교수자 검증용 Linux 이미지가 필요합니다.',
        'Python 3.12를 포함한 runtime/fixed-stdio의 Linux 이미지를 준비하고 승인한 버전으로 설정하세요.'),
    'runner_image_inspect_timeout': ('교수자 검증 이미지 조회 시간이 초과되었습니다.',
        '채점 서버의 부하와 엔진 연결을 확인한 뒤 다시 점검하세요.'),
    'runner_image_inspect_failed': ('교수자 검증 이미지 정보를 확인할 수 없습니다.',
        '채점 서비스 계정에서 지정한 이미지의 OS와 RepoDigests를 조회할 수 있는지 확인하세요.'),
}


def check_instructor_image(runtime, runner_image):
    """Read only local image metadata, without pulling or executing an image."""
    try:
        RunnerImageAvailabilityChecker(runtime=runtime, timeout_seconds=3).check(runner_image)
        code = 'ok'
    except RunnerImageAvailabilityError as exc:
        code = exc.code if exc.code in _IMAGE_MESSAGES else 'runner_image_inspect_failed'
    except RecursionError:
        # Even a bounded JSON response can exceed the parser's nesting limit.
        code = 'runner_image_inspect_failed'
    summary, action = _IMAGE_MESSAGES[code]
    return {'code': code, 'summary': summary, 'action': action}
