# 교내 LAN에서 학생 IDE 창 보기

[수업별 IDE 창 공유 설정](classroom-polling.md) · [Mac 0.5.41과 두 서버의 검증 결과](../testing/classroom-polling.md)

교수자는 **실습 교실 → 학생 카드 → IDE 요청 → 실습 화면 → IDE 창 공유 요청**에서 한 학생에게 요청합니다. 학생은 요청한 교수자와 수업을 확인하고 **이 창 미리보기 → 이 교수자에게 공유 시작**을 누릅니다. 현재 Autograde IDE 창 하나가 공유됩니다. 교수자는 첫 영상 프레임이 도착하면 창 내용을 볼 수 있습니다. 학생은 자신의 IDE에서 중지하고, 교수자는 보기 창에서 종료할 수 있습니다. 다른 학생이나 수업으로 전환할 때는 새 승인이 필요합니다.

Mac은 0.5.23부터, Windows x64 네이티브와 기관 실행기로 연 WSL2/WSLg 학생 IDE는 0.5.24부터 이 흐름을 제공합니다. Windows 네이티브 좌석에서는 MSVC 설치 여부와 무관하게 창을 공유합니다. WSLg 좌석은 Windows의 WSL 바로가기와 배포판 안의 Linux 편집기 패키지를 같은 버전으로 맞춥니다. 일반 VS Code Remote-WSL 창과 Visual Studio용 VSIX는 별도 클라이언트입니다. [Windows 시험 절차](../testing/windows-classroom-acceptance.md)

Ubuntu x64는 기관용 Autograde IDE의 **0.5.26**부터 로컬 X11·Wayland 창을 지원합니다. 학생이 수업용 실행 아이콘을 클릭하면 실행기가 그래픽 세션과 Chromium sandbox를 확인합니다. 학생이 미리보기한 IDE 창의 편집 내용만 송출하며, 다른 앱이 앞으로 와도 공유 대상은 그대로입니다. 미리보기가 열리지 않으면 공유가 시작되지 않습니다.

## 1. 기관 설정

개인 교수자 로그인, 교내에서 신뢰하는 HTTPS 웹·API, 내부 TURN 서버가 필요합니다. 아래 예시는 수업 `come2201`, 교실 서브넷 `10.40.0.0/24`, 릴레이 `10.40.0.8`을 가정합니다. 실제 인증서·서브넷·수업 키에 맞게 바꾸세요. `classroom_screen_share_policy`가 없는 설치에서는 기능이 꺼져 있습니다.

서버가 읽는 CSV에 아래 항목을 추가합니다. 정책 파일의 상대 경로는 CSV 위치, 비밀 파일의 상대 경로는 정책 파일 위치를 기준으로 해석합니다.

```csv
classroom_screen_share_policy,screen-sharing.json
```

```json
{
  "course_keys": ["come2201"],
  "lan_cidrs": ["10.40.0.0/24"],
  "trusted_proxy_ips": ["127.0.0.1"],
  "turn_url": "turn:10.40.0.8:3478?transport=udp",
  "turn_secret_file": "turn-secret",
  "proxy_secret_file": "proxy-secret"
}
```

서비스 계정만 읽을 수 있는 디렉터리(0700)에 각각 다른 무작위 비밀을 생성합니다. 파일 권한은 0600으로 설정합니다. 두 파일 모두 새 파일일 때 아래 명령을 사용할 수 있습니다.

```sh
(umask 077 && set -C && openssl rand -hex 32 >turn-secret && openssl rand -hex 32 >proxy-secret)
```

`turn-secret`은 Autograde와 기관 TURN만, `proxy-secret`은 Autograde와 교내 전용 Nginx만 읽도록 배포합니다. 학생 앱이나 교수자 브라우저에는 승인된 세션에서만 유효한 TURN 사용자 이름과 자격이 전달됩니다. 릴레이 주소에는 정책의 사설망에 포함된 실제 수치 IP를 사용합니다. 정책 변경 후 Autograde 서버를 재시작합니다.

## 2. 교내 HTTPS 진입점

교내 웹·API 주소는 각각 서버 CSV의 `web_public_base_url`, `public_base_url`과 일치해야 합니다. 학교가 대외용 포털과 같은 도메인을 사용한다면 내부 DNS와 전용 리스너를 통해 교내 요청을 구분할 수 있습니다. 공개용 리스너에서는 아래 두 공유 경로에 404를 반환합니다.

| 리스너 | 공유 전용 경로 | 로컬 upstream 예시 |
| --- | --- | --- |
| 교수자 웹 | `/instructor/api/v1/courses/{course}/classroom/students/{student}/screen-share` | `127.0.0.1:18081` |
| 학생 IDE API | `/v1/classroom/screen-share` | `127.0.0.1:18080` |

다음 두 location을 **각각 해당 교내 리스너의 server 블록**에 추가합니다. 기존 웹 설정에 `location ^~ /instructor/api/v1/`이 있다면 웹 예제의 정규식 location을 그 블록 **안에** 두세요. 별도 형제 블록으로 두면 기존 접두 경로가 우선할 수 있습니다.

```nginx
# 교내 교수자 웹
location ~ ^/instructor/api/v1/courses/[a-z0-9_-]+/classroom/students/[^/]+/screen-share$ {
    allow 10.40.0.0/24;
    deny all;
    limit_except POST { deny all; }
    client_max_body_size 32k;
    proxy_pass http://127.0.0.1:18081;
    include /etc/nginx/private/autograde-screen-headers.conf;
}

# 교내 IDE API
location = /v1/classroom/screen-share {
    allow 10.40.0.0/24;
    deny all;
    limit_except POST { deny all; }
    client_max_body_size 32k;
    proxy_pass http://127.0.0.1:18080;
    include /etc/nginx/private/autograde-screen-headers.conf;
}
```

교내 전용 include 파일에는 다음 값을 설정합니다. `REPLACE_WITH_PROXY_SECRET`을 위에서 생성한 `proxy-secret` 내용으로 바꿉니다. root 전용 파일 권한으로 두고 Nginx 마스터 프로세스만 읽게 합니다. Nginx가 클라이언트와 직접 TLS를 종료하며 `$remote_addr`는 실제 접속 IP여야 합니다. 학교의 다른 프록시가 앞에 있다면 원본 주소의 신뢰 경계를 별도로 검증해야 합니다.

```nginx
proxy_set_header Host $http_host;
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-Proto https;
proxy_set_header X-Autograde-Lan-Proxy "REPLACE_WITH_PROXY_SECRET";
proxy_intercept_errors off;
proxy_cache off;
access_log off;
```

공개 리스너는 동일 URL이 일반 API로 전달되기 전에 중단해야 합니다. 아래 `map`은 Nginx의 `http` 블록에, `if`는 **대외 공개 웹·API의 server 블록에만** 둡니다.

```nginx
map $uri $autograde_screen_share_path {
    default 0;
    /v1/classroom/screen-share 1;
    ~^/instructor/api/v1/courses/[a-z0-9_-]+/classroom/students/[^/]+/screen-share$ 1;
}

# 대외 공개 웹·API의 server 블록 안
if ($autograde_screen_share_path) { return 404; }
```

`nginx -t`로 검사한 뒤 reload합니다. `nginx -T` 출력에는 프록시 비밀이 들어갈 수 있으므로 지원 요청·로그에 원문을 첨부하지 마세요. 두 Python 리스너는 루프백에 바인딩합니다.

## 3. 미디어 릴레이

coturn에서 `use-auth-secret`, `static-auth-secret`, `realm`을 설정합니다. `static-auth-secret`에는 `turn-secret` 내용이 들어갑니다. `listening-ip`와 `relay-ip`를 기관 내부 릴레이 IP에 고정하고 `min-port`와 `max-port`로 릴레이 포트 범위를 제한합니다. 수신 인터페이스·방화벽에서 교실 서브넷만 허용해야 합니다. 이 기능은 양쪽에서 같은 TURN을 사용하므로 허용 피어도 해당 릴레이 주소 및 필요한 릴레이 포트 범위로 제한할 수 있습니다. IPv4와 IPv6 모두에서 외부 피어와 인터넷 송신이 차단되는지 검증하세요. [coturn 설정 예제](https://github.com/coturn/coturn/blob/master/examples/etc/turnserver.conf)

IDE와 브라우저는 `relay` 후보만 사용합니다. 서버는 승인된 기관 릴레이의 영상 전용 SDP만 중계합니다. 제어 응답과 미디어 경로는 개별적으로 검증해야 합니다. 프록시가 200을 반환해도 TURN 포트가 차단되면 교수자 화면에는 영상이 나오지 않습니다.

## 4. 설치 후 확인

1. 외부 네트워크에서 공개 웹·API의 공유 URL을 POST하여 둘 다 404인지 확인합니다. 교내에서도 로그인·프록시 인증이 없는 요청은 거부되어야 합니다.
2. 같은 교실에서 학생 한 명이 과제를 수락하고 해당 IDE 창을 엽니다. 교수자 개인 계정으로 담당 수업의 학생 카드에서 요청합니다. 학생의 공유 승인 전에는 영상을 볼 수 없어야 합니다.
3. 승인을 거절하고 교수자 쪽 상태를 확인합니다. 다시 요청해 학생이 현재 IDE 창의 미리보기를 확인하고 공유를 승인한 뒤 시험용 코드를 입력합니다. 교수자 화면에 변경 내용이 표시되고, 다른 앱과 오디오는 공유되지 않는지 확인합니다.
4. 학생이 공유 중지를 누른 경우, 교수자가 보기 종료를 누른 경우, 교실망을 끊은 경우를 각각 검사합니다. 새 승인 없이 영상이 재개되면 안 됩니다. 대상 좌석에서 다른 앱을 앞으로 가져와도 공유 대상이 승인한 IDE 창으로 유지되는지 확인합니다.
5. 연결 통계에서 선택된 양쪽 ICE 후보가 모두 `relay`이며 교내 릴레이 IP인지 확인합니다. 인터넷 출구를 끊고도 같은 두 기기 사이에서 영상이 계속 동작해야 합니다.

요청은 60초 동안 대기하며 승인 후 공유 상한은 5분입니다. 서버가 양측 상태를 확인하는 임대 시간은 15초입니다. 제어 연결이 사라지면 새 요청과 승인이 필요합니다. SDP와 자격은 서버 메모리에서만 다루며, 영상을 서버에 저장하지 않습니다.

## Ubuntu 좌석에서 배포본 시험

0.5.26 배포본을 Ubuntu 22.04 x64의 X11(Xvfb)과 Wayland(Weston 9)에서 시험했습니다. 일반 사용자 계정의 Electron과 별도의 교수자 Chromium을 사설 시험망의 coturn으로 연결했습니다. 두 환경 모두 승인 전에는 교수자 영상이 비어 있었고, 승인 후에는 오디오 없이 IDE 창 하나가 전달됐습니다. 편집 후 64×40 표본의 변화 지점은 X11에서 63개, Wayland에서 46개였습니다. 수신한 영상 프레임은 각각 3개와 4개였고, 학생이 중지하자 두 화면 모두 영상이 닫혔습니다.

학생 시험 계정으로 Ubuntu 데스크톱에 로그인해 패키지의 `bin/autograde-ide --check`를 실행합니다. `platform`이 `linux-desktop`이고 `gui`가 로그인한 세션에 맞는 `x11` 또는 `wayland`인지 확인합니다. 수업에서 두 환경을 사용한다면 아래 시험도 세션마다 한 번씩 진행합니다.

1. 시험용 교내 TURN과 교수자 웹을 시작합니다. 새 전용 디렉터리에서 합성 좌석을 엽니다. 이 명령은 자격 파일의 경로를 출력합니다.

   ```sh
   ready_dir=$(mktemp -d)
   echo "$ready_dir/fixture.json"
   .venv/bin/python scripts/serve_screen_share_fixture.py \
     --client-platform linux --policy /path/to/test-policy.json --ready-file "$ready_dir/fixture.json"
   ```

2. 같은 Ubuntu 좌석의 두 번째 터미널에서 `pkg`에 설치한 패키지의 절대 경로, `ready`에 앞에서 출력된 시험 파일 경로를 지정하고 학생 IDE를 실행합니다. 임시 디렉터리에 시험용 편집기 복사본 한 개를 만들며 종료 시 정리합니다.

   ```sh
   "$pkg/runtime/bin/node" scripts/ide/check-package-screen-share.mjs \
     --as-built --sync-viewer --package "$pkg" --fixture-info "$ready"
   ```

3. `Linux desktop synthetic IDE ready`가 뜨면 세 번째 터미널에도 같은 `pkg`와 `ready`를 지정합니다. `browser`에는 시험용 Chromium 실행 파일의 절대 경로를 넣습니다.

   ```sh
   "$pkg/runtime/bin/node" scripts/check_classroom_screen_viewer.cjs "$ready" \
     http://127.0.0.1:18082 "$pkg/editor/app/node_modules/playwright-core" "$browser" --sync-viewer
   ```

두 도구의 종료 코드가 모두 0인지 확인합니다. 이 시험은 승인 전 빈 화면, 승인 후 코드 편집에 따른 영상 변화, 교내 TURN 중계, 학생 중지 후 영상 종료를 확인합니다. 마지막으로 합성 서버를 Ctrl+C로 닫고 `rmdir "$ready_dir"`로 전용 디렉터리를 정리합니다. 실좌석 배포 전에는 위 **설치 후 확인**을 다른 PC의 실제 교수자 브라우저로도 수행합니다.
