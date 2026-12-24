# Design

현재 기관 설치형의 기준 결정은 [ADR 0007 · 실습 실행 위치와 공식 채점](adr/0007-institution-practice-and-grading.md)에 있다. 학생 PC 실행, 수업별 원격 옵션, 서버 채점, 공용 좌석과 데이터 보관 범위를 함께 설명한다.

- [공통 UX 설계·개발 지침](portal-ux-guidelines.md): 앞으로 개발하는 포털·IDE·실행기·플러그인에 적용할 필수/권장 규칙, 정보 구조·접근성·상태·복구·공용 PC·출시 기준.
- [기술문서 공동 작성 설계](../docs/architecture/collaborative-technical-writing.md)와 [브라우저 화면 시안](prototypes/technical-writing.html)에서 블록 편집, Git 병합, 팀 기여 검토와 제출 흐름을 확인할 수 있다. 가상 데이터로 동작하는 설계 시안이다.
- [UX 설계·검토 양식](templates/ux-design-review.md): 기능별로 복사해 사용자 과업·화면 상태·인수 조건·검증 증거·예외를 기록한다.

- [Autograde 전용 IDE 개념연구](../docs/architecture/autograde-ide.md): SQLite 유지, Code-OSS와 내장 확장, 학습 홈, AI 정책과 OS·네트워크 통제의 분리, SES 클라이언트 대안과 배포 전 검증.

- [Next.js 웹 전환 계획](../docs/architecture/nextjs-migration-plan.md): 공통 UI와 업무별 모듈, 기존 Python 서비스 경계, 단계별 전환·완료 기준과 복구 계획.

- [루브릭 평가 설계](../docs/architecture/rubric-evaluation-plugin.md), [C++ 옵저버 루브릭 예시](rubrics/observer.rubric.example.json): 설계용이며 현행 평가기에 바로 등록할 수 없음.
- [SPL 사업화 설계](../docs/architecture/software-product-line.md), [초기 기능/제품 template 카탈로그 예시](ses/product-line.catalog.example.json): 실행/가격/사용권은 미확정.

- [전체 기능 플러그인·SES 설계](../docs/architecture/platform-plugin-ses.md) 및 [성취도 평가 설계](../docs/architecture/learning-achievement-plugin.md).
- [플랫폼 구성 설계 예시](ses/platform-composition.example.json): come2201/come3105의 목표 조합. **실행 불가**, 기존 관리 SES CLI·pilot CSV와 다른 설계용 schema.

- [교수자 UI/UX 초기 시안](prototypes/instructor-ux-wireframe.html): 통합 화면 전의 단계형 탐색안 기록. 가상 데이터 전용이며 현행 서버 화면과 다름.
  [검토 순서와 자동 검사](../docs/testing/instructor-ux-wireframe.md).

- [과제 다운로드 troubleshooting](../docs/architecture/download-troubleshooting.md): 수락/파일 준비/IDE 열기 분리, 클라이언트 진단과 서버 상태 원장·교수자 화면 설계.

- [관리 기능과 SES 기반 사용자 정의](../docs/architecture/management-ses.md): 보관·보고서·학생 지원 모듈과 SES/MB/PES 경계.
- [학기 과제 정산과 학생별 제출물 다운로드](../docs/architecture/semester-assignment-results.md)에서 분반 전체 성적표와 ZIP, 점수에 대응하는 코드 버전, 수업 종료 전 검증 기준을 확인할 수 있다.
- [SES 구조 모델](ses/management.ses.json), [구성 예시·실행 방법](../examples/management/README.md): 읽기 전용 검증·pruning 구현, 운영 부작용 없음.

- [수업별 학생 초기화·재등록 설계](../docs/architecture/course-student-reset-mvp.md): 위험 작업 UX, 수업 범위 원자성·인증 폐기·자료 보존·백업 복구.

- [교수자 과제 자료 제출·검증 UX](../docs/architecture/instructor-assignment-validation-ux.md): 준비 파일·서버 검사·오류 수정·학생 공개를 한 화면에서 안내한다.

- [과제 제출·검증 단계별 UX](../docs/architecture/submission-validation-ux.md): 두 확장의 제출 안내, 교수자 검증/공개와 상태별 다음 행동·사용성 시험.

- [수업·학생 등록 웹 MVP 설계](../docs/architecture/course-student-web-mvp.md): MVC + Service, 공통 디자인 시스템, 동적 수업 레지스트리와 학생·수강 정보 분리.

- [교수자 웹 과제 등록 MVP 계획](../docs/architecture/instructor-assignment-web-mvp.md): CLI 없는 교수자 등록 흐름, 공통 서비스·비동기 검증·안전한 업로드와 운영 배포 계획.
- [구현된 교수자 웹 관리 사용 안내](../docs/operations/instructor-web-mvp.md): 수업·학생 등록, 통합 과제·채점 작성, 설정 활성화와 파일럿 제약.

- [독립 웹 인증 MVP 설계](../docs/architecture/independent-web-auth-mvp.md): `come3105`,
  `come2201` 교과목 선택, 학생별 비밀번호 확인과 과제 수령 코드 발급의 구현 설계
- `adr/0001-pyjevsim-scheduler.md`: PyJevSim을 workflow clock으로 사용하는 결정
- `adr/0002-fetch-exact-sha.md`: pull 대신 bare fetch와 exact-SHA snapshot을 사용하는 결정
- `adr/0003-wsl-extension-device-authorization.md`: WSL workspace Extension, OAuth-free
  browser/device authorization과 exact-SHA 제출 경계
- `adr/0004-direct-bundle-delivery.md`: GitHub 없는 course-wide bundle 배포·제출과 local CSV,
  신뢰 코드 전용 `pilot-local`을 파일럿으로 사용하고 container를 production 계획에 두는 결정
- `adr/0005-shared-seat-ephemeral-auth.md`: 공용·순환 좌석에서 URL만 지속하고 token은 메모리
  전용으로 두며 로그인별 새 코드, 4시간 절대 session과 최신 로그인 교체를 적용하는 결정
- [ADR 0006 · 수락 이력·인증 과제·로컬 작업 폴더](adr/0006-assignment-workspace-lifecycle.md)는 과제 이어하기와 재제출의 기준을 정의한다.
- `diagrams/`: 후속 상세 diagram
- `prototypes/`: 폐기 가능한 설계 실험
