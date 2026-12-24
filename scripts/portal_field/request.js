// User-visible commands contain only trusted placeholders and a validated room id.
function stationCommands(room) {
  const args = " Autograde-Station.pyz --room " + room.id +
    " --portal-url https://portal.example.edu --api-url https://grader.example.edu";
  return {
    browser: "python3.12 -IB" + args + " --lab Autograde-Python-Lab.zip --report browser-" + room.id + ".json",
    routes: "python3.12 -ISB" + args + " --report routes-" + room.id + ".json",
  };
}
function prepareRequest(room) {
  const commands = stationCommands(room);
  note("browser-command", commands.browser);
  note("routes-command", commands.routes);
  note("request-status", "");
  $("instructions").open = false;
}
$("request").onclick = () => {
  if (!usable() || doing) return;
  const room = state.room;
  const commands = stationCommands(room);
  const lines = [
    "Autograde · Python 실습실 연결 점검 R10.46",
    "회차 " + room.id + "  ·  " + room.count + "석",
    "점검 종료 " + clock(room.created + 8*3600000) + " (" + Intl.DateTimeFormat().resolvedOptions().timeZone + ")",
    "",
    "1. 이번 수업에서 사용할 실습실 PC에서 첨부된 실습실 점검 ZIP을 풉니다.",
    "   START.html과 같은 폴더에서 진행하세요. Autograde-Python-Lab.zip은 풀지 않습니다.",
    "2. 포털과 채점 API 예시 주소 두 곳을 기관에서 제공한 HTTPS 주소로 바꾸세요.",
    "   경로, 학번, 로그인 정보와 수령 코드는 필요 없습니다.",
    "   Windows에서는 python3.12 대신 py -3.12를 사용하세요.",
    "",
    "Chrome에서 Python 예제 3개 실행 및 연결 9개 점검 (Python 3.12, Playwright, Chrome 필요)",
    commands.browser,
    "",
    "연결 9개만 점검 (Python 3.12만 필요)",
    commands.routes,
    "",
    "3. 생성된 JSON 하나를 교수자에게 전달하세요. 두 가지를 모두 실행했다면 browser 파일을 보냅니다.",
    "   경고나 실패도 보내 주세요. 같은 회차에서 다시 실행할 때에는 새 파일명을 지정하세요.",
    "   연결 결과에는 주소와 좌석 번호가 없습니다. 대상 실습실과 서버는 별도로 확인해 주세요.",
  ];
  const name = "Autograde-Request-" + room.id + ".txt";
  deliver(new Blob(["\uFEFF" + lines.join("\r\n") + "\r\n"], {type:"text/plain;charset=utf-8"}), name);
  note("request-status", "요청 파일의 회차가 " + room.id + "인지 확인하세요.");
  $("request").classList.remove("primary");
  $("import-network").classList.add("primary");
};
