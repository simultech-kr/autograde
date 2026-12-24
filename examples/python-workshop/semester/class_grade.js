function grade(results) {
  const previous=state.high;
  const passed=[];
  let points=0;
  lesson.tests.forEach((test,i)=>{
    const r=results[i];
    if(!r.error && normalized(r.stdout)===normalized(test.output)){
      passed.push(i);
      points+=test.weight;
    }
  });
  state.runs++;
  state.high=Math.max(previous??0,points);
  const before=state.last && {source:state.last.source,points:state.last.points,passed:state.last.passed};
  state.last={source:state.source,results,points,previous,passed,before};
  show();
}
