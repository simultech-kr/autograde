# .62 서버 재빌드와 원본 대조

**개발팀 내부 보관용입니다.** 이 묶음은 기관 서버에 설치하지 않습니다. 원본 갱신 ZIP을 교체하면 이미 발급한 복원 도구와 지문이 맞지 않습니다. 학생·교수자에게는 배포하지 마세요.

## 어느 파일을 사용하나요?

| 목적 | 파일 |
| --- | --- |
| 깨끗한 작업 폴더에서 두 서버를 다시 만들어 대조 | 이 폴더의 `Autograde-Replay.pyz`, `Autograde-Server-Source-R10.49.62.bundle`, 별도 보관한 .62 갱신 ZIP과 빌드용 wheel |
| 소스 이력 확인 | 위의 Git 번들과 `inputs.sha256`. 457개 입력만 들어 있습니다. |
| 기관 시험 설치에서 .61 → .62 갱신 | 별도 배포한 `Autograde-Portal-Update-R10.49.62.zip`의 운영 안내를 따릅니다. |

Git 번들에는 실행에 필요한 소스 444개와 빌드 도구·원본 운영 안내·예시 설정 13개가 들어 있습니다. 기존 개발 저장소의 이력, 설치 환경과 학생 데이터, 채점 이미지, IDE, Python·Node.js 실행 파일은 포함하지 않습니다. 개발용 README 두 개는 설치 과정에서 수업 서버용 안내로 바뀝니다. 오프라인 Python 실습 ZIP은 검증된 갱신본에서 읽습니다.

## 1. 준비

Mac 또는 Ubuntu의 일반 계정에서 Python 3.12와 Git, uv 0.10.9를 준비합니다. 개발팀이 보관한 `setuptools-84.2.1-py3-none-any.whl`을 별도 빌드 도구 폴더에 둡니다. npm 설치나 Docker 기동은 필요 없습니다. Git과 uv 실행 파일은 신뢰하는 경로에서 선택하세요.

시작 전에 **독립적으로 보관한 SHA-256**과 전체 소스 보관 ZIP, 갱신 ZIP, 빌드용 wheel의 지문을 대조합니다. 불일치하거나 대조값이 없으면 중단합니다. 같은 폴더의 목록은 복사 오류 확인용입니다. 정식 서명과 재배포 검토가 끝나지 않은 내부 시험 자료입니다.

소스 보관 ZIP의 내용만 빈 폴더에 풀고 아래 경로를 실제 절대 경로로 바꿉니다. 한 터미널에서 순서대로 실행합니다. 경로 중간에 링크를 사용하지 마세요.

```bash
set -eu
umask 077
kit=/srv/qa/source62
update=/srv/media/Autograde-Portal-Update-R10.49.62.zip
tools=/srv/qa/build-tools
out=/srv/qa/check-62-01
bundle="$kit/Autograde-Server-Source-R10.49.62.bundle"

(cd "$kit" && shasum -a 256 -c SHA256SUMS)
python3.12 --version
uv --version
git --version
```

Ubuntu에 `shasum`이 없다면 해당 줄을 `(cd "$kit" && sha256sum -c SHA256SUMS)`로 바꿉니다. `out`은 새 경로여야 합니다. 부모 폴더만 만들어 두고, 원본·도구 폴더와 분리합니다.

## 2. 빌드와 확인

```bash
python3.12 -ISB "$kit/Autograde-Replay.pyz" \
  --bundle "$bundle" --update "$update" --build-tools "$tools" --output "$out"
cat "$out/summary.json"
```

검사기는 번들의 SHA-256을 대조한 후 원격 저장소가 없는 새 Git 작업 폴더를 만듭니다. 표준판과 Google 연동판을 각각 오프라인으로 빌드합니다. 갱신 ZIP에서 서버 코드를 직접 실행하지 않습니다. Git 작업 폴더를 매번 다시 검사하며, 빌드 중 원본 파일이 달라졌다면 통과시키지 않습니다.

다음 항목을 모두 확인합니다.

- `passed`와 `scratch_removed`는 true입니다. 검사 완료 후 결과만 남고 임시 Git 사본과 재빌드한 두 서버는 삭제됩니다.
- `editions.standard`와 `editions.google` 양쪽의 `clean`이 true이고 `source_files`는 447입니다. 각 서버 입력 444개에 wheel, 고정 의존성 목록, 실습 ZIP이 추가됩니다.
- 프로그램과 설치 안내 등 표준판 458개, Google 연동판 459개 파일의 내용이 동일합니다. 두 판 모두 `differing_files`에는 `RELEASE.json`과 `SHA256SUMS`만 나옵니다.
- `production_approved`와 `signed`는 false입니다. 이 검사는 출처와 내용의 재현 여부만 확인합니다. 실제 채점기 실행이나 외부 로그인, 운영 적합성을 판정하지 않습니다.

**왜 서버 파일 전체 지문이 다른가요?** 당시 .62는 커밋 `2eae2a11538e3b52bb27effd920afe9a73af01c3` 위에 작업 중인 변경 내용을 더해 만들었습니다. 복원된 Git의 단일 커밋 `298bee63dbabb56274c655640ac24627b0513f96`에는 검증한 입력이 모두 들어 있어 `source_commit`과 `modified`가 달라집니다. 두 값과 이에 따른 파일 목록 지문만 달라질 수 있습니다. 원본의 출처 기록을 바꾸지 않습니다. 새 커밋의 작성자와 시각은 재현을 위한 고정값입니다. 실제 개발자, 작업 일자나 기여도를 나타내지 않습니다.

## 3. 소스 열람

위 검사를 통과한 뒤 Git 명령으로 폴더를 따로 만들 수 있습니다. 다음 명령으로 만든 작업 폴더는 자동 정리 대상에서 제외됩니다.

```bash
tree=/srv/qa/source62-read
git clone --no-checkout "$bundle" "$tree"
git -C "$tree" remote remove origin
git -C "$tree" checkout main
test "$(git -C "$tree" rev-parse HEAD)" = 298bee63dbabb56274c655640ac24627b0513f96
git -C "$tree" status --short
(cd "$tree" && shasum -a 256 -c "$kit/inputs.sha256")
```

상태 출력이 비어 있고 457개 파일이 대조돼야 합니다. 새 버전을 개발한다면 기존 검증 기록과 분리하고 변경된 파일로 새 검증을 수행합니다.

## 검사가 중단된다면

| 증상 | 조치 |
| --- | --- |
| 소스·도구·ZIP 지문 불일치 | 원래 보관본을 다시 대조합니다. 검사 기준을 현재 파일에 맞춰 수정하지 마세요. |
| 경로 또는 출력 폴더 오류 | 입력은 실제 파일이어야 합니다. 이전 결과를 남겨 두고 새 출력 위치를 지정합니다. |
| 빌드 실패 | Python과 uv 버전, wheel 이름과 지문, 여유 공간을 확인합니다. 생성된 시험 폴더의 해당 판 로그를 검토합니다. |
| 결과만 있고 `summary.json`이 없음 | 완료로 처리하지 않습니다. 중단된 작업 폴더와 로그를 보존하고 원인을 확인합니다. |

오류가 발생한 자료는 개발팀 전용 위치에 보관합니다. 원본 보관 ZIP과 갱신 ZIP, 별도 대장의 검증 지문을 삭제하지 마세요.
