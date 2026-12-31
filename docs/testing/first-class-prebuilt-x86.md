# 사전 빌드로 Ubuntu 첫 수업을 복원하고 다시 채점하기

[설치 전 점검](../operations/first-class-prebuilt.md) · [설치 파일 대조](../operations/first-class-web-audit.md) · [백업과 교체](../operations/first-class-recovery.md) · [출하 판단](../operations/commercial-readiness.md)

**검토판 `7b9bba1fb0d4` · 2026년 12월 30일**

두 판 모두 원본 서버에서 100점을 받은 모의 학생이 교체 서버에서 재제출했습니다. 학생의 결과는 최신 점수 60점, 이전 최고점 100점이었습니다. 두 번째 학생은 미제출 상태였습니다.

| 시험한 판 | 원본 서버 | 교체 서버 | 재백업 접수 기록 | 정리 완료 |
| --- | --- | --- | ---: | ---: |
| [표준판](assets/seat159/hosts/standard/summary.json) | 최초 설치·기동·100점 | 복원·재제출 60점 | 2건 | 67,115,627바이트 |
| [Google 연동판](assets/seat159/hosts/google/summary.json) | 최초 설치·기동·100점 | 복원·재제출 60점 | 2건 | 67,115,613바이트 |

정리 수치는 두 서버의 시험용 결과 디스크와 로그가 차지한 **논리 크기**입니다. 전체 디스크의 여유 공간 변화와 다릅니다.

## 무엇을 확인했나

- Apple Silicon Mac에서 QEMU 8.2.2로 **Ubuntu 24.04 AMD64 서버 네 대**를 차례로 구동했습니다. 부팅, 장비 식별값, 인증서 지문은 모두 달랐습니다. 각 서버에는 가상 CPU 2개, systemd 255, Docker 29.1.3, Node.js 26.15.1과 npm 11.21.3이 있었습니다. AVX 없이 실행했습니다.
- 각 판의 원본 설치 파일 6개와 [공급자 측에서 만든 웹 도구](first-class-prebuilt.md) 지문을 확인했습니다. 서버에서 Next.js 소스 빌드를 건너뛰고 오프라인 의존성을 설치했습니다. 재실행했을 때 기존 설치를 덮어쓰지 않는지, 첫 관리자 등록 전과 복원 대기 중 서비스가 열리지 않는지 확인했습니다.
- 관리자 MFA, 모의 수업 내려받기, 학생 두 명의 명단과 개별 PDF, 성적 분리와 비공개 항목을 확인했습니다. IDE가 사용하는 API로 Python 답안을 제출하고 가상 서버 내부의 Docker 채점기로 채점했습니다.
- 원본 데이터 폴더를 통째로 전달하지 않았습니다. 백업과 검증 기록, 시험용 접근 정보를 전달했습니다. 서비스가 실행 중인 상태, 잘못된 백업, 예비 자료·마감 기록 불일치, 검토 기록 누락과 불일치를 각각 거부했습니다. 정상 자료로 복원 연습과 복원을 마친 뒤 관리자 인증과 학생별 접근을 재검사했습니다.
- [서비스가 임시로 열리는지](first-class-prebuilt.md)와 [이전 직접 빌드 실패](first-class-x86.md)는 별도 기록입니다. 이전 조건에서 발생한 `SIGSEGV`의 원인은 확정하지 못했습니다. 이 판은 해당 컴파일 단계를 생략합니다.
- **출하 보류** · 실제 기관 키로 서명한 매체, 물리 Intel·AMD 장비, 교내망, Google 계정 인증과 Classroom 권한은 별도입니다. 합성 학생 계정으로 서버의 실제 HTTP 응답과 API를 확인했습니다. 실습실 IDE 두 대, 학생 교대와 반납, 현장 운영 승인은 확인하지 않았습니다.

## 설치 파일 대조 도구

전산 담당자는 [PC 화면](assets/seat159/audit-1366.png)이나 [휴대전화 화면](assets/seat159/audit-390.png)에서 판을 고르고 지문을 확인합니다. `already-installed`만으로 새 웹이 적용됐다고 결론 내리지 않도록 만든 **읽기 전용 검사**입니다. 서버 기동·채점·복원 성공 여부는 위 서버 시험에서 따로 판정했습니다.

- [파일 단위 대조](assets/seat159/audit.json)는 검토판 원본과 Python 패키지, 사전 빌드된 웹으로 격리된 시험 경로를 만들었습니다. Mac에서 CPU 판별만 시험용으로 대체했습니다. 설치별 키를 교체해도 비교가 되는지 확인하고, 각 판에서 오류 7가지를 재현했습니다.
- [Ubuntu 명령 검사](assets/seat159/ubuntu-cli.json)는 각 판의 파일을 네트워크 없이 Ubuntu 24.04 AMD64 컨테이너에 준비하고 일반 계정으로 배포한 `Autograde-Check-Web.pyz`를 실행했습니다. 실제 운영 자료나 위의 기동 중인 서버는 사용하지 않았습니다. 일반 출력과 JSON, 잘못된 판, 설치 경로 오류, 갱신 중인 상태와 웹 파일 변경을 확인했습니다. 실행 전후 시험 경로와 파일의 메타데이터를 대조했습니다.
- [회귀시험 953건](assets/seat159/suite.json)이 통과했습니다. 안내 화면은 Chrome의 320·390·768·1366px 너비에서 키보드 이동, 복사 성공·실패와 판 변경 시 확인 해제를 점검했습니다. [이전 모의 수업 디스크 정리](../operations/build-storage.md#이전-모의-수업의-대기-시간이-끝났을-때)는 별도의 합성 사본으로 점유, 변경 및 보호 조건을 검증했습니다.

## 기록만 대조

저장소 루트의 일반 계정에서 진행합니다. 해당 판의 원본 매체와 두 웹 도구가 `../output`에 있어야 합니다. Docker나 Node.js를 시작하지 않습니다. 앞선 [웹 빌드 기록](first-class-prebuilt.md#기록만-대조)을 확인한 후 아래를 실행하세요.

```bash
set -eu
media=$(cd ../output && pwd -P)
audit="$media/Autograde-Ubuntu-Web-Audit-7b9bba1fb0d4"
records="$PWD/docs/testing/assets/seat159"
shasum -a 256 -c "$records/source.sha256"
(cd "$records" && shasum -a 256 -c SHA256SUMS)
cmp "$audit/SHA256SUMS" "$records/operator.sha256"
python3.12 -ISB scripts/build_prebuilt_audit.py --media "$media" --verify "$audit"
python3.12 -ISB tests/isolated/classroom_vm/check_prebuilt_audit.py \
  --media "$media" --tool "$audit/Autograde-Check-Web.pyz" --output "$records/ubuntu-cli.json"
python3.12 -ISB tests/isolated/classroom_vm/check_prebuilt_x86.py \
  --media "$media" --output "$records/hosts" --verify
```

대조 도구는 원본 인수 도구에 담긴 검사 코드와 웹 파일의 지문으로 다시 조립한 결과가 전달본과 같은지 검증합니다. 출력된 지문 두 개는 실행 파일과 `SHA256SUMS`에 해당합니다. 새 폴더에 도구를 구성하려면 위 조립 명령에서 `--verify "$audit"` 대신 새 폴더의 절대 경로를 `--output`에 지정합니다. 기존 배포본을 덮어쓰지 않습니다. 저장 기록을 대조하는 것만으로 현장의 설치 파일, 발행자 신원, 새 장비의 동작을 확인할 수는 없습니다.

## 작업 사본의 수명

- 한 번에 가상 서버 한 대만 실행합니다. 입력 TAR, Node.js 원본 사본, 초기 표식과 조립 코드는 기동마다 별도의 임시 폴더에 놓고 가상 서버 실행이 끝날 때 정리합니다. 원래 설치 매체, 빌더, 런타임과 복원에 쓸 시험 결과는 여기에 넣지 않습니다.
- 첫 서버의 결과 디스크와 로그는 교체 검증을 마칠 때까지 유지합니다. 각 판이 통과하면 검증 결과를 먼저 기록한 뒤 작업 파일의 소유자·경로·변경·점유 여부를 확인합니다. `summary.json`에서 `scratch_removed=true`를 확인하세요. `temporary_file_bytes`는 이 시점의 결과 디스크 두 개와 로그의 논리 크기입니다. 기동용 입력과 컨테이너 내부 임시 디스크는 이 수치에서 제외됩니다.
- 일반적인 실패 때에는 콘솔과 결과를 보존합니다. 원인을 해결한 뒤 같은 입력과 작업 경로로 재시험합니다. 같은 입력의 실패 사본도 통과 기록과 사본의 일치 여부를 확인한 뒤에만 정리합니다. 강제 종료로 표식이 없거나 파일이 바뀌면 자동 정리를 중단합니다. 다른 시험, 실제 학생 자료, 배포본과 백업은 정리 대상에 포함하지 않습니다.
- 문서에는 검증한 단계와 지문이 있는 작은 JSON만 남깁니다. 시험 디스크, 전체 로그, 수업 백업, 인증 정보는 첨부하지 않습니다. [전체 시험 공간 확인](../operations/build-storage.md#현재-시험용-디스크-확인)의 `root.img` 항목은 다른 시험이 남긴 가상 디스크를 구분하는 용도입니다.

## 정리만 재개

`waiting.json` 또는 `pending-*.json`이 남고 기존 프로세스가 종료됐을 때만 사용합니다. 아래 경로는 시험한 Mac 기준입니다. 원래 사용한 경로와 빌더가 필요합니다. 검증이 끝난 가상 서버를 새로 만들지 않습니다.

```bash
set -eu
python3.12 -ISB tests/isolated/classroom_vm/check_prebuilt_x86.py \
  --media "$(cd ../output && pwd -P)" --output "$PWD/build/seat159/guests" \
  --work "$PWD/build/fresh80-amd/builder3" --cleanup --wait 86400
```

## 실제 재시험

첫 번째 Python 명령은 설치와 교체를 검증하고 두 번째 명령은 별도로 설치 파일을 대조합니다. 한 작업이 종료된 후 다음 작업을 진행합니다. 호스트는 Apple Silicon Mac이며 승인한 전용 빌더, Node.js 26.15.1 Linux x64 압축 원본과 원본 설치판을 사용합니다. 가상 서버 이미지 준비 중에는 Ubuntu 패키지 저장소 접속이 필요합니다. 합성 수업을 진행하는 가상 서버에는 외부 인터페이스가 없습니다.

```bash
set -eu
umask 077
media=$(cd ../output && pwd -P)
work="$PWD/build/fresh80-amd/builder3"
node="$PWD/build/python-professor-check/post18/ubuntu/node-v26.15.1-linux-x64.tar.gz"
testdir="$PWD/build/seat159"
mkdir -p "$testdir"
python3.12 -ISB tests/isolated/classroom_vm/check_prebuilt_x86.py \
  --media "$media" --output "$testdir/guests" --work "$work" --node "$node"
python3.12 -ISB tests/isolated/classroom_vm/check_prebuilt_audit.py \
  --media "$media" --tool "$media/Autograde-Ubuntu-Web-Audit-7b9bba1fb0d4/Autograde-Check-Web.pyz" \
  --work "$work" --output "$testdir/ubuntu-cli.json"
```

완료한 판의 서버 시험은 같은 경로에서 기록을 재사용합니다. 대조 시험의 JSON은 새 경로에만 작성합니다. 이 기록이 이미 있다면 마지막 명령에서 `--work "$work"`를 빼고 대조만 합니다. 전체 재시험이 필요할 때만 `testdir`을 `build` 아래 새 전용 폴더로 지정하세요.
