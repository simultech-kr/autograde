function row(item, result, index, passed){
  const detail=element("details");
  detail.dataset.case=String(index+1);
  detail.className=passed?"passed":"failed";
  const title=element("summary");
  const heading=element("span");
  heading.append(element("small",(item.public?"공개 ":"비공개 ")+(index+1)),item.title);
  const before=state.last.before;
  const changed=before && before.passed.includes(index)!==passed;
  const label=passed?(changed?"개선":"통과"):(changed?"재확인":"수정 필요");
  title.append(heading,element("span",label+" · "+(passed?item.weight:0)+"점"));
  detail.append(title,element("p",item.evaluation));
  if(!passed) {
    if(result.error){
      detail.append(element("pre",(result.line?result.line+"행 · ":"")+result.error));
    } else if(result.stdout.trim()===item.output.trim()){
      detail.append(element("p","출력의 앞뒤 공백과 마지막 줄바꿈을 확인하세요."));
    }
    detail.append(element("p",item.hint,"hint"));
  }
  const io=element("div","","io");
  for(const [label,text] of [["입력",item.input],["예상 출력",item.output],["실제 출력",result.stdout]]){
    const box=element("div");
    box.append(element("small",label),element("pre",text || "(출력 없음)"));
    io.append(box);
  }
  detail.append(io);
  return detail;
}
// Bound both memory and rendering. Keep one earlier answer only, and show
// the contiguous range between the shared prefix and suffix of the two runs.
function comparison(last) {
  const before=last.before;
  const fixed=last.passed.filter(i=>!before.passed.includes(i));
  const lost=before.passed.filter(i=>!last.passed.includes(i));
  const delta=last.points-before.points;
  const stats=["직전 대비 "+(delta>0?"+":"")+delta+"점"];
  if(fixed.length) stats.push("새로 통과 "+fixed.length+"개");
  if(lost.length) stats.push("다시 확인 "+lost.length+"개");
  const detail=element("details","","change");
  detail.append(element("summary",stats.join(" · ")));
  if(last.source===before.source) {
    detail.append(element("p","직전 실행과 같은 코드입니다."));
    return detail;
  }
  const a=before.source.split("\n"), b=last.source.split("\n");
  let start=0, oldEnd=a.length, newEnd=b.length;
  while(start<oldEnd && start<newEnd && a[start]===b[start]) start++;
  while(oldEnd>start && newEnd>start && a[oldEnd-1]===b[newEnd-1]){oldEnd--;newEnd--;}
  detail.append(element("small",(start+1)+"행부터 변경된 구간"));
  for(const [lines,end,prefix,style] of [[a,oldEnd,"− ","removed"],[b,newEnd,"+ ","added"]]){
    if(start<end) detail.append(element("pre",lines.slice(start,end).map(line=>prefix+line).join("\n"),style));
  }
  detail.open=oldEnd+newEnd-start*2<=6;
  return detail;
}
