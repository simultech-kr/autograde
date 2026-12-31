// Only offer to edit an exact statement in the exercise. A score in an
// example, input constraint or source listing is not a grading instruction.
function scoreNotice(d){
  if(!d.tests.length || d.tests.some(t=>!Number.isFinite(t.weight)||t.weight<=0||t.weight>10000))return null;
  // 50 tests at 10,000 points each stay below the exact integer limit at 8 places.
  const scaled=d.tests.reduce((n,t)=>n+Number(t.weight.toFixed(8).replace(".","")),0);
  const limit=(scaled/1e8).toFixed(8).replace(/\.?0+$/,""), open=d.tests.filter(t=>t.public).length;
  const hidden=d.tests.length-open;
  const detail="공개 "+open+"개 · 비공개 "+hidden+"개 · 총점 "+limit+"점";
  const fixed="공개 예시 세 개와 비공개 테스트 두 개가 각각 20점입니다.";
  if(d.task.includes(fixed) && (open!==3 || hidden!==2 || d.tests.some(t=>t.weight!==20))){
    const next=open && hidden?"공개 예시와 비공개 테스트를 함께 채점합니다.":"총점은 "+limit+"점입니다.";
    return {start:d.task.indexOf(fixed),old:fixed,next,detail};
  }
  for(const m of d.task.matchAll(/^[ \t]*(총점은[ \t]+([0-9]+(?:\.[0-9]{1,8})?)점입니다\.)[ \t]*$/gm)){
    if(Number(m[2])!==Number(limit)){
      return {start:m.index+m[0].indexOf(m[1]),old:m[1],next:"총점은 "+limit+"점입니다.",detail};
    }
  }
  return null;
}
function updateScoreText(box,notice){
  if(!notice || box.value.slice(notice.start,notice.start+notice.old.length)!==notice.old)return;
  box.setRangeText(notice.next,notice.start,notice.start+notice.old.length,"select");
  box.dispatchEvent(new Event("input",{bubbles:true}));
  box.focus();
}
function reviewScoreText(d){
  const notice=scoreNotice(d), change=el("score-fix");
  change.hidden=!notice;
  el("preview").disabled=!!notice;
  if(!notice)return;
  change.textContent="설명 수정 · “"+notice.next+"”";
  change.onclick=()=>{
    const live=scoreNotice(current());
    if(!live || live.old!==notice.old || live.next!==notice.next){refresh();return;}
    step("problem",el("task"));
    updateScoreText(el("task"),live);
  };
  return "문제 설명의 “"+notice.old+"”와 현재 채점 기준이 다릅니다. "+notice.detail+"입니다. 설명을 직접 수정하거나 다음 문장으로 바꾸세요.";
}
