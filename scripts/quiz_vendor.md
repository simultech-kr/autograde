# Autograde Python 수업 평가판 R10.49.44 재현

개발사 내부 전용입니다. 교수자에게는 Faculty HTML만, 신규 평가 설치 담당자에게는 Setup ZIP을 전달합니다. 이 복구본에는 서버 소스와 제작 도구가 있으므로 고객용 배포 경로에 넣지 마세요. 서명되지 않은 자료입니다. 압축 해제 전에 다른 신뢰 경로로 확보한 전체 ZIP의 SHA-256과 대조하세요.

## 1. 제작 이력 확인

macOS 또는 Ubuntu에서 Python 3.12와 Git을 준비합니다. 압축을 푼 뒤 이 파일이 있는 디렉터리에서 실행합니다. 모든 출력 위치는 아직 없는 폴더여야 합니다.

    python3.12 -ISB verify.py --check
    python3.12 -ISB verify.py --checkout ../review-44
    git -C ../review-44 log --oneline --decorate
    git -C ../review-44 diff --stat R10.49.43 R10.49.44

R10.49.41부터 R10.49.44까지 네 태그는 발행본을 재현하기 위한 합성 커밋입니다. 작성자·시간·기여도 분석이나 원격 개발 이력의 근거로 사용하지 마세요. 기본 브랜치는 main이고 연결된 원격이 없습니다. 이전 판은 --checkout ../review-43 --version R10.49.43처럼 별도로 확인합니다.

## 2. 신규 설치본과 교수자 시연 자료 다시 만들기

Python 3.12, Git, uv 0.10.9를 실행 경로에 준비합니다. 일반 사용자로 실행합니다. 검증한 로컬 제작 입력만 사용합니다. 기존 설치 경로를 지정하지 마세요.

    python3.12 -ISB verify.py --rebuild ../rebuilt-44
    python3.12 -ISB verify.py --compare ../rebuilt-44
    cat ../rebuilt-44/PROOF.json

새로 만든 표준·Google 서버 압축본과 안내 파일, Setup ZIP, Faculty HTML 총 7개를 원본 지문과 대조합니다. --compare는 지정한 폴더의 해당 파일만 읽습니다. 추가 파일, 운영 DB, 서명, 배포 서버 상태를 검사하지 않습니다. 이전 판과 IDE, macOS 앱, Ubuntu 현장 묶음의 재제작은 범위 밖입니다.

## 3. 설치와 웹 빌드까지 점검

플랫폼에 맞는 검토된 Python 의존성 wheel과 npm 캐시, Node.js 24.15 이상 24.x 또는 26.x를 별도로 준비합니다. 두 검사는 독립적으로 선택할 수 있습니다. 실제 인증 정보나 운영 설정 파일은 필요하지 않습니다.

    python3.12 -ISB verify.py --rebuild ../tested-44 --wheelhouse /path/to/wheels --npm-cache /path/to/npm

PROOF.json에서 server.installed_offline이 true일 때만 두 판의 임시 설치 검사를 실행했습니다. web.next_built가 true이면 Next.js를 빌드하고 9개 경로와 내장 semver를 확인했습니다. 웹 빌드 산출물의 바이트 동일성은 검증하지 않습니다. 실계정 로그인·현장 시험·출시 승인을 대신하지 않습니다. 실패하면 기존 산출물과 섞지 말고 출력 메시지에 나온 도구 버전, 지문, 캐시를 확인하세요.
