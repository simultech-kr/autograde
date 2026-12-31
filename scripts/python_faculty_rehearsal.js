'use strict';

const form = document.querySelector('form');
const steps = Array.from(form.querySelectorAll('.task'));
const totals = Array.from(form.querySelectorAll('[data-count]'));
const summary = form.querySelector('[role="status"]');
const followup = document.getElementById('followup');
const printButton = document.getElementById('print');

function refresh() {
    const groups = totals.map(() => []);
    for (const step of steps) {
        const choice = step.querySelector('input:checked');
        groups[choice ? choice.value : 3].push(step.querySelector('.number').textContent);
    }
    totals.forEach((node, index) => {
        node.textContent = groups[index].length;
    });
    const next = [];
    if (groups[2].length) next.push('다시 점검할 단계 ' + groups[2].join(', '));
    if (groups[3].length) next.push('미확인 단계 ' + groups[3].join(', '));
    if (groups[1].length) next.push('도움을 받은 단계 ' + groups[1].join(', '));
    followup.textContent = next.join(' · ') || '네 단계를 모두 혼자 마쳤습니다.';
    followup.classList.toggle('attention', groups[2].length > 0);
    summary.hidden = false;
    printButton.hidden = false;
}

form.addEventListener('change', refresh);
form.addEventListener('reset', event => {
    if (form.querySelector('input:checked:not([value="3"])') &&
        !window.confirm('표시한 네 단계의 실습 기록을 모두 지울까요?')) {
        event.preventDefault();
        return;
    }
    // Native reset applies the default radio selections after this event.
    setTimeout(refresh, 0);
});
printButton.addEventListener('click', () => window.print());
window.addEventListener('beforeprint', refresh);
window.addEventListener('pageshow', refresh);
refresh();
