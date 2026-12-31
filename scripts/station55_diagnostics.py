"""Public, fixed troubleshooting text. Never interpolate subprocess output or account data."""

GUIDANCE = {
    "install_failed": "첫 설치에 실패했습니다. 시험 장비의 Node.js와 npm 버전, 임시 폴더의 실행 권한과 여유 공간을 확인하세요.",
    "install_timeout": "첫 설치가 제한 시간을 넘었습니다. 다른 빌드를 중지하고 전용 장비의 CPU와 메모리를 확인하세요.",
    "inspect_failed": "설치 파일 또는 변경 감지 시험이 실패했습니다. 원본 지문을 확인하고 새 시험 장비에서 다시 실행하세요.",
    "start_failed": "첫 실행에 실패했습니다. 내부 포트와 Nginx, 장비 시각을 확인하세요.",
    "login_failed": "로그인 양식 또는 쿠키 분리 점검이 실패했습니다. 설치판과 로컬 HTTPS 프록시를 확인하세요.",
    "first_class_failed": "첫 수업 또는 채점 중 중단됐습니다. 로컬 Docker 상태와 채점 이미지 지문, 메모리 여유를 확인하세요.",
    "ide_failed": "이전 IDE 세션 처리에 실패했습니다. 로그아웃과 복원 후 접속 차단을 확인하기 전까지 학생 접수를 보류하세요.",
    "permissions_failed": "교수자 권한 또는 관리자 이력 확인에 실패했습니다. 담당 분반과 관리자 접근 권한을 별도 시험 계정으로 확인하세요.",
    "stop_failed": "시험 서비스 종료를 확인하지 못했습니다. 시험용 포트와 남은 프로세스를 확인한 후 새 장비에서 다시 시도하세요.",
    "backup_failed": "첫 백업 검증이 실패했습니다. 임시 저장 공간과 백업 파일을 쓸 권한을 확인하세요.",
    "reinstall_timeout": "복원용 새 설치가 제한 시간을 넘었습니다. 백업은 변경하지 말고 전용 장비의 CPU와 메모리를 확인하세요.",
    "reinstall_failed": "백업 후 새 설치를 마치지 못했습니다. 원본 설치 파일과 임시 공간을 확인하고 빈 시험 장비에서 재시도하세요.",
    "restore_failed": "백업 복원 검증이 실패했습니다. 백업 원본을 보존하고 별도 장비에서 무결성과 복원 권한을 확인하세요.",
    "restored_backup_failed": "복원 후 새 백업 검증이 실패했습니다. 새 백업과 복원 전 백업을 구분하고 여유 공간을 확인하세요.",
    "restored_start_failed": "복원한 서버를 시작하지 못했습니다. 새 백업 상태와 포트, HTTPS 프록시를 확인하세요.",
    "resubmit_failed": "복원 후 재제출 검증에 실패했습니다. 채점 작업자와 제출 이력, 최신 점수와 이전 최고점을 확인하세요.",
    "navigation_failed": "교수자·학생 화면 점검이 실패했습니다. 동일 버전의 웹 빌드와 메뉴, 분반 접근 권한을 확인하세요.",
}


def classify(error, stage):
    """Do not mistake a timeout within another operation for a timed-out install."""
    from subprocess import TimeoutExpired
    if stage in ("install", "reinstall") and isinstance(error, (TimeoutExpired, TimeoutError)):
        return stage + "_timeout"
    code = stage + "_failed"
    return code if code in GUIDANCE else "trial"
