"""Fixed, non-identifying failure messages for a single reviewed transition."""
import os
import re
import sys

# This catalog is also the source of the offline recovery cards.
CATALOG = {
    "UPD-ARGUMENT": ("command", "명령 형식이 맞지 않습니다.",
        "안내서에서 현재 단계의 명령을 다시 확인하세요. 경로는 따옴표로 묶으세요."),
    "UPD-RUNTIME": ("preflight", "실행 계정 또는 Python 환경을 확인해야 합니다.",
        "설치 소유자의 일반 계정에서 Python 3.12와 SQLite 3.37 이상을 확인하고 -ISB로 실행하세요."),
    "UPD-ROOT": ("preflight", "설치 위치 또는 설치 기록을 확인할 수 없습니다.",
        "설치 당시 경로와 설치 기록을 확인하세요. 도구와 설치 ZIP은 설치 폴더 밖에 두세요."),
    "UPD-MEDIA": ("media", "설치 ZIP 또는 전환 대상이 현재 설치와 맞지 않습니다.",
        "기존 설치판과 같은 판을 선택하고 별도로 전달받은 지문과 파일 두 개를 대조하세요."),
    "UPD-BUSY": ("maintenance", "실행 중인 작업과 전환이 겹칩니다.",
        "제출 접수와 채점을 마친 뒤 자동 재시작을 중지하고 서버 상태를 확인하세요. 잠금 파일은 보존하세요."),
    "UPD-BACKUP": ("backup", "현재 판의 백업 또는 복원 연습을 확인할 수 없습니다.",
        "현재 서버에 맞는 최신 백업과 지문, 보관 경로를 확인하고 복원 연습을 완료하세요."),
    "UPD-BACKUP-STALE": ("backup", "백업 이후 수업 내용이 바뀌었거나 최신 백업이 아닙니다.",
        "모든 쓰기를 멈추고 현재 판의 새 백업을 만들어 복원 연습을 반복하세요. 이전 백업은 보존하세요."),
    "UPD-SPACE": ("storage", "작업 경로의 저장 공간이 부족합니다.",
        "설치와 임시 경로의 여유 공간을 확인하세요. 복귀용 프로그램과 백업을 지우지 마세요."),
    "UPD-NPM": ("web", "웹 의존성 설치 또는 빌드 중 npm이 종료됐습니다.",
        "Node.js와 npm 버전, CPU, 오프라인 캐시와 여유 공간을 확인하세요. 별도 시험 장비에서 웹 빌드를 점검하세요."),
    "UPD-WEB-SIGNAL": ("web", "웹 빌드 작업자가 신호를 받고 종료됐습니다.",
        "표시된 신호와 CPU를 확인하고 같은 환경에서 웹 빌드를 따로 시험하세요. 신호만으로 원인을 확정할 수 없습니다."),
    "UPD-WEB-START": ("web_check", "설치된 Next.js가 시험 포트에서 기동하지 못했습니다.",
        "Node.js 실행 환경과 웹 빌드 결과를 확인하세요. 시험 포트는 자동으로 할당되며 외부 방화벽 변경은 필요하지 않습니다."),
    "UPD-WEB-HTTP": ("web_check", "기동한 Next.js가 내부 점검 요청에 정상 응답하지 않았습니다.",
        "같은 설치판의 웹 빌드와 내부 응답을 확인하세요. 점검이 끝날 때까지 학생 접수를 닫아 두세요."),
    "UPD-TIMEOUT": ("execution", "하위 작업의 응답 시간이 초과됐습니다.",
        "작업 종료 여부와 CPU·메모리·저장 공간을 확인하세요. 종료를 확인하기 전에는 전환을 반복하지 마세요."),
    "UPD-RECOVER": ("recovery", "중단된 전환의 복구가 필요합니다.",
        "서버와 자동 재시작을 중지하고 전환 작업 종료를 확인하세요. 같은 도구와 ZIP으로 중단 복구 절차를 따르세요."),
    "UPD-RECEIPT": ("verification", "전환 결과와 현재 설치 상태를 확정할 수 없습니다.",
        "다시 적용하지 마세요. 실행 중인 작업이 모두 끝난 뒤 upgrade-plan으로 설치판과 전환 기록을 확인하세요."),
    "UPD-UNKNOWN": ("unknown", "확인된 정보로는 실패 원인을 특정할 수 없습니다.",
        "실행 중인 작업과 현재 설치판을 확인하세요. 상태가 불분명하면 이 오류 응답만 전산 담당자에게 전달하세요."),
}
ACTIONS = ("upgrade-plan", "upgrade", "rollback-plan", "rollback", "recover-upgrade")
RESTORED = "전환 실패로 기존 버전을 복구했습니다. 서비스는 중지 상태입니다. "
PENDING = {
    "전환 기록이 남아 있습니다. 서버를 중지하고 recover-upgrade를 실행하세요.",
    "전환 복구가 필요합니다. 서버를 중지한 상태로 새 설치본의 recover-upgrade를 실행하세요.",
}
_SIGNAL = re.compile(rb"^Next\.js build worker exited with code: (?:null|[0-9]{1,3}) and signal: "
                     rb"(SIGABRT|SIGBUS|SIGILL|SIGKILL|SIGSEGV|SIGTERM|SIGTRAP)\r?$", re.MULTILINE)


def _classify(message, phase, stdout, stderr):
    """Never copy a value from an exception, argv or the raw build log into the response."""
    if phase == "command":
        return "UPD-ARGUMENT", None
    if message in PENDING:
        return "UPD-RECOVER", None
    if phase == "verification" or message.startswith(("전환 결과를 읽지 못했습니다.", "전환 결과와 현재 설치가 다릅니다.")):
        return "UPD-RECEIPT", None
    if message.startswith("설치 소유자 계정에서 Python "):
        return "UPD-RUNTIME", None
    if message.startswith(("backup_mismatch · backup_not_current · ", "backup_mismatch · backup_not_latest · ")):
        return "UPD-BACKUP-STALE", None
    if message.startswith(("backup_mismatch · ", "설치 폴더 밖에 저장한 최신 백업", "upgrade 또는 rollback에 --backup",
                           "현재 버전에서 중지 후 받은 최신 --backup")):
        return "UPD-BACKUP", None
    if message == "서버·채점 작업·설정 편집을 중지하고 다시 시도하세요.":
        return "UPD-BUSY", None
    if message.startswith(("[Errno 28] No space left on device", "ENOSPC ")):
        return "UPD-SPACE", None
    if phase == "engine":
        if message == "설치된 Next.js 포털을 시험용 로컬 포트에서 열지 못했습니다.":
            return "UPD-WEB-START", None
        if message.startswith("Next.js 시험 실패 · "):
            return "UPD-WEB-HTTP", None
        if re.fullmatch(r"npm failed \(exit -?[0-9]+\); check its output\.", message):
            signals = {v for data in (stdout, stderr) if type(data) is bytes for v in _SIGNAL.findall(data)}
            if len(signals) == 1:
                return "UPD-WEB-SIGNAL", signals.pop().decode("ascii")
            return "UPD-NPM", None
        if message.startswith("Command ") and re.search(r" timed out after [0-9.]+ seconds$", message):
            return "UPD-TIMEOUT", None
    if phase == "media" or message.startswith(("같은 판의 7b9bba1fb0d4", "지원하는 7b9bba1fb0d4")):
        return "UPD-MEDIA", None
    if phase == "preflight":
        return "UPD-ROOT", None
    return "UPD-UNKNOWN", None


def failure(operation, message, *, phase="engine", stdout=b"", stderr=b"", elapsed=0):
    message = message if type(message) is str else ""
    state = "unknown"
    if operation in ("upgrade", "rollback") and phase == "engine" and message.startswith(RESTORED):
        state = "previous_restored"
        message = message[len(RESTORED):]
    code, signal = _classify(message, phase, stdout, stderr)
    if code == "UPD-RECOVER":
        state = "recovery_required"
    stage, description, action = CATALOG[code]
    if state == "previous_restored":
        action = "기존 프로그램이 복구됐습니다. 중지 상태에서 설치판과 백업을 대조하세요. " + action
    elif state == "unknown" and phase in ("engine", "verification") and code != "UPD-RECEIPT":
        action = "작업 종료 후 upgrade-plan으로 현재 상태를 먼저 확인하세요. " + action
    machine = os.uname().machine if hasattr(os, "uname") else None
    return dict(ok=False, code=code, stage=stage, state=state,
                operation=operation if operation in ACTIONS else "unknown",
                platform=sys.platform if sys.platform in ("darwin", "linux") else "other",
                cpu={"arm64": "arm64", "aarch64": "arm64", "x86_64": "amd64"}.get(machine, "other"),
                elapsed_seconds=max(0, int(elapsed)), signal=signal,
                message=description, next_action=action, release="6927bcf50145")
