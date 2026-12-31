"""Progressive maintenance notice. The CSP authorizes only the static program."""
from importlib.resources import files
import time

from . import maintenance


SCRIPT = (files('autograde').joinpath('maintenance_notice.js').read_text(encoding='utf-8')
          .removeprefix('export ') + """
  const plannedCheck = document.querySelector('[data-maintenance]');
  if (plannedCheck) watchMaintenance({host: plannedCheck});
""")


def planned_check(*, instructor=False, show_plan=False):
    """Include a static fallback, keeping dynamic values out of inline scripts."""
    daily = maintenance.daily_utc()
    if daily is None:
        return ''
    hour, minute = map(int, daily.split(':'))
    local = f'{(hour + 9) % 24:02d}:{minute:02d}'
    audience = 'instructor' if instructor else 'student'
    extra = ' data-show-plan' if show_plan else ''
    advice = ('마감을 정할 때 이 시간을 피하세요.' if instructor else
              '응답이 끊기면 다시 제출하기 전에 접수 내역을 확인하세요.')
    return (f'<div class="ag-check" role="status" aria-atomic="true" data-maintenance="{audience}"'
            f' data-daily-utc="{daily}" data-server-now="{int(time.time())}"{extra}>'
            f'<strong>정기 점검 예정 · 매일 {local} (한국 시간)</strong>'
            f'<span>점검 중에는 저장과 제출이 중단됩니다. {advice}</span></div>')
