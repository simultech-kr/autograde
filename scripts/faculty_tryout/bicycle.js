// The first and third submissions used integer division without rounding up.
function bicycleFees(minutes){
  const extra=Math.max(0,minutes-30);
  const whole=Math.floor(extra/10), remainder=extra%10;
  const fee=blocks=>Math.min(3000,blocks*500);
  return {extra,whole,remainder,partial:fee(whole),correct:fee(whole+(remainder?1:0))};
}
const won=amount=>amount.toLocaleString("ko-KR")+"원";
function showFee(){
  const input=id("duration"), value=input.value.trim();
  const minutes=Number(value);
  const valid=/^\d{1,4}$/.test(value)&&minutes>=1&&minutes<=1440;
  input.setAttribute("aria-invalid",String(!valid));
  if(!valid){
    id("bug").textContent=id("right").textContent="—";
    id("why").textContent="1부터 1,440까지의 정수를 쉼표 없이 입력하세요.";
    return;
  }
  const {extra,whole,remainder,partial,correct}=bicycleFees(minutes);
  id("bug").textContent=won(partial);
  id("right").textContent=won(correct);
  let reason;
  if(!extra)reason="30분까지는 무료입니다. 31분을 선택해 보세요.";
  else if(partial===3000)reason="두 계산 모두 최대 요금에 도달했습니다. 나머지 계산의 차이는 41분에서 확인해 보세요.";
  else if(!remainder)reason="초과 "+extra+"분은 정확히 "+whole+"구간입니다. 1분 더 이용하면 어떻게 될까요?";
  else reason="초과 "+extra+"분을 10으로 나눈 몫은 "+whole+"입니다. 남은 "+remainder+"분도 한 구간으로 세어야 합니다.";
  id("why").textContent=reason;
}
id("duration").addEventListener("input",event=>{
  const value=event.target.value.trim();
  const n=all("#minutes button").findIndex(button=>button.textContent===value+"분");
  select(id("minutes"),n);
});

// Independent practice pairs. Never replay the instructor's hidden test inputs.
function compareCase(n){
  all("#case-feedback > div").forEach((detail,i)=>detail.hidden=n!==i);
  const examples=[[29,30],[40,50],[30,31],[40,41],[90,100]][n];
  const body=id("practice").tBodies[0];
  body.replaceChildren();
  for(const minutes of examples){
    const {correct,partial}=bicycleFees(minutes);
    const row=body.insertRow();
    row.insertCell().textContent=minutes+"분";
    row.insertCell().textContent=won(correct);
    const current=row.insertCell();
    current.textContent=won(partial);
    if(partial!==correct)current.className="lower";
  }
}
