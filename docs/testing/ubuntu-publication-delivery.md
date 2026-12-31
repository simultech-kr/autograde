# Ubuntu 기관 설치 묶음 검증 · 43753621c90a

**기관 내부 시험을 진행할 수 있습니다.** 표준판과 Google 연동판 모두 한 ZIP 안에서 서버·채점기·의존성·운영 도구를 대조했습니다. 공급사 서명과 실물 장비 인수는 아직 남아 있습니다. [전산 담당자와 공급사 절차](../operations/ubuntu-publication-delivery.md) · [설치 화면](assets/seat128/signed/guide-1280.png) · [작은 화면](assets/seat128/signed/guide-375.png)

## 확인한 내용

| 시험 | 결과와 한계 |
| --- | --- |
| [ARM64 가상 서버](assets/seat128/arm64/update.json) | Mac에서 가상화한 Ubuntu 24.04 한 대에서 두 판을 순서대로 각각 새 경로에 설치했습니다. 표준판에서 채점기를 등록하고 Google 연동판에서도 같은 이미지를 사용했습니다. 준비를 마친 서버의 인터페이스는 루프백뿐입니다. |
| 관리자와 포털 | 관리자 생성, 설치 재실행, 변경된 설정 거부, 기동 후 내부와 HTTPS의 8개 점검 항목, 서비스 중지·재기동을 두 판에서 확인했습니다. 실제 학교망, OS 재부팅과 실사용자 MFA는 이번 검증 범위에서 제외했습니다. |
| Python 채점 | 설치된 서비스의 채점 점검 기능으로 두 판에서 정답·오답 각 5개 항목, 100점과 0점, 실행 컨테이너 정리를 확인했습니다. 기록의 `python_probe`가 이 결과입니다. 이번 시험의 `grade_tested=false`는 학생 API를 통해 제출하지 않았다는 뜻입니다. 수업 중 실제 제출·재제출과 복구에 관한 별도 시험은 [표준판 이전 기록](ubuntu-publication.md)에 있습니다. |
| [amd64 빌드](assets/seat128/amd64.json) | Apple Silicon의 Docker에서 Ubuntu 24.04 x86-64 두 판의 Python·Next.js 빌드, 서버·런타임 ZIP 각각 한 바이트 변경 거부와 정리를 확인했습니다. APT 준비에만 네트워크를 허용했습니다. 빌드에는 외부 연결과 Docker 소켓이 없습니다. 이 시험에서 서버를 기동하거나 채점하지 않았습니다. |
| [설치판 검증 화면](assets/seat128/signed/standard-amd64/summary.json) | 각 조합에 일회용 시험 키로 독립 서명을 만들어 Chrome과 터미널에서 원본을 검증했습니다. ZIP의 마지막 한 바이트를 바꾸면 두 경로 모두 거부했습니다. Chrome은 잘못된 지문, 재선택, 초기화, 파일 변경 후 이전 결과 숨김도 확인했습니다. 테스트 키와 서명 사본은 보관하지 않습니다. |
| 안내서 | 실제 ZIP의 START.html에서 320·375·768·1024·1280px와 밝은·어두운 테마를 확인했습니다. 4개 상단 메뉴의 순서와 이동, 제목 가림, 가로 넘침, 외부 요청과 스크립트 오류를 점검했습니다. |
| [회귀시험](assets/seat128/regression.json) | 18개 모듈 462건 통과, 실패·오류·건너뜀 0건. 검증 도중 원본 교체, 공개키 주석 제거, 다른 서명 용도 거부, 작업 폴더 사용 중·해제·기록 변경과 대조 실패를 포함합니다. |

Google 연동판은 합성 로컬 설정의 필수 여부만 시험했습니다. 기관의 Google 계정 동의, 실제 Classroom 권한 범위와 연동 해제는 인터넷 연결을 허용한 별도 환경에서 확인해야 합니다. 실물 x86-64 장비의 새 설치, 학교의 TLS와 방화벽, 학생 IDE 두 좌석의 제출·재제출과 좌석 교대, 운영 백업 복원 및 담당자 서명도 남아 있습니다.

## 정리 결과

[자동 정리 대조](assets/seat128/storage.json)에서 네 종류의 시험 ZIP은 한 번에 하나씩 만들고 성공할 때마다 제거했습니다. 한 순회 기준으로 ZIP 합계는 651,298,374바이트, 가장 큰 ZIP은 164,123,187바이트입니다. 공급사에서 추가로 보관한 배포 목록과 확인 도구는 모두 57,144바이트입니다. 포털 원본, 공용 의존성과 운영 ZIP은 유지합니다.

[가상 디스크와 시험 자료](assets/seat128/arm64/summary.json)는 총 34,841,205,780바이트를 정리했습니다. 안쪽 VM 정리량이 이 값에 포함됩니다. 논리 파일 크기이며 디스크 공간 증가량을 뜻하지 않습니다. 첫 회귀시험을 마친 직후 시험용 .app 파일이 열려 있었습니다. 닫힌 뒤 해당 실행의 결과를 다시 대조하고 그 사본만 정리했습니다. 새 시험 스크립트는 열린 파일의 해제를 기다린 뒤 기록과 사용 상태를 재확인합니다.

## 기록만 대조

저장소 루트에서 실행합니다. 첫 블록만으로 배포 목록과 보관한 네 서명 시험 결과, 양쪽 CPU의 지문과 정리 내역을 대조합니다. 시험용 서명은 다시 발급하지 않습니다. 아래 지문은 내부 기록의 일관성을 확인하는 용도입니다.

```sh
set -eu
proof=docs/testing/assets/seat128
(cd "$proof" && shasum -a 256 -c SHA256SUMS)
shasum -a 256 -c "$proof/source.sha256"
(cd ../output && shasum -a 256 -c ../autograde/docs/testing/assets/seat128/media.sha256)
python3.12 -ISB tests/isolated/check_publication_records.py --media ../output --evidence "$proof" | cmp - "$proof/storage.json"
```

아래 명령은 설치판을 메모리에서 다시 조립해 각 검증 결과와 대조합니다. 디스크에 새 설치 ZIP을 만들거나 Docker와 가상 머신을 기동하지 않습니다.

```sh
set -eu
proof=docs/testing/assets/seat128
python3.12 -ISB scripts/build_publication_handoff.py catalog --check \
  --media ../output --catalog ../output/Autograde-Ubuntu-Delivery-43753621c90a
python3.12 -ISB tests/isolated/classroom_vm/check_publication_install.py --media ../output --verify "$proof/arm64/update.json"
python3.12 -ISB tests/isolated/check_publication_amd64.py --media ../output --verify "$proof/amd64.json"
```

## 구현이 바뀐 경우의 재검증

서명 시험에는 OpenSSH와 Chrome, Playwright가 필요합니다. 가상 서버 시험에는 macOS ARM64, 가상화 권한, Docker, OS 패키지 준비용 네트워크와 48 GiB 이상의 여유 공간을 준비합니다. 각 명령에 새 출력 경로를 사용합니다. 기존 원본이나 증거와 다른 파일이 발견되면 변경 내용을 먼저 검토합니다.

```sh
set -eu
py=.cache/asgi-acceptance/bin/python
"$py" -IB scripts/maintenance/publication_regression.py --media ../output --output build/retest-publication-units
"$py" -IB tests/isolated/check_publication_handoff.py --media ../output --output build/retest-publication-signatures
python3.12 -ISB tests/isolated/classroom_vm/check_publication_install.py \
  --media ../output --node build/station55/node-v26.15.1-linux-arm64.tar.gz --output build/retest-publication-server
python3.12 -ISB tests/isolated/check_publication_amd64.py --media ../output \
  --node build/python-professor-check/post18/ubuntu/node-v26.15.1-linux-x64.tar.gz --output build/retest-amd64.json
```

이번 ARM 시험은 준비된 전용 빈 장비를 `--base`와 `--release-base`로 지정했습니다. 위의 `--node`는 준비와 정리를 한 번에 수행합니다. 실행 중이거나 실패한 시험은 원인을 확인할 때까지 보존하세요.
