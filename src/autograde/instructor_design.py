"""Shared, flat instructor application chrome and action hierarchy.

Navigation stays a link; mutations stay authenticated forms. Presentation never
changes authorization, storage or browser persistence.
"""

from html import escape
from urllib.parse import urlsplit

_ICONS = {
    'home': '<path d="M3 10 12 3l9 7M5 9v12h5v-7h4v7h5V9"/>',
    'classroom': '<path d="M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"/>',
    'students': '<path d="M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8M17 4a4 4 0 0 1 0 7M22 21v-2a4 4 0 0 0-3-4"/>',
    'registrations': '<path d="M12 3 3 7v5c0 5 9 9 9 9s9-4 9-9V7zM8 12l3 3 5-6"/>',
    'environments': '<path d="M3 4h18v14H3zM8 22h8M12 18v4M6 8l3 3-3 3M12 14h5"/>',
    'assignments': '<path d="M14 2H5v20h14V7zM14 2v6h5M8 12h8M8 16h8"/>',
    'reports': '<path d="M5 3h10l4 4v14H5zM14 3v5h5M9 12h6M9 16h4"/>',
    'gradebook': '<path d="M4 3h16v18H4zM4 9h16M10 3v18M4 15h16"/>',
    'results': '<path d="M4 3v18h18M8 17v-5M13 17V7M18 17v-8"/>',
    'semester-results': '<path d="M3 3h18v18H3zM3 9h18M9 9v12M12 15l2 2 4-5"/>',
    'rubrics': '<path d="M4 3h16v18H4zM8 8l2 2 4-4M8 15h8"/>',
    'exam-papers': '<path d="M14 2H5v20h14V7zM14 2v6h5M8 12h8M8 16h8"/>',
    'extensions': '<path d="M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5M12 12v10"/>',
    'settings': '<path d="M4 7h16M4 17h16M8 4v6M16 14v6"/>',
    'folder': '<path d="M3 6h7l2 3h9v11H3z"/>',
    'grid': '<rect x="3" y="3" width="7" height="7" rx="1"/><rect x="14" y="3" width="7" height="7" rx="1"/><rect x="3" y="14" width="7" height="7" rx="1"/><rect x="14" y="14" width="7" height="7" rx="1"/>',
}


def icon(name):
    return ('<svg class="ui-icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true" '
            'focusable="false">' + _ICONS.get(name, _ICONS['grid']) + '</svg>')


def navigation_icon(url):
    segment = urlsplit(url).path.rstrip('/').split('/')[-1]
    name = {'submissions': 'results', 'operations': 'classroom', 'app': 'results',
            'instructor': 'home', 'student': 'students', 'materials': 'folder', 'content': 'folder'}.get(segment, segment)
    return icon(name)


def task_card(url, title, description, *, action='열기'):
    """One keyboard-focusable destination with a visible next action."""
    return (f'<a class="portal-workflow-card ui-task-card" href="{escape(url, quote=True)}">'
            '<span class="ui-task-icon">' + navigation_icon(url) + '</span>'
            f'<strong>{escape(title)}</strong><span class="ui-task-description">{escape(description)}</span>'
            f'<span class="ui-task-next">{escape(action)} <span aria-hidden="true">→</span></span></a>')


STYLE = """
.responsive-instructor{font-size:16px;line-height:1.6;-webkit-font-smoothing:antialiased}
.responsive-instructor .instructor-header+.shell{max-width:var(--faculty-width);grid-template-columns:var(--faculty-rail) minmax(0,1fr);min-height:calc(100vh - var(--faculty-top))}
.portal-menu{background:var(--surface);border-right:1px solid var(--border)}
[data-course-choices]{border:1px solid var(--border);background:var(--surface);border-radius:var(--radius-md)}
[data-course-choices] a{display:flex;align-items:center;gap:12px;min-height:var(--control-target);padding:16px;font-size:15px;font-weight:600;text-decoration:none}
[data-course-choices] a+a{border-top:1px solid var(--border)}
[data-course-choices] a small{margin-left:auto;white-space:nowrap;color:var(--muted)}
[data-course-choices] a:hover{background:var(--soft)}
.ui-icon{width:18px;height:18px;flex:none;vertical-align:middle}
.portal-account{border-top:1px solid var(--border);padding-top:12px;margin-top:24px}
.responsive-instructor .instructor-header+.shell>main{padding:16px var(--faculty-gutter) 24px;min-width:0;background:var(--page)}
.page-heading{display:grid;grid-template-columns:auto minmax(0,1fr);align-items:center;gap:0 24px;padding:0 0 16px;margin:0 0 16px;border-bottom:1px solid var(--border)}
.page-back{display:inline-flex;align-items:center;gap:8px;min-height:44px;margin:0;color:var(--link);font-size:14px;text-decoration:none}.page-back:hover{text-decoration:underline}
.page-heading h2{grid-column:1/-1;font-size:28px;font-weight:700;letter-spacing:-.035em;line-height:1.3;margin:8px 0 0}
.page-heading nav.page-breadcrumb{display:flex;align-items:center;justify-content:flex-end;gap:4px 8px;flex-wrap:wrap;min-width:0;color:var(--muted);font-size:13px;margin:0;padding:0}
.page-heading .page-breadcrumb [aria-current=page]{color:var(--text);font-weight:600}
.page-heading .page-breadcrumb a{color:var(--muted);min-height:44px;padding:0;display:inline-flex;align-items:center}
.page-breadcrumb a:hover{text-decoration:underline;color:var(--link)}
.ui-muted{color:var(--muted);font-size:13px}.ui-toolbar{display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;margin:20px 0}
.ui-actions{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
.responsive-instructor .ui-action,.responsive-instructor .actions>a,.responsive-instructor .catalog-actions>a{display:inline-flex;align-items:center;justify-content:center;gap:8px;min-height:44px;padding:9px 14px;border:1px solid var(--border);border-radius:4px;background:var(--surface);color:var(--text);text-decoration:none;font-size:13px;line-height:1.5;font-weight:600;margin:0}
.responsive-instructor .ui-action.primary,.responsive-instructor .actions>a.primary{background:var(--accent);border-color:var(--accent);color:var(--on-accent)}
.responsive-instructor .ui-action.quiet{border-color:transparent;background:transparent;color:var(--link)}
.responsive-instructor .ui-action:hover,.responsive-instructor .actions>a:hover,.responsive-instructor .catalog-actions>a:hover{border-color:var(--accent);background:var(--soft);color:var(--link)}
.responsive-instructor .ui-action.primary:hover{background:var(--accent);color:var(--on-accent)}
.responsive-instructor .button, .responsive-instructor button{font-size:14px;border:1px solid transparent;min-height:44px;font-weight:600}
.responsive-instructor button.secondary{background:var(--surface);border-color:var(--border);color:var(--text)}
.student-result-files{display:flex;flex-wrap:wrap;gap:6px;align-items:center}
.responsive-instructor .student-result-files .ui-action{margin:0;padding:8px 10px;white-space:normal}
.student-overview .portal-metrics dd{font-size:1.25rem;overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
.student-overview .portal-section-heading{margin-top:0;align-items:center}
.responsive-instructor .semester-filter>div:first-of-type{flex:2 1 20rem}
.semester-receipts dl,.semester-receipts dd{margin:0}
.semester-receipts dt{margin-top:8px;font-weight:600}
.semester-receipts dd code{display:block;word-break:break-all;user-select:all}
.semester-export p,.semester-export .actions{margin-block:10px}
.semester-export details{margin-bottom:0}
.responsive-instructor input:not([type=checkbox]):not([type=radio]),.responsive-instructor select,.responsive-instructor textarea{font-size:var(--field-text-size);min-height:var(--control-target);padding:10px 12px}
.responsive-instructor select{line-height:1.4}
.responsive-instructor :is(button,input,select,textarea):disabled{color:var(--muted);background:var(--secondary);border-color:var(--control-border);opacity:1;cursor:not-allowed}
.responsive-instructor label{font-size:13px;font-weight:600;color:var(--text)}
.responsive-instructor .shell main .ui-panel,.responsive-instructor .shell main>section{padding:24px;background:var(--surface);border:1px solid var(--border);border-radius:4px;margin:0 0 20px}
.responsive-instructor .shell main>section>h3{font-size:17px;letter-spacing:-.02em;margin-bottom:16px}
.responsive-instructor .shell main>details{background:var(--surface);border:1px solid var(--border);border-radius:4px;padding:0 20px;margin:20px 0}
.responsive-instructor .shell main>details>summary{font-size:14px;font-weight:600;padding:16px 0}
.responsive-instructor .shell main>details>section{padding:16px 0;border-top:1px solid var(--border)}
.ui-badge{display:inline-flex;align-items:center;gap:6px;padding:3px 8px;border:1px solid transparent;border-radius:3px;background:var(--surface-raised);color:var(--muted);font-size:12px;font-weight:600;line-height:1.5;max-width:100%;overflow-wrap:anywhere}
.ui-badge[data-tone=info]{background:var(--soft);color:var(--link)}
.ui-badge[data-tone=success]{background:var(--success-bg);color:var(--success)}
.ui-badge[data-tone=warning]{background:var(--warning-bg);color:var(--warning)}
.ui-badge[data-tone=error]{background:var(--error-bg);color:var(--error)}
.ui-metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,160px),1fr));gap:12px;margin:20px 0}
.ui-metrics>div{border:1px solid var(--border);border-radius:4px;padding:18px 20px;background:var(--surface)}
.ui-metrics dt{font-size:12px;color:var(--muted)}.ui-metrics dd{margin:6px 0 0;font-size:28px;font-weight:700;line-height:1.25;font-variant-numeric:tabular-nums}
.check-history summary{overflow-wrap:anywhere;font-variant-numeric:tabular-nums;cursor:pointer}
.check-history h3{margin:20px 0 8px}.check-history dl{margin:0 0 12px}
.check-history dl>div{display:grid;grid-template-columns:minmax(9em,24%) minmax(0,1fr);gap:6px 16px;padding:12px 0;border-top:1px solid var(--border)}
.check-history dt{font-weight:600}.check-history dd{margin:0;min-width:0}
.check-history dd p{margin:6px 0;overflow-wrap:anywhere}.check-history code{color:var(--muted);white-space:normal;overflow-wrap:anywhere}
.check-history summary .ui-badge{margin-inline-start:8px}.check-scope{display:inline-block;margin:0 0 0 10px;color:var(--muted);font-weight:500}
.check-time{display:grid;margin:0 0 16px;padding:0;list-style:none;grid-template-columns:repeat(auto-fit,minmax(min(100%,200px),1fr));gap:4px 16px}
.check-time li{display:flex;align-items:baseline;justify-content:space-between;gap:8px;color:var(--muted);font-size:14px;border-bottom:1px solid var(--border);padding:6px 0}
.check-time span{font-variant-numeric:tabular-nums;color:var(--text);white-space:nowrap}
@media(max-width:640px){
 .check-history dl>div{grid-template-columns:1fr auto;align-items:center}.check-history dd{display:contents}
 .check-history dd p{grid-column:1/-1;margin:0;font-size:14px}
 .check-history .ui-action{width:100%}.check-scope{display:block;margin:6px 0}
 .check-history summary .ui-badge{margin:0}
}
.ui-empty{padding:32px;border:1px solid var(--border);background:var(--surface);border-radius:4px;text-align:center;color:var(--muted)}
.ui-empty strong{display:block;color:var(--text);font-size:17px;margin-bottom:8px}
.ui-tabs{display:flex;flex-wrap:wrap;gap:4px;padding:0;border-bottom:1px solid var(--border);margin:20px 0}
.ui-tabs a{display:inline-flex;align-items:center;min-height:44px;padding:10px 16px;border-bottom:2px solid transparent;color:var(--muted);text-decoration:none;font-size:13px;font-weight:600}
.ui-tabs a[aria-current=page]{color:var(--link);border-color:var(--accent)}
.ui-tabs a:hover{background:var(--soft);color:var(--link)}
.catalog-title{color:var(--text);font-weight:650;text-decoration:none}.catalog-title:hover{text-decoration:underline;color:var(--link)}
.operations-alerts{list-style:none;padding:0;margin:0}.operations-alerts li{display:flex;align-items:center;justify-content:space-between;gap:16px;padding:16px 0;border-bottom:1px solid var(--border)}
.operations-alerts li:last-child{border-bottom:0}.operations-alerts p{margin:4px 0 0}.operations-alerts .ui-action{flex:none}
.operations-health-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,240px),1fr));gap:20px;margin:0}
#operations-workspaces .operations-health-grid{margin-block:18px;padding-block:16px;border-block:1px solid var(--border);gap:14px}
#operations-workspaces,#operations-health{word-break:keep-all;overflow-wrap:anywhere}
.operations-health-grid dt{font-size:12px;color:var(--muted);margin-bottom:6px}.operations-health-grid dd{margin:0;font-weight:600;font-variant-numeric:tabular-nums}
#grading-latency{word-break:keep-all;overflow-wrap:anywhere}
#grading-latency dl{grid-template-columns:repeat(4,minmax(0,1fr));gap:16px}
#grading-latency dt{font-size:13px}
#grading-latency dd{font-size:1.25rem;line-height:1.35}
#grading-latency .hint{padding-top:12px;border-top:1px solid var(--border);margin-top:16px}
#grading-latency p:last-child{margin-bottom:0}
@media(max-width:1080px){#grading-latency dl{grid-template-columns:repeat(2,minmax(0,1fr))}}
.responsive-instructor .results-region{border:1px solid var(--border);background:var(--surface);border-radius:4px;padding:0 16px}
.responsive-instructor .result-table{font-size:14px}
.responsive-instructor .result-table caption{padding:16px 0;font-size:12px}
.responsive-instructor .result-table th,.responsive-instructor .result-table td{padding:14px 12px}
.responsive-instructor .result-table thead th{font-size:13px;font-weight:600;background:var(--surface-raised)}
.responsive-instructor .result-table tbody tr:last-child>*{border-bottom:0}
.responsive-instructor .result-table tbody tr:hover{background:var(--surface-raised)}
.responsive-instructor .result-table tbody th{background:transparent}
.responsive-instructor .result-table .ui-action{font-size:12px;padding:8px 10px}
.responsive-instructor .result-table details{margin:8px 0 0;font-size:12px;color:var(--muted)}
.responsive-instructor .result-table summary{min-height:var(--control-target);padding:6px 0;color:var(--link);font-weight:500}
.responsive-instructor .notice{border:1px solid var(--border);border-left:3px solid var(--accent);padding:14px 16px;font-size:13px;border-radius:3px}
.responsive-instructor .notice.warning{border-left-color:var(--warning)}.responsive-instructor .notice.error{border-left-color:var(--error)}
.responsive-instructor .portal-metrics{gap:12px;border:0}.responsive-instructor .portal-metrics>div{background:var(--surface);border:1px solid var(--border);border-radius:4px;padding:20px}
.responsive-instructor .shell main>details.portal-summary-detail{margin:8px 0 16px;padding:0;border:0;background:transparent;color:var(--muted)}
.responsive-instructor .shell main>details.portal-summary-detail>summary{padding:8px 0;font-size:13px;font-weight:500;min-height:44px}
.portal-summary-detail .portal-summary-note{margin:0 0 8px;max-width:80ch}
.responsive-instructor .portal-tools,.responsive-instructor .catalog-tools{background:var(--surface);padding:16px 20px;border:1px solid var(--border);border-radius:4px;margin:20px 0}
.responsive-instructor .portal-tools label,.responsive-instructor .catalog-tools label{margin-top:0}
.responsive-instructor :is(.portal-tools,.catalog-tools) :is(input[type=search],input[type=text],select,button){min-height:var(--control-target);line-height:1.4;padding-block:8px}
.responsive-instructor .portal-course-card,.responsive-instructor .portal-workflow-card{border-radius:4px;padding:24px}
.portal-workflow-group{margin:28px 0}.portal-workflow-group-heading{margin-bottom:14px}
.portal-workflow-group-heading h4{font-size:16px;letter-spacing:-.02em;margin:0 0 4px}
.portal-workflow-group-heading p{color:var(--muted);font-size:13px;margin:0}
.responsive-instructor .ui-task-card{display:flex;flex-direction:column;align-items:flex-start;gap:10px;min-height:170px;overflow-wrap:anywhere}
.responsive-instructor .ui-task-card strong{color:var(--text);font-size:16px;margin:0}
.responsive-instructor .ui-task-card .ui-task-icon{color:var(--link);display:inline-flex;background:var(--soft);padding:8px;border-radius:4px}
.responsive-instructor .ui-task-card .ui-task-description{font-size:13px;line-height:1.7;color:var(--muted)}
.responsive-instructor .ui-task-card .ui-task-next{color:var(--link);font-size:13px;font-weight:650;margin-top:auto;padding-top:6px}
.responsive-instructor .ui-task-card:hover,.responsive-instructor .ui-task-card:focus-visible{border-color:var(--accent);background:var(--surface-raised)}
.ui-task-launcher{display:flex;justify-content:space-between;align-items:center;gap:20px;padding:20px 24px;margin:20px 0;background:var(--soft);border:1px solid var(--border);border-radius:4px}
.ui-task-launcher h3{font-size:17px;margin:0 0 4px}.ui-task-launcher p{font-size:13px;color:var(--muted);margin:0}
.ui-task-launcher .ui-actions{flex:none}
/* These cards are nested sections; override the shared legacy section reset. */
.responsive-instructor .shell main .ui-subject-card{display:flex;flex-direction:column;gap:12px;margin:0;border:1px solid var(--border);border-radius:4px;padding:24px;background:var(--surface)}
.ui-toolbar h3{margin:0}
.ui-subject-card .ui-subject-code{font-size:12px;font-weight:650;letter-spacing:.04em;color:var(--muted)}
.ui-subject-card h3{margin:0;font-size:20px;line-height:1.4;overflow-wrap:anywhere}.ui-subject-card>p{margin:0;font-size:13px;color:var(--muted)}
.ui-subject-card .ui-action{margin-top:auto;align-self:flex-start}
.ui-subject-metrics{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;padding-block:14px;margin:0;border-block:1px solid var(--border)}
.ui-subject-metrics dt{font-size:12px;color:var(--muted)}.ui-subject-metrics dd{font-size:22px;font-weight:650;margin:4px 0 0;font-variant-numeric:tabular-nums}
.ui-course-actions{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,96px),1fr));gap:6px;min-width:0}
.ui-course-actions .ui-action{justify-content:flex-start;word-break:keep-all}
@media(min-width:1101px){
 .result-table:has(.ui-course-actions) thead th:first-child{width:18%}
 .result-table:has(.ui-course-actions) thead th:nth-last-child(2){width:18%}
 .result-table:has(.ui-course-actions) thead th:last-child{width:32%}
}
.ui-assignment-list{list-style:none;padding:0;margin:0}.ui-assignment-list li{display:flex;justify-content:space-between;align-items:center;gap:20px;padding:18px 0;border-top:1px solid var(--border)}
.ui-assignment-list h4{font-size:16px;margin:0 0 6px;overflow-wrap:anywhere}.ui-assignment-list p{font-size:13px;color:var(--muted);margin:0}.ui-assignment-list .ui-action{flex:none}
.responsive-instructor .portal-section-heading>a{font-size:13px;font-weight:600;text-decoration:none;padding:8px 12px;border:1px solid var(--border);border-radius:4px;background:var(--surface)}
.responsive-instructor .draft-navigation{gap:0;padding:6px;border:1px solid var(--border);border-radius:4px;background:var(--surface)}
.responsive-instructor .draft-navigation li{flex:1;min-width:140px}.responsive-instructor .draft-navigation a{border:0;padding:10px 12px;font-size:13px;text-align:center}
.responsive-instructor .draft-navigation a:hover{background:var(--soft)}
.responsive-instructor .draft-summary{padding:16px;border:1px solid var(--border);border-radius:4px;background:var(--surface);font-size:13px}
.draft-overview{border:1px solid var(--border);background:var(--surface);border-radius:4px;padding:20px;margin-bottom:16px}
.draft-overview p{margin:4px 0}.draft-overview .ui-toolbar{margin:0 0 12px}.draft-overview .ui-actions{margin-top:12px}
.draft-overview details{font-size:13px;color:var(--muted);margin:8px 0 0}.draft-overview summary{font-weight:500;padding:4px 0;min-height:var(--control-target)}
.responsive-instructor .account-notice{font-size:12px;color:var(--muted)}
@media(max-width:1100px){.responsive-instructor .results-region{padding:0 12px 12px}.responsive-instructor .result-table th,.responsive-instructor .result-table td{padding:10px 0}}
@media(max-width:1100px){
 .responsive-instructor .instructor-header+.shell{display:block}
 .portal-menu{border-right:0;border-bottom:1px solid var(--border)}
 .page-heading h2{font-size:26px}
}
@media(max-width:640px){
 .page-heading{grid-template-columns:minmax(0,1fr);margin-bottom:16px;padding-bottom:16px}.page-heading h2{font-size:24px}
 .page-heading nav.page-breadcrumb{justify-content:flex-start;font-size:12px;gap:0 4px}
 /* Keep one course parent and its destination on the same row as in Next.
    Longer paths and long titles can still grow without clipping their text. */
 .page-heading nav.page-breadcrumb:has(>a:only-of-type){flex-wrap:nowrap}
 .page-heading .page-breadcrumb>a:only-of-type{min-width:0;line-height:1.5;overflow-wrap:anywhere}
 .page-heading .page-breadcrumb>a:only-of-type~span{flex:none;max-width:50%;overflow-wrap:anywhere}
 .responsive-instructor .shell main .ui-panel,.responsive-instructor .shell main>section{padding:16px}
 .ui-metrics{gap:8px}.ui-metrics>div{padding:14px}.ui-metrics dd{font-size:24px}
 .ui-toolbar{align-items:stretch}.ui-toolbar .ui-actions{width:100%}.ui-toolbar .ui-action{flex:1}
 .responsive-instructor .portal-tools,.responsive-instructor .catalog-tools{padding:16px}
 .responsive-instructor .result-table th,.responsive-instructor .result-table td{grid-template-columns:minmax(0,5.5rem) minmax(0,1fr)}
 .draft-overview{padding:16px}.draft-navigation{flex-direction:column}
 .operations-alerts li{align-items:flex-start;flex-direction:column;gap:8px}
 .ui-task-launcher{align-items:stretch;flex-direction:column;padding:18px}.ui-task-launcher .ui-actions{width:100%}.ui-task-launcher .ui-action{flex:1}
 .ui-course-actions{min-width:0;grid-template-columns:1fr}.ui-assignment-list li{align-items:flex-start;flex-direction:column;gap:12px}
 .responsive-instructor .ui-task-card{min-height:0;padding:20px}.ui-subject-metrics dd{font-size:20px}
 .responsive-instructor .shell main .ui-subject-card{padding:20px}
}
@media(prefers-reduced-motion:reduce){.responsive-instructor *{scroll-behavior:auto!important}}
@media(pointer:coarse){
 .responsive-instructor button,.responsive-instructor .button,.responsive-instructor .ui-action,.portal-menu nav a,.page-back,.page-heading .page-breadcrumb a{min-height:48px}
}
@media(forced-colors:active){.ui-action,.ui-badge,.instructor-brand-mark{border:1px solid CanvasText}}
.classroom-readiness .readiness-heading{display:flex;align-items:flex-start;justify-content:space-between;flex-wrap:wrap;gap:16px}
.classroom-readiness .readiness-heading h2{font-size:21px;letter-spacing:-.025em;margin:0 0 4px}
.classroom-readiness .readiness-heading p{margin:0}.classroom-readiness .readiness-check-form{margin:0;flex:none}
.classroom-readiness .readiness-check-form button{margin:0;min-width:136px}
.classroom-readiness .readiness-check-form{display:flex;flex-wrap:wrap;align-items:center;gap:12px;max-width:100%}
.classroom-readiness .readiness-python{max-width:min(100%,335px);min-width:0}
.classroom-readiness .readiness-python label{display:flex;align-items:center;gap:8px;margin:0;cursor:pointer;font-weight:650}
.classroom-readiness .readiness-python input{width:18px;height:18px;min-height:18px;flex:none;margin:0}
.classroom-readiness .readiness-python p{margin:4px 0 0;font-size:13px;word-break:keep-all;overflow-wrap:anywhere}
.classroom-readiness .readiness-status-line{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px;margin:16px 0 4px;padding-top:16px;border-top:1px solid var(--border)}
.classroom-readiness .readiness-overall{margin:0;font-size:16px;font-weight:700}
.classroom-readiness[data-readiness-current=true][data-readiness-state=attention] .readiness-overall{color:var(--warning)}
.classroom-readiness[data-readiness-current=true][data-readiness-state=ready] .readiness-overall{color:var(--success)}
.classroom-readiness .readiness-observed,.classroom-readiness .readiness-retry{margin:4px 0;font-size:13px}
.classroom-readiness .readiness-issues{display:flex;gap:8px;flex-wrap:wrap;margin:12px 0 0;padding:0}
.classroom-readiness .readiness-issues[hidden],.classroom-readiness[data-readiness-current=false] .readiness-issues{display:none}
.classroom-readiness .readiness-issues a{display:inline-flex;align-items:center;justify-content:space-between;gap:12px;margin:0;max-width:100%;overflow-wrap:anywhere;min-height:44px;padding:8px 12px;border-radius:4px;font-weight:650;color:var(--text);font-size:14px;background:var(--secondary);text-decoration:none}
.classroom-readiness .readiness-issues a::after{content:"↓";font-weight:700}
.classroom-readiness .readiness-issues a:hover{text-decoration:underline}
.classroom-readiness .readiness-issues a[data-tone=error]{color:var(--error);background:var(--error-bg)}
.classroom-readiness .readiness-issues a[data-tone=warning]{color:var(--warning);background:var(--warning-bg)}
.classroom-readiness .readiness-cards{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:16px 0}
.classroom-readiness .readiness-card{display:flex;flex-direction:column;padding:16px;border:1px solid var(--border);border-radius:4px;background:var(--surface);min-width:0;overflow-wrap:anywhere;scroll-margin-top:calc(var(--faculty-top) + 12px)}
.classroom-readiness .readiness-card[data-readiness-state=error]{border-color:var(--error)}
.classroom-readiness .readiness-card[data-readiness-state=warning]{border-color:var(--warning)}
.classroom-readiness [data-readiness-card="portal"],.classroom-readiness [data-readiness-card="validation"]:last-child,.classroom-readiness [data-readiness-card="backup"]+[data-readiness-card="exports"]{grid-column:1/-1}
.classroom-readiness .readiness-card-heading{display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap}
.classroom-readiness .readiness-card h3{font-size:15px;line-height:1.5;margin:0}
.classroom-readiness .readiness-card-summary{font-size:14px;line-height:1.65;margin:8px 0 6px;flex:1}
.classroom-readiness .readiness-card-time{font-size:12px;margin:0}
/* Align heading, summary, time and disclosure across a pair even when only one opens. */
@media(min-width:901px){@supports(grid-template-rows:subgrid){
 .classroom-readiness .readiness-card{display:grid;grid-template-rows:subgrid;grid-row:span 4;row-gap:0}
}}
.classroom-readiness .readiness-explanation{border-top:1px solid var(--border);margin:12px 0 -8px;padding:0}
.classroom-readiness .readiness-explanation summary{font-size:13px;font-weight:600;color:var(--link);padding:10px 0;min-height:44px}
.classroom-readiness .readiness-details,.classroom-readiness .readiness-actions{font-size:14px;line-height:1.65;padding-left:20px;margin:4px 0 12px}
.classroom-readiness .readiness-actions:not(:empty){background:var(--soft);padding:8px 14px 8px 32px;border-radius:4px}
.classroom-readiness .readiness-actions li::marker{font-weight:700;color:var(--link)}
@media(min-width:901px){.classroom-readiness [data-readiness-card=portal] .readiness-info{display:flex;align-items:flex-start;gap:20px}.classroom-readiness [data-readiness-card=portal] .readiness-info>*{flex:1;min-width:0}}
.classroom-readiness .readiness-details li,.classroom-readiness .readiness-actions li{margin:5px 0;white-space:pre-wrap}
.classroom-readiness .readiness-details:empty,.classroom-readiness .readiness-actions:empty{display:none}
.classroom-readiness .readiness-boundary{margin:0;padding-top:14px;border-top:1px solid var(--border);font-size:12px;line-height:1.7}
@media(max-width:900px){.classroom-readiness .readiness-cards{grid-template-columns:1fr}}
@media(max-width:600px){.classroom-readiness .readiness-heading h2{font-size:19px}.classroom-readiness .readiness-check-form{width:100%}.classroom-readiness .readiness-check-form button{width:100%}.classroom-readiness .readiness-card{padding:14px}.classroom-readiness .readiness-status-line{align-items:flex-start}.classroom-readiness .readiness-status-line .ui-actions{width:100%}.classroom-readiness .readiness-status-line .ui-action{flex:1;min-width:0;white-space:normal;text-align:center;padding:8px 6px}.classroom-readiness .readiness-issues a{width:100%}}
"""
