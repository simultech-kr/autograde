// Original school paperwork identifies the order. Only new measurements identify the live release.
let kitEdition = null, selection = 0;
function kitIdentity() {
  return {source_release:cfg.source, kit_sha256:cfg.kits[edition].sha256};
}
function match() {
  $("prepare").disabled=true;
  set("kitName", receipt ? cfg.kits[receipt.edition].filename : "Autograde-Service-"+version+"-…zip");
  set("matched","");
  if (receipt && kitEdition && receipt.edition!==kitEdition) {
    set("matched","수령한 설치판과 ZIP이 다릅니다. "+names[receipt.edition]+"의 유지보수 ZIP을 선택하세요.","bad");
    return;
  }
  if (!status || !receipt) return;
  if (status.dispatch_sha256!==receipt.dispatch_sha256 ||
      timestamp(status.issued_at)<timestamp(receipt.issued_at)-300000) {
    set("matched","두 파일의 발급 정보가 다릅니다. 같은 verified 폴더의 파일을 선택하세요.","bad");
    return;
  }
  if (!kitEdition) {
    set("matched","두 수령 기록이 일치합니다. 갱신에 사용한 "+names[receipt.edition]+" ZIP을 선택하세요.");
    return;
  }
  edition=kitEdition;
  set("matched",names[edition]+" · "+targets[receipt.target]+" · 수령 기록과 갱신 파일 일치","ok");
  $("prepare").disabled=false;
}
function resetKit() {
  selection++;
  kitEdition=null;
  $("kit").value="";
  set("kitState","");
  match();
}
$("kit").onchange=async()=>{
  const file=$("kit").files[0];
  resetKit();
  if (!file || step!=="order") return;
  const seq=selection, current=()=>step==="order" && seq===selection;
  set("kitState","ZIP 확인 중…");
  try {
    const pair=Object.entries(cfg.kits).filter(([,k])=>k.bytes===file.size);
    if (!pair.length) throw Error();
    const bytes=await file.arrayBuffer();
    if (!current()) return;
    const digest=await crypto.subtle.digest("SHA-256",bytes);
    if (!current()) return;
    const hash=[...new Uint8Array(digest)].map(x=>x.toString(16).padStart(2,"0")).join("");
    const choice=pair.find(([,k])=>k.sha256===hash);
    if (!choice) throw Error();
    kitEdition=choice[0];
    set("kitState",names[kitEdition]+" · "+version+" · SHA-256 일치","ok");
  } catch {
    if (!current()) return;
    set("kitState","유지보수 ZIP을 확인하지 못했습니다. 외부 ZIP 원본과 브라우저의 파일 검사 지원을 확인하세요.","bad");
  }
  match();
};
