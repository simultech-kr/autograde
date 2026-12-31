# 서버와 사전 빌드 웹 도구 통합 인수 시험

**검토판 `7b9bba1fb0d4` · 표준판과 Google 연동판 · 시험 서명 통과 · 운영 출하 보류**

[전산 담당자 절차](../operations/first-class-web-intake.md) · [PC 화면](assets/seat160/desk-1366.png) · [휴대폰 화면](assets/seat160/desk-390.png) · [판별 결과](assets/seat160/orders.json) · [회귀시험](assets/seat160/suite.json)

## 기록만 대조

저장소 루트에서 일반 계정으로 실행합니다. 이 경로에는 원본 매체와 수령 도구가 필요합니다. ZIP을 저장하거나 Docker와 가상 서버를 실행하지 않습니다.

```bash
set -eu
media=$(cd ../output && pwd -P)
desk="$media/Autograde-Ubuntu-Web-Intake-7b9bba1fb0d4"
records="$PWD/docs/testing/assets/seat160"
shasum -a 256 -c "$records/source.sha256"
(cd "$records" && shasum -a 256 -c SHA256SUMS)
cmp "$desk/SHA256SUMS" "$records/operator.sha256"
python3.12 -ISB scripts/build_prebuilt_intake.py verify --media "$media" --desk "$desk"
python3.12 -ISB tests/isolated/classroom_vm/check_prebuilt_intake.py \
  --media "$media" --desk "$desk" --output "$records/orders.json"
```

`verify`가 원본에서 다시 계산한 도구와 저장한 5개 파일을 비교합니다. 합계 84,227바이트이며 `orders_created=0`입니다. 마지막 명령이 출력하는 기록 지문은 `4af433733aec211b0f009133192074d22e8b37c773d04671f383725b4284ccc5`입니다. 이 검사는 보관 기록을 대조합니다. 시험용 개인키와 서명된 주문 사본은 남기지 않습니다.

## 직접 관찰한 결과

Mac에서 판별 일회용 Ed25519 키를 만들어 통합 목록 원문을 서명했습니다. 개인키 파일을 먼저 지우고, 서명·공개키와 별도로 확인한 지문만으로 공급사 명령을 실행했습니다. Mac과 격리된 Ubuntu 24.04 AMD64에서 각각 같은 두 ZIP으로 인수 도구를 실행했습니다. Ubuntu는 Mac에서 에뮬레이션했습니다.

| 항목 | 표준판 | Google 연동판 |
| --- | ---: | ---: |
| 서버 ZIP 크기(바이트) | 164,204,547 | 164,221,144 |
| 웹·대조 도구 ZIP 크기(바이트) | 3,524,824 | 3,524,830 |
| Mac과 Ubuntu에서 준비한 파일 | 각 13개 | 각 13개 |
| 변경한 서명·서버 ZIP·웹 ZIP, 기존 경로 거부 | 양쪽 4건씩 | 양쪽 4건씩 |
| 로컬 HTTP 응답 점검 | 6/6 | 6/6 |
| 별도 대조용 파일과 변경한 JS 구분 | 통과 | 통과 |

- **장비 판정**에서 OS·CPU·일반 계정·서버 압축 파일·Node.js 26.15.1 x64·npm 11.21.3을 확인했습니다. 컨테이너에 Docker 소켓과 시스템 버스가 없어 설치 준비는 예상대로 차단됐습니다. 인수 도구의 준비 동작과 임시 HTTP 검사를 각각 독립 실행했습니다. 안내 화면의 복사 명령은 장비 검사 실패 시 멈춥니다.
- **HTTP 검사**는 판마다 오프라인 `npm ci`를 한 번 실행했습니다. 새로 컴파일하지 않고 상태 응답, 교수자 화면, 학생 화면, 실습 교실, 응답 헤더와 정적 파일을 확인했습니다. 임시 서버와 전용 폴더가 정리됐습니다.
- **설치 대조**는 별도의 검사용 파일 트리에서 실시했습니다. 이번 시험에서는 서비스 설치, 채점과 복구를 실행하지 않았습니다. [기존 AMD64 가상 서버 설치와 복원 시험](first-class-prebuilt-x86.md)은 별도 기록입니다.
- **회귀시험**은 원본 매체를 지정한 인수·설치·복원·정리 관련 1,016건이 통과했고 건너뛴 시험은 없습니다. 이 중 새 인수 관련 시험은 63건입니다. 안내 화면의 두 판 전환과 명령 복사, 지문 오류, 준비 중단, 밝은 테마와 어두운 테마를 포함합니다.
- **미검증 범위**는 실제 발행자 신원과 서명, 기관의 물리 서버와 교내망, 운영 계정, Google 로그인과 Classroom 권한입니다. 시험 기록으로 배포를 승인하지 않습니다.

## 다시 시험할 때

서명 또는 인수 절차를 바꾼 경우에만 진행합니다. 기존 [빌드 점검](first-class-build-check.md)에 쓰인 승인된 AMD64 빌더와 Linux x64 Node.js 26.15.1 원본을 준비합니다. 위의 `media`, `desk` 변수를 유지하고 `builder`, `node_archive`에 해당 절대 경로를 지정합니다. `out`에는 기존 디렉터리 아래에 아직 없는 결과 파일의 절대 경로를 지정합니다. 기존 시험 기록에 덮어쓰지 않습니다.

```bash
python3.12 -ISB tests/isolated/classroom_vm/check_prebuilt_intake.py \
  --media "$media" --desk "$desk" --work "${builder:?}" \
  --node "${node_archive:?}" --output "${out:?}"
```

OpenSSH 클라이언트 `1:9.6p1-3ubuntu13.20`을 준비할 때만 외부 네트워크를 사용합니다. 이때 전달 자료를 연결하지 않습니다. 이후 각 판을 순서대로 검사합니다. Ubuntu 인수 시험에는 루프백만 허용하고 전달 목록에 포함된 입력만 메모리에서 전송합니다. 두 판과 임시 파일 정리를 모두 확인하면 판별 결과를 기록합니다.

## 용량과 보존 범위

검사 중에는 한 판의 전달용 ZIP 두 개만 만듭니다. Mac 준비 폴더를 먼저 지우고 Ubuntu로 전달하기 전에 Mac의 해당 주문 폴더도 정리합니다. 각 컨테이너와 판별 임시 파일, OpenSSH 시험 이미지는 검사 뒤 정리합니다. 원본 매체, 기존 빌더, 기관이 보관하는 자료와 공급사가 별도로 발행한 주문은 이 시험의 정리 대상에서 제외합니다.

[도구 지문](assets/seat160/operator.sha256) · [소스와 시험 지문](assets/seat160/source.sha256) · [검사 기록 지문](assets/seat160/SHA256SUMS) · [다른 시험의 정리 상태](../operations/build-storage.md#현재-시험용-디스크-확인)
