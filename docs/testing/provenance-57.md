# 서버 배포 자료 대조 · R10.49.57

[배포 검토 절차](../operations/server-sources-57.md) · [화면 예시](assets/provenance57/screen/overview.png) · [기관 평가 결과](faculty-release.md)

서버 전용 ZIP 6개와 갱신본 한 개의 [원본 목록 782건](assets/provenance57/source-audit.json)과 [보완 보고서 네 건](assets/provenance57/checked.json)을 대조했습니다. 목록에는 패키지 96개가 있습니다. 기술 검토 대상 43건 중 담당자가 증빙과 함께 서명한 회신은 0건이고 **43건 모두 검토 대기**입니다. 채점기 통합판과 IDE는 별도의 배포 범위로 관리합니다.

## 대조 결과와 남은 질문

| 분야 | 확인한 범위 | 검토자가 받아야 할 근거 |
| --- | --- | --- |
| [웹과 자체 서버 26건](assets/provenance57/web/report.json) | 포함된 웹 파일과 준비한 원본·소스맵·고지 파일을 비교했습니다. 자체 서버는 표준판과 연동판의 설치 파일과 wheel을 대조했습니다. | 공급자 빌드에 사용한 실제 링크 목록과 해당 버전의 원문, 자체 제품의 기관 설치·갱신·복제 권한 |
| [Python 7건](assets/provenance57/python/report.json) | 두 종류의 설치 ZIP에 포함된 wheel과 기존에 확보한 소스·고지 파일을 비교했습니다. | 기관에서 쓰는 시스템 라이브러리, 수정 여부와 배포할 고지 |
| [브라우저 실습 6건](assets/provenance57/browser/report.json) | 실습 ZIP과 런타임 파일, 빌드 설정 및 패치 경로를 대조했습니다. | 정적 링크된 코드의 버전, 실제 패치와 링크 기록 |
| [이미지 처리 4건](assets/provenance57/image/report.json) | 원본과 수정 이력, 준비된 Linux 비교 자료를 확인했습니다. | Mac에서 불러오는 파일, 공급자 빌드 옵션과 대응 소스의 범위 |

R10.49.56에서 .57로 넘어가며 [자체 서버 wheel의 변경 목록](../../scripts/portal_followup/first_party.py)에 기존 프로그램 파일 11개와 신규 파일 `instructor_seat.js` 한 개를 허용했습니다. 설치 안내의 로그아웃 문장 변경도 대조합니다. 의존 패키지 변경, 그 외 파일 변경이나 누락, 다른 버전의 회신 재사용은 통과시키지 않습니다. 이 대조 결과는 제품 전체의 구성 명세나 재배포 허가서로 사용할 수 없습니다.

## 담당자 화면

[오프라인 Chrome 시험](assets/provenance57/screen/report.json)에서 화면 폭 19개, 밝은 테마와 어두운 테마, 메뉴 3개를 조합한 114개 배치를 확인했습니다. 43개 항목의 [PC 화면](assets/provenance57/screen/detail-1440.png)과 [모바일 화면](assets/provenance57/screen/detail-375.png), 설치판별 필터 28가지와 로컬 링크 348개를 검사했습니다. 키보드로 상세 내용을 닫은 뒤 검색과 필터로 복귀하고 검토 메모 개별·합본을 저장했습니다. 외부 요청과 화면 오류는 0건입니다.

## 다시 확인하기

[원본과 보완 자료 대조](../operations/server-sources-57.md#3-원본과-보완-자료-대조)를 실행합니다. 원본 ZIP과 펼쳐 둔 파일을 따로 확인합니다. [시험 환경과 명령](assets/provenance57/tests.txt)에 사용한 자료의 범위를 적었습니다. 검증 환경은 기존에 받은 원본을 재사용했습니다. 새로 취득한 공급자 증명이나 기관의 운영 자료는 없습니다.
