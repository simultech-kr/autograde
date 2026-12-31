# Ubuntu 0.5.41 설치본과 수업 서버 검증

2026년 12월 29일 한국 시간 · [전산 담당자용 설치 절차](../operations/ubuntu-seat-0541.md) · [Mac 시험 결과](classroom-polling.md) · [검증 파일 지문](assets/seat103/SHA256SUMS)

**판정은 기관 내부 평가용입니다.** Apple Silicon 한 대에서 Linux x86-64용 Ubuntu 24.04.5 컨테이너에 X11 데스크톱을 열어 실제 Code-OSS 창을 조작했습니다. 서버는 같은 Mac의 별도 경로에 표준판을 설치했습니다. Nginx HTTPS, Next.js, SQLite와 Linux ARM64 채점 작업자 2개를 사용했습니다. 운영 서버와 실제 학생 데이터는 사용하지 않았습니다.

## 작업 결과

| 합성 수업 | 학생이 본 결과와 판정 |
| --- | --- |
| A의 첫 제출 | [60점](assets/seat103/score-1.png). 이전 최고점 없음 |
| A가 풀이를 수정하고 재제출 | [100점, 이전 최고 60점](assets/seat103/score-2.png) |
| A가 점수가 낮아지는 코드를 제출 | [60점, 이전 최고 100점](assets/seat103/score-3.png). 이전 답안의 점수와 구분 |
| A의 작업을 서버에 저장하고 편집기를 강제 종료한 뒤 B가 수령 | [100점](assets/seat103/score-4.png). B에게 A의 이전 최고점이 표시되지 않음 |
| 서버 재설치와 백업 복원 후 A가 새 코드로 수령 | [100점, 이전 최고 100점](assets/seat103/score-5.png). 마지막 저장본을 새 폴더로 복원해 제출 |

각 시험에서 접수번호 다섯 개가 달랐습니다. IDE에 표시된 이번 점수와 이전 최고점, 학생 포털 API, 교수자 대시보드의 학생별 제출 건수와 최신 결과를 대조했습니다. 점수 화면은 최종 ZIP 시험에서 잘라낸 것입니다. 세 번의 실행이 끝날 때마다 공용 작업공간이 비었습니다. [정상 종료와 편집기 강제 종료](assets/seat103/rotation.json) 시험에서는 동시 실행과 종료 후 기록 쓰기를 막고 별도 파일이 남아 있는지도 확인했습니다.

## 수업별 창 공유 설정

[설정 안내](../operations/classroom-polling.md) · [시험 프로그램](../../tests/isolated/installed_linux_seat.py) · [설치판 검증 조건](../../scripts/ide/collect_linux_seat.py)

| Ubuntu IDE 0.5.41에 연결한 서버 | 교수자 요청 조회 성공 | 창 공유 조회 | 첫 연결의 관측 시간 |
| --- | ---: | ---: | ---: |
| [새 서버, 조립한 설치판](assets/seat103/current.json) | 12 | 0 | 25.177초 |
| [이전 서버, 조립한 설치판](assets/seat103/legacy.json) | 11 | 4 | 24.653초 |
| [새 서버, 최종 ZIP](assets/seat103/sealed.json) | 12 | 0 | 25.335초 |

1. 새 서버가 `screen_share_enabled=false`를 알려 주면 영상 요청을 조회하지 않습니다. 이전 서버의 경우 시작 폴더 세 번과 복원한 폴더 한 번에서 각각 `404 screen_share_disabled`를 한 번만 받았습니다.
2. 최초 관측 뒤 17초 이상 교수자 요청 조회가 계속돼야 통과합니다. 앞선 15초 재시도 시점을 지나서도 연결된 상태임을 확인합니다. 로그인이나 연결이 끊긴 탓에 요청이 없어진 경우는 통과할 수 없습니다.
3. 격리된 학생 PC의 전송 경로와 시험용 Nginx 뒤의 로컬 관측 지점에서 따로 센 두 조회 건수를 대조했습니다. 기록에는 세션 ID나 요청 본문을 남기지 않았습니다. **조회는 영상 전송과 별개입니다.** 실제 교내 LAN의 영상 전송, 학생 동의와 송출 중지는 실물 장비 두 대로 시험해야 합니다.

## 설치본과 시험 범위

- [학생용 ZIP과 안내 페이지](assets/seat103/delivery.json)의 ZIP 지문은 `f6c08be37df4d4718a76c831bdd73ffb55c42102ad430e8068f1fde6c322ac6e`입니다. [내부 설치 파일 8개](assets/seat103/rebuild.json)를 같은 입력으로 두 번 제작해 비교했습니다. ZIP에는 교수자 정답, 채점기, 시험 계정과 접속 로그를 넣지 않았습니다.
- [확장 컴파일](assets/seat103/compiled.json)에서 JavaScript 80개가 Mac 0.5.41의 지문과 일치했습니다. [내장 환경과 구성 파일](assets/seat103/package.json)은 0.5.34 편집기 기준본에 검증된 0.5.41 확장과 실행기를 결합한 결과입니다. 이전 Windows·WSL2 조합은 0.5.40 ZIP과 내부 아카이브 지문을 별도로 사용합니다.
- [설치와 수업 연습](assets/seat103/classroom.json)은 새 설치, 재점검, 주소 불일치와 API 연결 오류, Python 구문·실행 오류 피드백, 예제 실행, 자료 재사용, 60점에서 100점 재제출, 학기 성적 CSV와 제출물 ZIP 대조를 포함합니다. 3/3 점검에는 통제된 HTTPS 응답을 사용했습니다. 별도 실제 설치 서버 시험은 위 표를 참고하세요.
- [Python 자동 검사 303건](assets/seat103/units.json), [Mac에서 Node 검사 103건](assets/seat103/node.json), [Linux에서 추가로 실행한 17건](assets/seat103/linux.json)이 통과했습니다. 총 423건입니다. Mac에서 건너뛴 설치 15건은 일반 사용자 Ubuntu x86-64에서, 실제 C·C++ 컴파일과 실행 2건은 컴파일러가 있는 별도 Linux 이미지에서 실행했습니다. 이 두 컴파일러는 학생용 ZIP에 포함하지 않았습니다.
- [안내 페이지 검사](assets/seat103/guide.json)는 320~1440px 너비 8개와 [밝은 테마](assets/seat103/light.png)·[어두운 테마](assets/seat103/dark.png)에서 총 16개 배치, 64번의 내부 링크 이동, 가로 넘침과 외부 요청 유무를 확인했습니다.
- 기관 현장에서 실물 Ubuntu 장비, Wayland, 다른 서버 장비로의 교체 복원, 상용 배포 서명과 재배포 라이선스를 추가로 확인해야 합니다. 확장 패키지 도구의 루트 라이선스 파일 누락 및 다수 파일 경고도 남아 있습니다.

## 최종 ZIP으로 재시험

저장소 루트에서 일반 계정으로 실행합니다. [표준판 오프라인 의존성과 서버 시험 준비](installed-rubrics.md#재현과-자동-정리), [Ubuntu X11 시험 이미지](../../scripts/ide/check-linux-workbench.Dockerfile), [시험 전용 프로필](../../scripts/ide/check-linux-workbench-container.py)을 먼저 확인하세요. 기존 운영 장비의 설정은 바꾸지 않습니다. 아래 예시는 시험한 로컬 이미지 ID를 사용합니다. 경로는 장비에 맞춥니다. 한글 글꼴이 시험 이미지에 있으면 `--linux-test-font`를 생략할 수 있습니다.

```sh
set -eu
umask 077
seat=/path/to/Autograde-IDE-Ubuntu-0.5.41-663f9fe8
media=/path/to/Autograde-Portal-Python-3ef20a9bd729
cache=/path/to/airgap/standard
profile=/path/to/x11-qa.json
font=/path/to/NotoSansCJKkr-Regular.otf
guest=sha256:1e131a4aeec7cf326ef23cae17e3d2a8e05df6cd440e1bea807fca3c92a506b9
image='docker.io/library/autograde-kit-python-312-457e0286fc132c45@sha256:457e0286fc132c4531ea071629ae6959095aa4074f172cd271aedb6950714ae6'
parent=$(mktemp -d /private/tmp/agubuntu.XXXXXXXX)
printf '%s\n' "$parent"
python3.12 -IB tests/isolated/check_rubric_installation.py \
  --operator standard --archive "$media/Autograde-Portal-standard.zip" \
  --sha256 081778b0ff230fe40bc63cee947bb6fdc1bd84d4f6a083efb1188d2f18c09e3f \
  --offline "$cache" --image "$image" \
  --linux-zip "$seat/Autograde-Ubuntu-0.5.41-663f9fe8.zip" \
  --linux-sha256 f6c08be37df4d4718a76c831bdd73ffb55c42102ad430e8068f1fde6c322ac6e \
  --linux-extension 0.5.41 --linux-polling disabled --ubuntu-image "$guest" \
  --qa-namespace-profile "$profile" --linux-test-font "$font" --output "$parent/run"
```

이전 표준판을 검증할 때는 [이전 표준판 경로와 지문](installed-rubrics.md)을 사용하고 `--linux-polling legacy` 및 새 출력 경로를 지정합니다. 이미 풀린 설치판은 `--linux-zip` 대신 `--linux-kit`을 사용하고 `--linux-sha256`에 내부 `SHA256SUMS` 파일의 지문 `d413498af5c363aa5b70e1101fbf5216d567034a0f6c729e0111562e9eba7f82`를 지정합니다.

[설치판 생성기](../../scripts/ide/package_linux_seat.py)는 기준본과 확장의 지문을 확인합니다. [설치 점검](../../scripts/ide/check-python-linux-trial.py)과 두 표준 서버 시험을 마치고 [전달 폴더 생성기](../../scripts/ide/collect_linux_seat.py)에 `--kit`, `--pin`, `--classroom`, 새 서버의 `--gui`, 이전 서버의 `--legacy-gui`와 새 `--output`을 지정합니다. 서로 다른 두 설치판의 시험을 같은 IDE로 통과해야 합니다.

## 사용한 공간

최종 ZIP을 직접 받아 내부 설치 파일과 권한·지문을 확인하고 학생용 실행 파일만 시험 환경으로 전송합니다. 호스트에 같은 설치 파일을 다시 풀지 않았으며 가상 머신에 편집기 압축 파일을 마운트하지 않았습니다. 성공한 서버 시험의 전용 임시 폴더를 지우고 요약과 점수 화면을 유지했습니다. 실패한 시험은 복구에 필요한 파일을 보존합니다. [정리한 파일 용량과 보관한 전달본](assets/seat103/storage.json)은 파일의 논리 크기로 집계합니다.
