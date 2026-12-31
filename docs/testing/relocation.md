# Ubuntu 수업 서버 교체 시험

2026년 12월 29일 한국 시간 · [전산 담당자 안내서](../operations/relocation.md) · [표준판](assets/seat112/standard.json) · [Google 연동판](assets/seat112/google.json) · [시험 파일 대조 목록](assets/seat112/SHA256SUMS)

**평가 대상**은 기관용 Python 수업 설치판 `98d4db2c08589bce33d7154c1010dac491bd88f7` 두 종류입니다. 한 대의 Apple Silicon Mac에서 판별로 Ubuntu 24.04 ARM64 가상 머신 두 대를 새로 부팅했습니다. 두 번째 서버는 첫 서버의 시스템 디스크를 사용하지 않습니다. 같은 경로와 기관 ID에 새로 설치하고 부팅 ID와 TLS 발급자가 다른지 확인했습니다. 원본 ZIP과 채점 이미지를 변경하지 않았습니다.

## 확인한 내용

| 판별 결과 | 표준판 | Google 연동판 |
| --- | ---: | ---: |
| 루브릭 설정 | 기본값, 저장소 없음 | 활성화, 저장소 있음 |
| 학생 포털과 IDE 제출 경로 | 웹 20명, IDE 20명 | 웹 20명, IDE 20명 |
| 중단 후 재시작 때 공개가 남은 건수 | 38건 | 38건 |
| 복원 전후 접수·채점·공개와 코드 원본 | 각각 80건 | 각각 80건 |
| 학생이 내려받은 본인 답안과 다른 학생 답안 거절 | 80건, 40건 | 80건, 40건 |
| 거절된 기존 학생 세션·IDE 토큰·교수자 세션 | 40개, 20개, 1개 | 40개, 20개, 1개 |
| 마감 연장 후 합성 답안의 최신 점수와 이전 최고점 | 60점, 100점 | 60점, 100점 |
| 교체 서버에서 다시 만든 백업의 접수 수 | 81건 | 81건 |

1. HTTPS로 합성 학생 40명을 연결하고 Python 과제에 두 번씩 제출합니다. 마감 25초 전부터 두 번째 제출을 받고 관리 프로세스를 중단합니다. 재시작 후 80건 조회, 같은 요청 재전송과 잘못된 업로드의 미저장, 최신·최고 기준 교수자 정산을 확인합니다.
2. 원본에서 채점 완료 후 서비스를 내리고 백업합니다. 점검 도구가 원본의 현재 data 목록과 파일 내용, 절대 경로, 설치판·기관, 루브릭 설정과 백업 지문을 하나의 확인값으로 묶습니다. 파일의 수정 시각과 inode는 장비 간 비교에 넣지 않으며, 점검 중 현지 파일 교체 여부는 별도로 확인합니다.
3. 새 서버에서 복원 대기 중 관리자 생성, 서비스·프록시 시작, 직접 실행과 새 백업을 거부하는지 확인합니다. 백업 지문 오류는 설치 프로그램이, 최신 사본의 추가 파일은 점검기가 거부합니다. 두 경우 모두 복원 대기를 유지합니다. 점검기는 실제 복원을 실행하지 않습니다.
4. 복원 연습과 보고서 확인 후 같은 백업을 복원합니다. 서비스가 시작되기 전 데이터베이스에서 이전 학생 인증과 교수자 세션이 폐기됐는지 확인합니다. 이전 로그인 만료만으로 성공을 판단하지 않습니다. 원래 관리자와 새 MFA 코드로 로그인하고 교수자 분반 설정, 새 공개 주소, 학습 이력과 다운로드 권한을 확인합니다.
5. 별도 모의 과제 한 건의 기한을 연장합니다. 60점과 100점을 받았던 첫 학생이 다시 60점을 받습니다. 재제출 결과, 이전 최고점, 새 접수번호와 새 백업을 대조합니다. 시험 자료는 합성 데이터만 사용했습니다.

## 시험 중 관찰한 문제

여러 시험용 가상 머신이 동시에 동작하던 중 Google 연동판의 학생 포털 로그인 요청이 한 번 실패했습니다. 첫 실행은 성공 수에 넣지 않았습니다. 같은 입력 TAR와 ZIP을 확인한 뒤 해당 판을 단독으로 다시 시작했습니다. 실패 당시 HTTP 상태 번호가 없어 원인은 미확정입니다. 시험 프로그램은 로그인 단계의 오류를 기록 디스크 형식 오류보다 먼저 알리도록 개선했습니다. 현장에서는 대상 장비에서 예상 동시 로그인 규모로 HTTP 응답과 자원 사용량을 다시 측정하세요.

**범위**는 포털·IDE 클라이언트의 실제 HTTPS 요청과 격리된 서버 채점입니다. 물리 PC 40대, 손실을 동반한 전원 중단, 외부 Google 로그인·Classroom, DNS 전환, 물리 장비 간 전송, 서명과 납품 승인은 별도입니다. 이번 시험은 백업을 원본과 대조할 수 있는 계획된 이전에 해당합니다. 원본 유실, 오래된 백업만 남은 상황과 버전 변경을 포함하지 않습니다.

## 기존 기록 대조

저장소 루트에서 Bash로 실행합니다. 네트워크에 접속하거나 가상 디스크를 만들지 않습니다. 함께 받은 점검기와 실제 설치 ZIP 지문, 시험용 입력 목록, 결과 형식과 주요 조건을 확인합니다. 대조에 사용할 SHA-256은 독립적인 전달 경로에서도 확인하세요.

```bash
set -eu
media=../output/Autograde-Portal-Python-98d4db2c0858
kit=../output/Autograde-Ubuntu-Check-58b007f9d7f6/Autograde-Check.pyz
checks=docs/testing/assets/seat112
test_cli=tests/isolated/classroom_vm/check_relocation.py
(cd "$checks" && shasum -a 256 -c SHA256SUMS)
(cd "$media" && shasum -a 256 -c SHA256SUMS)
for edition in standard google
do
  python3.12 -ISB "$test_cli" --media "$media" --kit "$kit" \
    --edition "$edition" --verify "$checks/$edition.json"
done
python3.12 -ISB scripts/build_relocation_kit.py --media "$media" --kit "$kit" \
  --verify "$media-Relocation"
```

점검 도구 전달 폴더를 다시 만들 때만 마지막 명령에서 `--verify`를 `--output`으로 바꾸고 존재하지 않는 새 경로를 지정합니다. 위 .pyz는 시험용 오프라인 의존성·점검 코드와 채점 이미지를 읽을 때만 씁니다. 설치판은 media의 두 ZIP이며 운영자가 받는 이전 도구에는 .pyz를 포함하지 않습니다.

98d4db2c0858의 `README.ko.md`와 `START.html`은 [배포 당시의 안내 원고](../../scripts/portal_installer/relocation-98d4db2c0858.ko.md)에서 만듭니다. [온라인 운영 안내](../operations/relocation.md)는 같은 장비에서 포털을 갱신하는 방법 등 후속 안내를 포함합니다. 두 명령 모두 전달할 네 파일을 기존 지문과 먼저 대조합니다. 대조에 실패하면 원고·HTML 틀·이전 도구가 해당 판과 일치하는지 확인하세요. 기존 지문을 새로 계산해 덮어쓰지 마세요.

[전달 폴더 네 파일의 지문](assets/seat112/delivery.json) 가운데 `SHA256SUMS`의 SHA-256은 `aedcbd06137f8298bcbcc3813eb629ab01c9d173b5c2a2ec01d86b5e17a0d7d5`입니다. 기관 담당자는 이 값을 별도 경로로 받아 대조한 뒤 `START.html`을 엽니다. Chrome에서 320·390·840·1366px, 밝은 화면과 어두운 화면, 외부 요청 없이 단계 이동과 복귀, 명령 12개의 원고 일치 및 인쇄 모드의 일곱 절 표시를 확인했습니다.

## 새로 시험할 때

위 변수들을 유지하고 전용 Apple Silicon Mac에서 일반 계정으로 **한 판씩** 실행합니다. 이 명령은 실제 운영 서버를 대상으로 사용하지 않습니다. Python 3.12, Swift와 가상화 권한, 로컬 Docker, APFS 복제, [고정 Ubuntu 이미지와 Node 파일](../../tests/isolated/classroom_vm/prepare.sh)이 필요합니다. 기본 이미지 조립 단계에서는 Ubuntu 패키지를 받습니다. 두 가상 머신 시험은 루프백만 사용합니다. Node 경로는 실제 Linux ARM64 배포 파일로 바꾸세요.

```bash
umask 077
node=/path/to/node-v26.15.1-linux-arm64.tar.gz
private=$(mktemp -d /private/tmp/relocate.XXXXXXXX)
printf '%s\n' "$private"
edition=standard
python3.12 -ISB "$test_cli" --media "$media" --kit "$kit" --edition "$edition" \
  --node "$node" --output "$private/$edition"
python3.12 -ISB "$test_cli" --media "$media" --kit "$kit" --edition "$edition" \
  --verify "$private/$edition/relocation.json"
cat "$private/$edition/summary.json"
```

`passed=true`와 `disks_removed=true`를 확인합니다. `scratch_removed=false`이면 [사용 중인 준비 파일 확인](../operations/build-storage.md#수업-서버-이전을-시험할-때)을 따르세요. 두 번째 판은 edition을 google로 바꾸고 같은 순서로 실행합니다. 중단되면 진단용 개인 폴더를 보호하세요. `report.raw`, `input.tar`와 가상 디스크에는 합성 계정의 인증 정보 및 백업이 들어갈 수 있습니다. 외부로 전달하지 마세요.

이번 실행은 기본 이미지 한 개를 준비하고 진단용 두 쌍과 최종 두 쌍의 결과를 각각 다시 읽은 뒤 복제본을 정리했습니다. 로그인 단계에서 멈춘 사본은 같은 입력의 재시험 통과를 확인하고 진단 기록을 남겼습니다. 가상 디스크와 입력 파일의 논리 크기는 총 174.36GB였습니다. 정리 구간별 여유 공간 증감 합계는 +21.33GB입니다. 공유 블록과 다른 작업이 있어 두 수치는 다릅니다. 기본 디스크 제거 뒤 가상화 서비스가 사용하는 준비 경로에 10,651바이트가 남았습니다. 회귀 시험 411개에는 이전 도구, 손상·변경된 자료, 결과 공개 범위, 오프라인 안내서와 기존 시험 환경의 정리 절차를 포함했습니다.

[단위 시험](assets/seat112/regression.json) · [오프라인 문서 표시](assets/seat112/browser.json) · [휴대폰](assets/seat112/guide-390.png) · [데스크톱](assets/seat112/guide-1366.png) · [중간 산출물 정리](assets/seat112/storage.json)
