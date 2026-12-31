# @next/font 내장 코드 근거 · Mac 1.12.0과 기관 설치판 R10.49.44

Mac 1.12.0의 원문 검토 번호는 part-0278입니다. 기관판은 part-0091입니다. 이 대조 결과로 재배포 검토를 종결하지 않습니다. Mac 1.13.0의 파일 구성은 따로 확인하세요.

- [대조 기록](font.json)에 표준판과 Google판의 서버 원본, 잠금 파일, Next.js 16.4.6 패키지 지문을 기록했습니다. 두 서버 압축본에는 웹 패키지 원본을 넣지 않고 설치 시 사용할 버전과 무결성 값을 지정했습니다. 로컬 npm 자료를 이 값과 대조했습니다.
- Mac 1.12.0 앱의 내장 @next/font 파일 30개가 npm 원본의 57개 중 타입 선언 27개를 제외한 파일과 위치 및 바이트 단위로 일치합니다. 이는 1.12.0의 기존 고지 근거 묶음에 있는 web/web/font-build.json의 재현 기록과도 일치합니다.
- [fontkit 2.0.2 원본](https://github.com/foliojs/fontkit/tree/bd386c393cbe7e247c382e2afb1bf25b39f4549b)의 파일과 npm 모듈 소스 맵 112개 중 110개의 Git 파일 ID가 일치합니다. 나머지 두 JSON은 저장소에 없으며 해당 폴더의 gen-indic.js, gen-use.js가 dfa 컴파일러를 불러와 같은 이름의 파일을 씁니다. 이 두 파일의 재생성 및 원본 데이터 귀속은 확인하지 않았습니다.
- [후속 고지](fontkit-later-LICENSE.txt)는 2.0.2 기준 커밋에서 70개 커밋 앞선 [프로젝트의 후속 시점](https://github.com/foliojs/fontkit/blob/d65a577ea30bfce9ce84dc8045860b2abbc1968b/LICENSE)에 존재합니다. [프로젝트 구성원 설명](https://github.com/foliojs/fontkit/pull/300#issuecomment-7012715374)도 함께 확인하세요. 이 문서는 2.0.2에 들어 있던 고지 원본으로 취급하지 않습니다.
- dfa 1.2.0의 번들 입력 index.js 소스 맵에는 [StateMachine.js](https://github.com/foliojs/dfa/blob/3f5e603e5082caedabefefdf53e8a6ca3111e966/src/StateMachine.js) 하나만 있고 내용도 일치합니다. grammar.js는 별도 compile.js의 소스 맵에 있습니다. [1.2.0 고지 질의](https://github.com/foliojs/dfa/issues/7)에서 확인한 댓글 5개는 프로젝트 구성원의 답변으로 표시되지 않았습니다. [고지 추가 제안](https://github.com/foliojs/dfa/pull/8)은 병합되지 않아 저작권자나 연도를 임의로 채우지 않았습니다.
- brotli 1.3.3의 번들 입력 10개는 저장소의 Git 파일 ID와 일치합니다. 7개에서 Apache 문구를 확인했고 나머지 3개의 별도 적용 범위는 [프로젝트 질의](https://github.com/foliojs/brotli.js/issues/58)를 참고하세요. @swc/helpers 0.4.14의 패키지 MIT 선언과 저장소 루트 Apache 고지의 적용 범위도 확인이 필요합니다. 동일한 이름의 다른 버전과 구분하세요.
