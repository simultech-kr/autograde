// Faculty comparisons never import files from the operator's computer.
// Use the same cohort for the selector, the decision and the printable table.
function trialsFor(selection) {
  return examples.filter(row => row.kit_sha256 === selection.kit_sha256 &&
    row.arch === selection.arch && metrics(row).workers === metrics(selection).workers);
}

function selectExample(event) {
  reset();
  const rows = examples.filter(row => editionOf(row) === $('edition').value);
  const arch = rows[0].arch;
  configure($('machine'), [[arch,hosts[arch]]]);
  const counts = [...new Set(rows.map(row => metrics(row).workers))].sort((a,b)=>a-b);
  configure($('workers'), counts.map(count => [String(count),count+'개']));
  const trials = rows.filter(row => metrics(row).workers === Number($('workers').value));
  $('trialChoice').hidden = trials.length < 2;
  configure($('trial'), trials.map((row,i) => [String(i), (i+1)+'회차']));
  if (event?.target !== $('trial')) $('trial').value = String(trials.length - 1);
  show(trials[Number($('trial').value)]);
}

function showTrials(data) {
  const trials = trialsFor(data);
  const active = trials.indexOf(data);
  const prior = config.baseline[editionOf(data)+'-'+metrics(data).workers];
  $('trialRows').replaceChildren();
  $('series').hidden = !prior && trials.length === 1;
  for (const [i,pair] of (prior ?? []).entries()) {
    const label = 'R10.49.@@previous@@' + (prior.length === 1 ? '' : ' · '+(i+1)+'회');
    line('trialRows',label,pair);
  }
  for (const [i,row] of trials.entries()) {
    const name = 'R10.49.@@target@@' + (trials.length === 1 ? '' : ' · '+(i+1)+'회');
    line('trialRows',name,values(row).map(t => t.max),i === active);
  }
  if (trials.length > 1) {
    $('meta').append(' · '+(active+1)+'회차 / 총 '+trials.length+'회');
    $('series').querySelector('h2').textContent = prior ?
      '버전별 최장 대기시간' : '회차별 최장 대기시간';
  }
  const latest = new Map();
  for (const row of examples) {
    if (row.kit_sha256 === data.kit_sha256 && row.os === data.os && row.python === data.python)
      latest.set(metrics(row).workers,row);
  }
  $('compare').hidden = latest.size < 2;
  for (const [workers,row] of [...latest].sort(([a],[b])=>a-b))
    line('alternatives', workers+'개', values(row).map(t=>t.p95), row === data);
}

function showRange() {
  const trials = trialsFor(current);
  const worst = Math.max(...trials.flatMap(row => values(row).map(t => t.max)));
  const prior = config.baseline[editionOf(current)+'-'+metrics(current).workers];
  let message = 'R10.49.@@target@@@@particle@@ '+trials.length+'회 시험했습니다. 최장 대기는 '+sec(worst)+'입니다.';
  if (prior) {
    const old = Math.max(...prior.flat());
    const delta = Math.round(worst*1000) - Math.round(old*1000);
    message += ' R10.49.@@previous@@의 '+prior.length+'회 시험 중 최장 대기는 '+sec(old)+'입니다.';
    message += delta === 0 ? ' 이전 버전과 같습니다.' :
      ' 이번 버전에서 '+sec(Math.abs(delta)/1000)+(delta < 0 ? ' 짧았습니다.' : ' 길었습니다.');
  }
  const limit = Number($('limit').value);
  if (limit && trials.length > 1) {
    const count = trials.filter(row => values(row).every(t => t.max <= limit)).length;
    message += ' '+limit+'초 목표 충족 '+count+' / '+trials.length+'회.';
    $('range').classList.toggle('error', count !== trials.length);
  } else {
    $('range').classList.remove('error');
  }
  $('range').textContent = message;
}
