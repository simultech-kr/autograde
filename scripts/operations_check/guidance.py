"""Korean instructions for the worker's detailed infrastructure events."""

PHASES = {
    "fixed_stdio_execution_timeout": (
        "Docker 명령 시간 초과",
        "채점 서버의 부하와 컨테이너 시작·종료에 걸리는 시간을 확인하세요.",
    ),
    "fixed_stdio_execution_nonzero": (
        "Docker 명령 비정상 종료",
        "이전 컨테이너가 종료됐는지 확인한 뒤 같은 이미지로 예제 답안을 채점하세요.",
    ),
    "fixed_stdio_execution_output_limit": (
        "Docker 응답 잘림",
        "예제 채점에서 Docker의 출력이나 오류 메시지가 중간에 끊기는지 확인하세요.",
    ),
    "container_runtime_unavailable": (
        "채점 엔진 호출 실패",
        "채점 서비스 계정에서 Docker 또는 Podman의 실행 경로와 접근 권한을 확인하세요.",
    ),
    "container_runtime_protocol_error": (
        "채점 엔진 응답 오류",
        "채점 엔진과 명령줄 도구의 버전이 서로 호환되는지 확인하세요.",
    ),
    "runner_image_runtime_unavailable": (
        "이미지 조회 도구 실행 실패",
        "채점 서비스 계정에서 채점 엔진에 연결해 로컬 이미지 목록을 볼 수 있는지 확인하세요.",
    ),
    "runner_image_inspect_timeout": (
        "이미지 조회 시간 초과",
        "채점 엔진의 부하를 확인한 뒤 지정 이미지의 정보를 다시 조회하세요.",
    ),
    "runner_image_inspect_failed": (
        "이미지 조회 상태 오류",
        "채점 서비스 계정에서 이미지 조회 명령의 종료 상태와 응답을 확인하세요.",
    ),
    "runner_image_inspect_malformed": (
        "이미지 정보 형식 오류",
        "이미지 조회 결과에 운영체제와 지문 목록이 올바른 형식으로 표시되는지 확인하세요.",
    ),
    "runner_image_inspect_output_limit": (
        "이미지 조회 응답 잘림",
        "이미지 조회 도구의 출력 설정과 지문 목록의 길이를 확인하세요.",
    ),
    "runner_image_missing": (
        "지정 이미지 조회 실패",
        "채점 서비스 계정에서 Docker 연결과 조회 권한을 먼저 확인한 뒤 지정 이미지가 있는지 확인하세요.",
    ),
    "runner_image_platform_mismatch": (
        "이미지 운영체제 불일치",
        "지정 이미지가 Linux용인지 확인하고 기관이 승인한 Linux 이미지를 준비하세요.",
    ),
    "runner_image_digest_mismatch": (
        "이미지 지문 불일치",
        "서버에 저장된 이미지의 SHA-256 지문을 접수 당시 지정한 지문과 대조하세요.",
    ),
    "runner_image_invalid_reference": (
        "이미지 지정 형식 오류",
        "과제의 채점 이미지 설정에 저장소 이름과 64자리 SHA-256 지문이 함께 있는지 확인하세요.",
    ),
}
