"""Reduce one interrupted institution ZIP install to a safe operator hint.

Accept stderr or the combined output of one invocation. This never examines
the installation and cannot authorize a retry. Do not retain the input.
"""
import re
from typing import BinaryIO

from scripts.portal_installer.install_diagnosis import Diagnosis, _COLOR, _SIGNALS


_BUDGET = 32 << 20
_NPM_ERROR = r"npm failed \(exit -?[0-9]+\); check its output\."
_NPM_FAILURE = re.compile(
    _NPM_ERROR + r'|\{"ok": false, "error": "RuntimeError", "message": "' + _NPM_ERROR + r'"\}'
)
_SIGNAL_LINE = re.compile(r"(?:\[deploy\] category|npm (?:error|ERR!) signal) ([A-Z]+)")
_CHECK = (
    "설치 폴더와 프로필을 그대로 두세요. 설치 계정에서 node --version과 npm --version을 확인하세요. "
    "Node.js는 24.15.0 이상의 24.x 또는 26.x 정식 버전을 사용하세요. "
    "설치 위치와 임시 폴더의 여유 공간을 확인하세요. inspect 점검을 통과하면 같은 프로필로 preflight를 실행하세요."
)
_MESSAGES = {
    "read_error": "설치 출력을 끝까지 읽지 못했습니다. 한 번의 설치에서 나온 오류 출력만 다시 확인하세요.",
    "output_limit": "설치 출력이 32 MiB를 초과했습니다. 한 번의 설치에서 나온 오류 출력만 다시 확인하세요.",
    "npm_failed": "npm 실행이 중단됐습니다. 의존성 설치와 웹 빌드 중 어느 단계인지는 확인되지 않았습니다. " + _CHECK,
    "dependencies": "웹 의존성 설치 중 출력이 확인됐습니다. 패키지 저장소 연결과 설치 계정의 권한을 점검하세요. " + _CHECK,
    "web_build_failed": "웹 빌드 중단 원인은 확인되지 않았습니다. " + _CHECK,
    "node_runtime": "Node.js 실행 환경과 Ubuntu의 libatomic1 설치 여부를 점검하세요. " + _CHECK,
}


class _PortalDiagnosis(Diagnosis):
    """Use the pinned reader's 8 KiB line framing and first specific error."""

    def __init__(self):
        super().__init__()
        self.npm_failed = False
        self.signals = set()

    def _line(self):
        # The reader clears oversized lines before this hook. Category labels
        # summarize the whole invocation, not the process that received a signal.
        if self._pending:
            text = _COLOR.sub("", self._pending.decode("utf-8", errors="replace")).strip()
            if text == "[deploy] category npm failed" or _NPM_FAILURE.fullmatch(text):
                self.npm_failed = True
            match = _SIGNAL_LINE.fullmatch(text)
            if match and match[1] in _SIGNALS:
                self.signals.add(match[1])
                if text.startswith("npm "):
                    self.npm_failed = True
        super()._line()

    def report(self):
        result = super().finish()
        code = result["code"]
        if code == "web_signal":
            # Only the original reader's complete Next.js worker line qualifies.
            signal = self._cause
            message = f"Next.js 빌드 작업자가 {signal} 신호로 종료됐습니다. 원인은 확인되지 않았습니다. "
            return dict(stage="web_build", code=code, signal=signal, message=message + _CHECK)
        if self.npm_failed and code in ("unknown", "dependencies", "python", "web_build_failed") and not self._cause:
            if len(self.signals) == 1:
                signal = next(iter(self.signals))
                message = (f"npm 단계에서 {signal} 신호가 관측됐습니다. "
                           "Next.js 빌드 작업자 종료 여부와 원인은 확인되지 않았습니다. ")
                return dict(stage="npm", code="npm_signal", signal=signal, message=message + _CHECK)
            if code != "web_build_failed":
                return _incomplete("npm_failed", stage="npm")
        return dict(stage=result["stage"], code=code, signal=None, message=_MESSAGES.get(code, result["message"]))


def _incomplete(code, stage="unknown"):
    return dict(stage=stage, code=code, signal=None, message=_MESSAGES[code])


def diagnose(stream: BinaryIO) -> dict[str, str | None]:
    """Consume at most 32 MiB plus one probe byte. Never close the caller's stream."""
    reader = _PortalDiagnosis()
    remaining = _BUDGET
    while True:
        try:
            chunk = stream.read(min(8192, remaining + 1))
        except (OSError, ValueError):
            return _incomplete("read_error")
        if not isinstance(chunk, bytes):
            return _incomplete("read_error")
        if not chunk:
            return reader.report()
        if len(chunk) > remaining:
            return _incomplete("output_limit")
        remaining -= len(chunk)
        reader.feed(chunk)
