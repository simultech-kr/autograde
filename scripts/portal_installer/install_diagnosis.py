"""Reduce a failed installer's stderr to a fixed, non-identifying operator hint.

Never use a diagnostic as proof of installation or as authority to retry.
Only an incomplete line is held between calls. No terminal text is returned.
"""
import re


_LINE_LIMIT = 8192
_BREAK = re.compile(rb"[\r\n]")
_COLOR = re.compile(r"\x1b\[[0-9;:]*m")
_WORKER = re.compile(r"Next\.js build worker exited with code: (?:null|-?[0-9]+) and signal: ([A-Z]+)")
_SIGNALS = {
    value: f"Next.js 빌드 작업자가 {value} 신호로 종료됐습니다. 원인은 확인되지 않았습니다. "
           "설치 폴더와 설정을 보존하고 같은 판의 임시 빌드로 재현 여부를 확인하세요."
    for value in ("SIGSEGV", "SIGABRT", "SIGILL", "SIGBUS", "SIGKILL", "SIGTERM", "SIGTRAP")
}
_MESSAGES = {
    "unknown": "실패 원인을 확인할 수 없습니다. 기존 설정을 유지하고 마지막 단계와 점검 결과를 담당자에게 전달하세요.",
    "no_space": "저장 공간 또는 할당량이 부족합니다. 설치 위치와 임시 폴더의 여유 공간 및 파일 수 제한을 확인하세요.",
    "permission_denied": "접근이 거부됐습니다. 설치 계정으로 실행했는지 확인하고 폴더와 사용 도구의 권한을 점검하세요.",
    "node_runtime": "Node.js 실행 환경을 확인하세요. 설치 계정에서 node --version과 libatomic1 설치 여부를 확인하세요.",
    "prerequisite": "필수 환경을 확인하세요. 설치 전 점검을 다시 실행하고 로컬 Docker와 채점 이미지 등록 상태도 확인하세요.",
    "python": "Python 3.12와 python3.12-venv를 확인하고 설치판의 Python 패키지 원본을 점검하세요.",
    "dependencies": "웹 의존성 설치가 중단됐습니다. npm 실행 환경과 설치판에 포함된 오프라인 패키지를 확인하세요.",
    "web_build_failed": "웹 빌드가 중단됐습니다. 설치 폴더를 보존하고 같은 판의 임시 빌드로 재현 여부를 확인하세요.",
    "input": "설치판과 CPU, 준비 폴더와 설정이 일치하는지 확인하세요. 기존 파일을 덮어쓰지 마세요.",
}


class Diagnosis:
    """Incremental reader for one failed invocation. Ignore oversized lines in full."""

    __slots__ = ("_pending", "_dropping", "_stage", "_cause")

    def __init__(self):
        self._pending = bytearray()
        self._dropping = False
        self._stage = "unknown"
        self._cause = None

    def feed(self, data: bytes) -> None:
        if self._cause:
            return
        start = 0
        for boundary in _BREAK.finditer(data):
            self._part(data, start, boundary.start())
            self._line()
            if self._cause:
                return
            start = boundary.end()
        self._part(data, start, len(data))

    def _part(self, data, start, stop):
        if self._dropping:
            return
        if stop - start > _LINE_LIMIT - len(self._pending):
            self._pending.clear()
            self._dropping = True
            return
        self._pending.extend(data[start:stop])

    def _line(self):
        self._dropping = False
        if not self._pending:
            return
        text = _COLOR.sub("", self._pending.decode("utf-8", errors="replace")).strip()
        self._pending.clear()
        if not text:
            return
        # Install commands emit generic final hints even if the earlier step
        # identified a concrete cause. Avoid treating those hints as evidence.
        if " 중단 · " in text:
            if self._stage == "unknown":
                self._stage = "install" if text.startswith("install ") else "input"
            if "· PermissionError ·" in text:
                self._cause = "permission_denied"
            return

        line = text.lower()
        if line.startswith("npm failed (exit "):
            # The wrapper uses the same line for npm ci and npm run build.
            return
        if line.startswith(("> next build", "next.js build worker exited", "creating an optimized production build",
                            "▲ next.js", "failed to compile", "build error occurred", "> build error occurred")):
            self._stage = "web_build"
        elif line.startswith(("looking in links:", "processing ", "collecting ", "installing collected packages:",
                              "error: could not install packages", "error: no matching distribution", "pip failed ")):
            self._stage = "python"
        elif self._stage != "web_build" and line.startswith(("npm ", "added ", "no broken requirements found")):
            self._stage = "dependencies"

        # The first specific failure wins. Never copy a captured token into a result.
        match = _WORKER.fullmatch(text)
        if match and match[1] in _SIGNALS:
            self._cause = match[1]
        elif any(key in line for key in ("enospc", "no space left on device", "disk quota exceeded", "edquot")):
            self._cause = "no_space"
        elif any(key in line for key in ("eacces", "eperm", "permission denied", "operation not permitted")):
            self._cause = "permission_denied"
        elif any(key in line for key in ("libatomic.so.1", "node.js >=", "node: not found", "node: command not found",
                                         "unsupported node.js version", "required node.js version")):
            if self._stage in ("unknown", "install"):
                self._stage = "dependencies"
            self._cause = "node_runtime"
        elif "ensurepip" in line or "python3.12-venv" in line:
            self._stage = self._cause = "python"
        elif line.startswith(("install prerequisites first:", "docker 엔진", "기본 로컬 docker", "승인한 채점 이미지",
                              "승인한 linux 채점 이미지", "채점 이미지 정보", "ubuntu 24.04에서 일반 사용자")):
            self._stage, self._cause = "input", "prerequisite"
        elif line.startswith(("classroom.local", "설치 자료가 변경", "기존 설치와 버전", "준비할 때 사용한",
                              "준비한 설치 자료", "배포된 원래 파일", "배포본 내부 파일", "다른 사용자의 설치",
                              "ubuntu 24.04와 장비 cpu")) or "설치판과 cpu별 런타임의 지문" in line:
            self._stage = self._cause = "input"

    def finish(self) -> dict[str, str]:
        """Flush a final unterminated line. Calls are idempotent."""
        self._line()
        if self._cause in _SIGNALS:
            return dict(stage="web_build", code="web_signal", message=_SIGNALS[self._cause])
        code = self._cause or {"web_build": "web_build_failed", "python": "python",
                               "dependencies": "dependencies"}.get(self._stage, "unknown")
        return dict(stage=self._stage, code=code, message=_MESSAGES[code])
