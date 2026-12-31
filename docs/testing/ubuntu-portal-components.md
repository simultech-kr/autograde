# Ubuntu AMD64 포털 중단과 복구 시험

**확인 범위** · 운영 이력판 `3405e7cc80d5`의 표준판과 Google 연동판에서 배포 파일로 빌드한 포털의 연결과 일시 중단 후 복구를 확인했습니다. 실물 서버 설치와 채점 확인은 남아 있습니다. 기존 [AMD64 가상 서버의 두 실패](history-x86.md#두-번째-시험과-현재-조치)는 직전 판에서 발생했습니다. 그 시험은 다시 실행하지 않았으며 두 실패 기록은 그대로 유지합니다.

## 전산 담당자 판단 순서

1. 교수자와 학생 화면이 동시에 열리지 않으면 서버에서 [포털 연결 진단](../operations/portal-health.md)을 실행합니다. 설치된 웹 파일과 실제 응답이 일치하는지 확인합니다.
2. 아래 표에서 해당하는 상태의 조치를 따릅니다. 실습실에서 실제로 접속하는 주소의 인증서 검증은 유지하세요.
3. 복구한 다음에는 같은 서버에서 [설치 도우미의 파일과 접속 점검](../operations/opening-desk.md#3-시험-분반에서-함께-검수합니다)을 다시 실행합니다. `report.json`에서 기종은 `ubuntu-amd64`, 버전과 설치판은 학교가 받은 자료와 일치해야 합니다. 실습실 PC 두 대에서 별도로 로그인, 제출·재제출과 좌석 교대를 확인하고 운영 진단과 복원 시험까지 진행합니다.

| 서버에서 보이는 결과 | 의미와 조치 |
| --- | --- |
| 내부 두 번 모두 정상, HTTPS에서만 `tls` | 서버가 신뢰하는 인증서 목록, 인증서 체인과 학교 주소를 대조합니다. |
| 내부 두 번 모두 `connection`, HTTPS에서 `http_503` | 내부 포털에 연결되지 않습니다. Next.js 기동 상태와 내부 포트, 배포한 설정을 확인합니다. 제출 API와 Python 웹 서버는 별도 경로로 점검합니다. |
| 복구 후 세 차례 모두 `ok` | 포털과 정적 파일 응답이 정상입니다. 학생 좌석의 DNS·접속과 과제 제출은 별도로 확인해야 합니다. |

`143`은 이 시험에서 실행 중인 Next.js 16.4.6에 종료 요청을 직접 보낸 뒤 확인한 반환값입니다. 처음에는 모든 서비스가 0을 반환해야 한다고 검사해 종료 단계에서 중단됐습니다. 수정 후에도 종료 요청 전에 멈춘 프로세스, 강제 종료, 다른 종료 코드는 실패로 처리합니다. 현장 로그에서 원인을 모르는 종료를 이 숫자만 보고 정상으로 간주하지 마세요.

## 시험 범위

[두 판의 실제 응답](assets/grade206/components.json)을 기록했습니다. Apple Silicon Mac의 Docker에서 Ubuntu 24.04 AMD64용 프로그램을 실행했습니다. 빈 운영체제에 필요한 패키지를 준비하는 단계에서만 인터넷을 사용했습니다. 이후 각 판을 독립된 컨테이너에서 일반 계정으로 실행했습니다. 시험용 컨테이너에는 외부 네트워크, 호스트 폴더와 Docker 소켓을 연결하지 않았습니다.

- 원래 서버 ZIP과 오프라인 의존성으로 Node.js 26.15.1 환경에서 Next.js 16.4.6을 빌드하고 배포된 Python 휠을 설치했습니다. 시험용 설치 상태와 가상 관리자 계정, 임시 인증서를 사용했습니다. Google 연동판의 클라이언트 설정도 시험용입니다.
- 채점 런타임이 없는 환경에서 전체 서버의 격리 기동이 `runner_image_runtime_unavailable`로 중단되는지 먼저 검사합니다. 이어서 휠의 수업 API와 웹 구성 요소를 빈 수업 목록으로 별도 실행하고, Next.js와 Nginx를 루프백에 한정했습니다. 운영 DB와 실제 학생 정보는 사용하지 않았습니다.
- 내부와 HTTPS에서 API 준비, API 경로, 웹 준비, 교수자 로그인 화면, 학생 초기 응답, Next.js 상태, 교수자와 학생 포털의 8개 항목을 확인했습니다. 보관된 `Portal-Check.pyz`로 신뢰하지 않는 인증서 거절과 신뢰 설정 후 정상 동작을 대조했습니다.
- Next.js를 중단한 동안 포털 3개 경로만 실패하고 나머지 5개 항목은 정상이었습니다. 재시작 후 HTTPS 8개 항목과 진단 도구의 내부·HTTPS·내부 재확인을 다시 통과했습니다. 시험한 두 컨테이너와 준비용 컨테이너, 이번 시험용 이미지를 정리했습니다.

## 기록 대조

저장소 옆에 `output`을 보관한 경우 아래 명령으로 원본, 시험 코드와 [기록](assets/grade206/components.json)을 대조합니다. 서버·컨테이너·가상 머신을 실행하거나 임시 설치본을 만들지 않습니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
proof="$PWD/docs/testing/assets/grade206"
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd "$media" && shasum -a 256 -c "$proof/media.sha256")
python3.12 -ISB tests/isolated/check_portal_components206.py --media "$media" --verify "$proof/components.json"
```

[진단과 설치 도구 시험](assets/grade206/portal-tests.json)과 [결과 대조 시험](assets/grade206/replay-tests.json)은 별개입니다. 판 누락, 실물 설치로 잘못 표시한 결과, 배포본 교체, 일부 경로만 정상으로 돌아온 결과를 거부합니다.

## 구성 요소 변경 후 재시험

[설치 패키지와 기록](ubuntu-inventory.md#기록-대조), [진단 도구 원본](portal-health.md#파일과-기록-대조)을 먼저 대조합니다. 같은 버전과 시험 입력을 확인할 때는 위 기록 대조만 사용하세요. 현재 시험의 명령은 로컬 Docker 엔진과 지정 Ubuntu 이미지가 준비된 개발 Mac용입니다. 한 판씩 처리하며 빌드 중간 파일은 보관하지 않습니다.

```bash
set -eu
media="$(cd ../output && pwd -P)"
node_archive="$PWD/build/python-professor-check/post18/ubuntu/node-v26.15.1-linux-x64.tar.gz"
python3.12 -ISB tests/isolated/check_portal_components206.py --media "$media" --node "$node_archive"
```

설치 담당자의 실제 인수는 [실물 AMD64에서 점검할 순서](history-x86.md#실물-amd64에서-점검할-순서)를 따릅니다. 신규 설치는 현행 판에서 시작하고 갱신 검증은 직전 판이 정상 기동된 뒤 시작합니다.
