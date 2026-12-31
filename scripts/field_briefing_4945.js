// Use the paired run for this build and machine only. More workers can be slower.
if (worst > limit) {
  const other = examples.find(row => row.arch === current.arch && row.os === current.os &&
      row.python === current.python && row.kit_sha256 === current.kit_sha256 &&
      metrics(row).workers !== metrics(current).workers);
  const retry = '서버 부하를 확인하고 제출 시간을 조별로 나눠 다시 시험하세요.';
  if (!other) return set('delay', '최장 ' + sec(worst) + '입니다. ' + retry);
  const alternative = Math.max(...values(other).map(t => t.max));
  const text = '작업자 ' + metrics(other).workers + '개로 측정한 최장 대기는 ' + sec(alternative) + '입니다. ';
  return set('delay', text + (alternative <= limit
    ? '이 조건으로 실습실에서 다시 측정하세요.'
    : '두 설정 모두 목표를 넘겼습니다. ' + retry));
}
