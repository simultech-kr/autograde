// A transparent walk through the public example. No code execution or score submission.
(() => {
  const cards = Array.from(document.querySelectorAll('#scores li'));
  const toggle = id('score-toggle');
  const next = id('trace-next');
  function render(score, step) {
    cards[2].textContent = String(score);
    let count = 0, run = 0, best = 0;
    let state = '한 단계씩 실행하면서 두 변수가 언제 달라지는지 살펴보세요.';
    id('trace-now').textContent = id('trace-best').textContent = '0';
    for (const [i, card] of cards.entries()) {
      const value = Number(card.textContent);
      const passed = value >= 70;
      const previous = best;
      if (passed) count++;
      run = passed ? run + 1 : 0;
      best = Math.max(best, run);
      const active = i + 1 === step;
      card.classList.toggle('break', !passed);
      card.classList.toggle('seen', i < step);
      card.setAttribute('aria-current', active ? 'step' : 'false');
      card.setAttribute('aria-label', (i+1)+'번째 '+value+'점 · '+(passed?'통과':'미통과'));
      if (active) {
        id('trace-now').textContent = String(run);
        id('trace-best').textContent = String(best);
        state = step + ' / 6 · ' + value + '점. ' + (!passed ? '현재 기록만 0으로 초기화하고 최장 기록은 유지합니다.' :
          (best > previous ? '최장 기록을 '+best+'회로 갱신합니다.' : '현재 기록은 늘지만 최장 기록은 그대로입니다.'));
      }
    }
    id('trace-state').textContent = state;
    id('score-count').textContent = String(count);
    id('score-best').textContent = String(best);
    next.disabled = step === cards.length;
    toggle.textContent = '세 번째 점수를 ' + (score === 69 ? '70으로 변경' : '69로 변경');
    next.onclick = () => render(score, step + 1);
    toggle.onclick = () => render(score === 69 ? 70 : 69, 0);
  }
  id('trace-reset').onclick = () => render(69, 0);
  document.querySelector('.trace-tools').hidden = false;
  document.querySelectorAll('a[href^="#"]').forEach(a => a.addEventListener('click', hideCode));
  render(69, 0);
})();
