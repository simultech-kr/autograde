# 배포 경로 확인 · client-only와 server-only 0.0.1

Mac 1.12.0 앱과 기관용 R10.49.44 두 판에서 검토표의 여섯 행을 대조했습니다. 두 패키지는 MIT로 표기되어 있으나 해당 릴리스에 적용되는 저작권 고지와 라이선스 전문은 확인되지 않았습니다. 판매 또는 재배포 승인 근거로 사용하지 마세요.

- [client-only](https://registry.npmjs.org/client-only)와 [server-only](https://registry.npmjs.org/server-only)의 npm 버전별 게시자 표시는 모두 sebmarkbage입니다. [React RFC 227의 병합 커밋](https://github.com/reactjs/rfcs/commit/d633174475a77d1538263cb42753b11ef641f5af)의 GitHub 저자 계정 이름과 일치합니다. [RFC 원문](https://github.com/reactjs/rfcs/blob/d633174475a77d1538263cb42753b11ef641f5af/text/0227-server-module-conventions.md#poisoned-imports)은 두 패키지의 게시와 exports 설정을 설명합니다. 게시자 계정만으로 권리자를 확정할 수 없습니다.
- [styled-jsx의 의존성 추가](https://github.com/vercel/styled-jsx/commit/ea0432b7b910d53bf305ab1fa68c14fa19e84a17)와 [Next.js의 두 패키지 도입](https://github.com/vercel/next.js/commit/ff19e7ad304fe10c05b67b0e1eb26cd32de00c18)을 확인했습니다. Mac에서 client-only 2곳, server-only 1곳의 9개 파일은 npm 두 배포본과 일치합니다. 두 기관판의 웹 의존성 잠금 파일도 앱과 일치합니다.
- [npm 서명 형식](https://docs.npmjs.com/cli/v11/commands/npm-audit/#audit-signatures)에 따라 두 패키지의 이름·버전·무결성 값과 등록처 서명을 대조했습니다. 게시 시점은 2022년 9월입니다. 해당 서명용 공개키는 2025년 1월 29일 만료되었고 현재는 과거 파일 대조에만 썼습니다. 이 서명은 저작권자·게시자·Git 커밋을 증명하지 않습니다.
- React의 공개 저장소에서 599f5cd 커밋 기준 packages/client-only와 packages/server-only를 조회해 두 경로의 이력이 비어 있음을 확인했습니다. 조회 범위를 벗어난 경로나 비공개 저장소의 이력은 알 수 없습니다. Meta나 Vercel의 루트 고지를 두 패키지에 임의로 적용하지 마세요.
- 후속 조치로 배포 대상에 포함할 경우 원 게시자에게 0.0.1에 적용되는 원문과 출처를 요청해 확인하세요. 포함하지 않는 빌드를 선택하면 실제 결과물의 의존성과 번들을 별도로 다시 검사하세요.

## 다시 확인하기

Python 3.12, cryptography와 curl로 다음을 실행합니다. 조회에는 npm과 GitHub의 고정된 공개 경로만 사용하며 다운로드한 코드를 실행하지 않습니다.

```sh
python3 -IB verify.py /path/to/output > fresh.json
```

check.json에는 GitHub API 사용 한도에 도달한 후 같은 작업에서 먼저 확인한 API 응답 요약과 직접 읽은 원본을 함께 기록했습니다. 재실행 시 API 조회를 포함하면 github_api_rechecked_live가 true로 바뀝니다. 공개 API를 생략하는 --recorded-github-results 옵션은 최초 대조에서 확인한 커밋 설명을 재사용합니다. 이때도 원본 파일, 두 npm 배포본과 앱 및 기관판 대조는 실행합니다.
