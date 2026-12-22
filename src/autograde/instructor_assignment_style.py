"""Course assignment catalog and authoring controls."""

STYLE = """
[data-import-check]{overflow-wrap:anywhere;word-break:keep-all;margin:12px 0 18px}
[data-import-check][hidden],[data-import-summary][hidden]{display:none!important}
[data-import-check] button{margin:0}
[data-import-check] .hint{margin:6px 0;color:var(--muted);font-size:.93rem}
[data-import-status]{font-weight:600;margin:12px 0;line-height:1.6}
[data-import-status]:empty{display:none}
[data-import-status].warning{color:var(--warning)}
[data-import-summary]{background:var(--soft);border-inline-start:3px solid var(--link);padding:14px 16px}
[data-import-summary] dl{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,16rem),1fr));
  margin:12px 0 0;gap:12px 18px;font-variant-numeric:tabular-nums}
[data-import-summary] dt{font-size:.93rem;color:var(--muted)}
[data-import-summary] dd{margin:3px 0 0;font-weight:600}
#student-handoff{scroll-margin-top:6rem;overflow-wrap:anywhere}
.responsive-instructor .shell main section.practice-launch{display:flex;flex-wrap:wrap;align-items:center;gap:12px 20px;padding:16px 20px;
  border:1px solid var(--border);border-radius:var(--radius-md);background:var(--soft);margin:16px 0}
.practice-launch div{flex:1 1 22rem;min-width:0}
.practice-launch h3{font-size:1.08rem;margin:0 0 4px}
.practice-launch p{font-size:.94rem;margin:0}
.practice-launch a.button{margin:0}
#practice-sharing{scroll-margin-top:6rem;word-break:keep-all;overflow-wrap:anywhere}
#practice-sharing form{margin:0;min-width:0;max-width:100%}
#practice-sharing form label{display:flex;align-items:center;gap:8px;font-size:.94rem;margin:0 0 8px}
#practice-sharing form button{margin:0}
[data-case-editor] [hidden],.check-breakdown[hidden]{display:none!important}
[data-case-editor] [data-case] summary{overflow-wrap:anywhere;min-height:var(--control-target);cursor:pointer}
[data-case-editor] [data-case]:not([open]){margin-block:6px;padding-block:5px}
[data-case-editor] [data-case] :is(textarea,input),#negative_score{scroll-margin-block:7rem}
.case-tools{display:flex;align-items:center;gap:8px 12px;flex-wrap:wrap;margin:12px 0}
.case-tools button{margin:0}
.case-tools a,.check-breakdown a{display:inline-flex;align-items:center;min-height:var(--control-target)}
.responsive-instructor #draft-validation section.check-breakdown{margin:16px 0;padding:16px;border:1px solid var(--border);
  border-left:4px solid var(--warning);border-radius:var(--radius-md);word-break:keep-all;overflow-wrap:anywhere}
.check-breakdown h4{font-size:1.1rem;margin:0 0 8px}
.check-breakdown p{margin:6px 0}
.check-breakdown ol{padding:0;list-style:none}
.check-breakdown li{display:grid;grid-template-columns:minmax(0,1fr) auto auto;align-items:center;gap:4px 18px;
  padding-block:6px;border-top:1px solid var(--border);font-variant-numeric:tabular-nums}
.check-breakdown li a{overflow-wrap:anywhere}
.check-breakdown .verdict{font-size:.9rem;font-weight:650;justify-self:start;padding:3px 8px;border-radius:var(--radius-md)}
.check-breakdown .match{color:var(--success);background:var(--success-bg)}
.check-breakdown .mismatch{color:var(--warning);background:var(--warning-bg)}
@media(max-width:640px){
  .case-tools [data-case-save]{width:100%}
  .check-breakdown li{grid-template-columns:minmax(0,1fr) auto;padding-bottom:10px}
  .check-breakdown li a{grid-column:1/-1}
}
section[data-student-handoff]{min-width:0;margin:18px 0;padding:clamp(14px,2vw,22px);background:var(--surface);border:1px solid var(--border);border-radius:var(--radius-md)}
#student-handoff h3{margin:0 0 12px;font-size:1.14rem}
#student-handoff p{margin:4px 0;font-size:.94rem}
#student-handoff .handoff-course{color:var(--muted)}
#student-handoff .handoff-title{font-size:1rem;margin-bottom:10px}
#student-handoff :is(.handoff-title,.handoff-course,.handoff-local){word-break:keep-all}
#student-handoff .handoff-local{color:var(--warning);background:var(--warning-bg);padding:8px 12px;margin:10px 0;border-radius:var(--radius-sm)}
#student-handoff :is(input,textarea){width:100%;font:inherit;line-height:1.55;padding:9px 12px;margin:8px 0;min-width:0}
#student-handoff .handoff-actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin-top:4px}
#student-handoff button{margin:0}
#student-handoff [hidden]{display:none}
#student-handoff a{display:inline-flex;min-height:var(--control-target);align-items:center;gap:4px;padding:0 8px}
#student-handoff a span{font-size:.84rem}
#student-handoff [role=status]:not(:empty){margin-top:8px;color:var(--link);font-weight:650}
#student-handoff details{margin:12px 0 0;background:transparent;border:0;border-top:1px solid var(--border);padding:0}
#student-handoff summary{padding:12px 0 0;color:var(--link);min-height:var(--control-target);cursor:pointer}
@media(max-width:520px){
  #student-handoff .handoff-actions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
  #student-handoff button{padding-inline:5px}
  #student-handoff a{grid-column:1/-1;justify-content:center}
}
.responsive-instructor .faculty-editor{border:1px solid var(--border);border-radius:var(--radius-md);padding:4px 16px;
  margin:12px 0 20px;overflow-wrap:anywhere;word-break:keep-all}
.faculty-editor summary{cursor:pointer;font-weight:650;min-height:var(--control-target);padding-block:10px}
.faculty-editor p{max-width:68ch;margin:8px 0 12px;line-height:1.6}
.faculty-editor form{margin:14px 0}.faculty-editor button{margin-block-start:8px}
.assignment-workshop{overflow-wrap:anywhere;word-break:keep-all}
.responsive-instructor details[data-term-picker]{border:1px solid var(--border);border-radius:var(--radius-md);
 padding:0 16px;margin:12px 0 18px;background:var(--panel);overflow-wrap:anywhere}
[data-term-picker]>summary{padding:14px 0;cursor:pointer;color:var(--link);font-weight:650}
[data-term-picker] form{margin:0 0 16px;display:block}
[data-term-picker] p,[data-term-result] p{color:var(--muted);line-height:1.6;margin:0 0 14px}
.term-grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,18rem),1fr));gap:8px}
.term-grid label.term-option,.term-grid>a{display:flex;gap:12px;align-items:center;margin:0;padding:12px;
 border:1px solid var(--border);border-radius:var(--radius-md);min-width:0;line-height:1.5;cursor:pointer}
.term-grid label.term-option:has(:checked),.term-grid>a:hover{background:var(--soft);border-color:var(--link)}
.term-grid label.term-option:has(:disabled){cursor:default;color:var(--muted);border-style:dashed}
.term-grid label.term-option input{margin:0;width:18px;height:18px;flex:0 0 18px;accent-color:var(--link)}
.term-grid span.term-topic{display:block;font-size:.89rem;color:var(--muted);font-variant-numeric:tabular-nums}
.term-grid span strong{display:block;font-weight:600;font-size:1rem}
.term-grid>a{justify-content:space-between;text-decoration:none;overflow-wrap:anywhere;color:var(--text)}
.term-grid>a strong{white-space:nowrap;color:var(--link);font-size:.92rem}
.term-actions{display:flex;align-items:center;flex-wrap:wrap;gap:10px 16px;padding:16px 0}
.term-actions [data-term-count]{margin-right:auto;white-space:nowrap;font-variant-numeric:tabular-nums}
.term-actions [hidden]{display:none!important}
.term-week,.term-row{margin:16px 0 0;padding:14px 16px;min-width:0;max-width:100%;box-sizing:border-box;
  background:var(--soft);border:1px solid var(--border);border-radius:var(--radius-md)}
.term-week h4,.term-row legend{font-size:1rem;font-weight:650;margin:0 0 6px;overflow-wrap:anywhere;color:var(--text)}
.term-week small,.term-grid>a small{color:var(--muted);font-weight:400;font-size:.9rem}
.term-grid>a:has(small){flex-wrap:wrap}
.term-grid>a small{width:100%;font-variant-numeric:tabular-nums}
.term-dates{display:grid;gap:12px 20px;grid-template-columns:repeat(auto-fit,minmax(min(100%,16rem),1fr))}
.term-dates>div,.term-dates label{display:block;min-width:0;margin:0;font-size:.93rem}
.responsive-instructor .term-dates input[type=datetime-local]{display:block;box-sizing:border-box;width:100%;min-width:0;
  min-height:44px;margin:5px 0 0;padding:7px 9px;background:var(--panel);color:var(--text);font-size:1rem}
[data-term-time]:not(:empty){display:block;margin-top:6px;font-size:.86rem;color:var(--muted);
  line-height:1.4;font-variant-numeric:tabular-nums;overflow-wrap:anywhere}
[data-term-schedule] form{margin:0;display:block;min-width:0}
.term-move[hidden],[data-term-notice]:empty{display:none!important}
.term-move{display:flex;flex-wrap:wrap;gap:6px 10px;justify-content:flex-end;margin-top:10px}
.term-move button{margin:0;min-height:40px;font-size:.9rem}
[data-term-notice]:not(:empty){position:sticky;bottom:8px;padding:12px;background:var(--panel);
  border:1px solid var(--border);border-left:4px solid var(--link);line-height:1.5;z-index:1}
[data-term-schedule] .actions{margin-top:18px}
[data-term-overview] ol{list-style:none;padding:0;margin:20px 0 0}
[data-term-overview] li{border-top:1px solid var(--border);margin:0}
[data-term-overview] li:target{background:var(--soft);border-inline-start:4px solid var(--link)}
[data-term-overview] li a+a{border-top:1px dashed var(--border)}
[data-term-checks] form{display:block;min-width:0}
.term-check{padding:12px 0;border-top:1px solid var(--border);min-width:0}
.term-check label,.term-confirm{display:flex;gap:10px;align-items:flex-start;overflow-wrap:anywhere}
.term-check small{display:block;margin:4px 0;color:var(--muted);font-size:.92rem}
.term-check pre{white-space:pre-wrap;overflow-wrap:anywhere;background:var(--soft);padding:12px}
.term-check details{min-width:0;margin:0;padding-inline-start:28px}
.term-check summary{color:var(--link);padding:10px 0;cursor:pointer}
.term-confirm{border-top:1px solid var(--border);padding-top:18px}
[data-term-overview] li a{display:grid;grid-template-columns:minmax(0,1fr) 15rem 11rem;gap:10px;
  align-items:center;padding:14px 8px;text-decoration:none;line-height:1.5;color:var(--text);overflow-wrap:anywhere}
[data-term-overview] li a:is(:hover,:focus-visible){background:var(--soft)}
.term-title small,.term-limits{display:block;font-size:.9rem;color:var(--muted);font-variant-numeric:tabular-nums}
.term-state{color:var(--link);font-weight:650;text-align:right}
@media(max-width:1050px){
  [data-term-overview] li a{grid-template-columns:minmax(0,1fr) auto}
  .term-limits{grid-row:2;grid-column:1/-1}
}
@media(max-width:600px){
  [data-term-overview] li a{grid-template-columns:minmax(0,1fr);padding-inline:0}
  .term-state{text-align:left}
}
@media(max-width:480px){
  .term-row,.term-week{padding:10px}
  .term-move{justify-content:flex-start}
  .term-move button{padding:6px 8px;flex:1 1 auto}
  .responsive-instructor .term-dates input[type=datetime-local]{font-size:.9rem;padding-inline:4px}
  .responsive-instructor details[data-term-picker]{padding-inline:10px}
  .responsive-instructor .term-week{padding-inline:0;background:none;border:none;border-top:1px solid var(--border);
    border-radius:0}
}
@media(max-width:600px){.term-actions button[type=submit]{width:100%}.term-grid>a{flex-wrap:wrap}}
.workshop-heading,.workshop-action{display:flex;align-items:center;gap:6px 16px;justify-content:space-between;flex-wrap:wrap}
.assignment-workshop .workshop-heading h3,.assignment-workshop form,.assignment-workshop button{margin:0}
.workshop-heading>a{display:inline-flex;align-items:center;min-height:var(--control-target)}
[data-python-quick-start]{display:flex;align-items:center;justify-content:space-between;gap:12px 24px;
 margin:8px 0 18px;padding:16px;background:var(--soft);border-inline-start:3px solid var(--link)}
[data-python-quick-start] form{flex:none}
[data-python-quick-start] p{margin:4px 0;max-width:60ch;line-height:1.6}
[data-python-quick-start] small{display:block;font-size:.9rem;line-height:1.5;color:var(--muted)}
@media(max-width:760px){
 [data-python-quick-start]{flex-direction:column;align-items:stretch;padding:12px}
 [data-python-quick-start] button{width:100%}
}
#assignment-author,#campus-cafe{scroll-margin-top:6rem}
#campus-cafe{margin:20px 0 24px;container-type:inline-size}
#campus-cafe h3,#campus-cafe h4{margin:0;line-height:1.4}
#campus-cafe p{margin:6px 0 12px;line-height:1.55;color:var(--muted);font-size:.94rem}
#campus-cafe .cafe-grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
#campus-cafe article{display:flex;flex-direction:column;min-width:0;padding:16px;background:var(--surface);
 border:1px solid var(--border);border-radius:var(--radius-md);word-break:keep-all;overflow-wrap:anywhere}
#campus-cafe article>span{font-size:.875rem;color:var(--link);font-weight:650;margin-bottom:6px}
#campus-cafe h4{font-size:1.1rem;color:var(--text)}
#campus-cafe article details{margin:auto 0 10px;border:none;padding:0;background:none}
#campus-cafe article summary{color:var(--link);font-size:.93rem;min-height:44px;line-height:1.5;cursor:pointer;padding:10px 0}
#campus-cafe .workshop-example{grid-template-columns:minmax(0,1fr);gap:6px}
#campus-cafe .workshop-example pre{white-space:pre-wrap;overflow-wrap:anywhere;word-break:normal}
#campus-cafe button{width:100%;min-height:44px}
#campus-cafe .cafe-grid+p{font-size:.875rem;margin-top:12px}
@container (max-width:690px){#campus-cafe .cafe-grid{grid-template-columns:minmax(0,1fr)}}
.responsive-instructor .assignment-workshop>p,.workshop-action p{color:var(--muted);line-height:1.6;margin:0 0 12px;font-size:.94rem}
.responsive-instructor .assignment-workshop details.workshop-item{border:0;border-top:1px solid var(--border);
 padding:0;border-radius:0;background:transparent;margin:0;scroll-margin-top:6rem}
.assignment-workshop .workshop-item>summary{display:grid;align-items:center;list-style:none;gap:4px 12px;
 grid-template-columns:3rem minmax(0,.95fr) minmax(0,1.15fr) 1rem;cursor:pointer;min-height:52px;
 padding:10px 8px 10px 0;line-height:1.45;color:var(--text);font-size:1rem}
.workshop-item>summary::-webkit-details-marker{display:none}
.workshop-item>summary::after{content:"";width:8px;height:8px;border-right:2px solid var(--link);
 border-bottom:2px solid var(--link);transform:rotate(45deg) translateY(-2px);justify-self:center}
.workshop-item[open]>summary::after{transform:rotate(225deg) translateY(-2px)}
.workshop-item[open]>summary,.workshop-item>summary:hover{background:var(--soft)}
.workshop-no{color:var(--link);font-variant-numeric:tabular-nums;font-size:.9rem;text-align:center;font-weight:700}
.workshop-topic{font-size:.9rem;color:var(--muted);font-weight:450}
.workshop-preview{padding:14px 0 16px}
.workshop-preview>p{margin:0 0 14px;line-height:1.6;max-width:72ch}
.workshop-example{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin-bottom:12px}
.workshop-example>div{min-width:0;border-left:3px solid var(--border);padding-inline:12px}
.workshop-example span{color:var(--muted);font-size:.875rem}
.assignment-workshop .workshop-example pre{color:var(--text);white-space:pre;font-size:1rem;overflow-x:auto;
 margin:4px 0 0;padding:0;border:0;background:none}
.workshop-action p{margin:0}
@media(max-width:560px){.workshop-example{grid-template-columns:minmax(0,1fr)}}
@media(max-width:760px){
 .assignment-workshop .workshop-item>summary{grid-template-columns:2.5rem minmax(0,1fr) 1rem;gap:2px 8px}
 .workshop-topic{grid-column:2}.workshop-item>summary::after{grid-column:3;grid-row:1/3}
 .workshop-no{grid-row:1/3}.assignment-workshop .workshop-action form{width:100%}
}
.assignment-create [data-save-status],.assignment-create .hint,.assignment-templates .hint,.grading-package p,[data-language-settings] .hint{font-size:14px;line-height:1.65;color:var(--muted);margin:8px 0}
.assignment-create [data-save-status]{font-size:13px}
.assignment-create [data-language-settings] .grid{grid-template-columns:minmax(0,1fr) minmax(0,.75fr) minmax(0,1.3fr)}
[data-language-settings] .grid>div{min-width:0}
[data-practice-guide] p{margin:4px 0 8px}
[data-practice-option]{display:flex;align-items:center;gap:8px;min-height:44px;margin:0}
[data-practice-option]:has(:disabled){color:var(--muted)}
[data-practice-option][hidden],[data-practice-guide][hidden],[data-practice-saved][hidden]{display:none}
[data-practice-saved] pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:290px;overflow:auto}
.responsive-instructor :is(.assignment-create,#draft-problem) textarea{min-height:124px;resize:vertical;line-height:1.65}
.assignment-templates{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,365px),1fr));gap:16px}
.assignment-templates h3{font-size:17px;margin:0;display:flex;align-items:center;gap:8px;flex-wrap:wrap}
.assignment-templates .actions{gap:8px;margin-top:12px}
.grading-package{padding:14px 16px;margin:16px 0;background:var(--surface-raised);border:1px solid var(--border);border-radius:4px}
.grading-package ul{display:flex;flex-wrap:wrap;gap:8px 24px;list-style:none;margin:8px 0;padding:0;font-size:14px}
.grading-package p{margin-bottom:0}
.grading-package code{color:var(--link);font-family:var(--font-mono)}
[data-python-editor]{border-block:1px solid var(--border);padding:14px 0;margin:12px 0}
[data-python-editor]>p{margin:0 0 10px}
[data-python-editor] [data-editor-message]{font-size:14px;margin-inline-start:8px;overflow-wrap:anywhere}
[data-python-editor] textarea[data-python-source]{display:block;background:var(--surface-raised);color:var(--text);width:100%;max-width:100%;min-height:156px;box-sizing:border-box;resize:vertical;line-height:1.55;font:15px/1.55 var(--font-mono);white-space:pre;tab-size:4;overflow:auto;padding:14px}
[data-python-editor] [data-code-size]{display:block;text-align:right;margin:4px 0 12px;font-variant-numeric:tabular-nums}
.python-code-columns{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,360px),1fr));gap:12px 20px}
.python-code-columns>div{min-width:0;display:grid;grid-template-rows:auto 1fr auto auto;grid-template-columns:minmax(0,1fr)}
.python-code-columns label{font-weight:700}
.python-code-columns .hint{margin:4px 0 10px;font-size:14px}
.output-ending:not([hidden]){display:flex;align-items:center;flex-wrap:wrap;gap:8px 12px;margin:0 0 12px}
.output-ending button{margin:0}
.output-ending [hidden]{display:none!important}
[data-python-editor][hidden],[data-python-editor] [hidden]{display:none!important}
@media(max-width:640px){[data-python-editor] [data-editor-message]{display:block;margin:4px 0}[data-python-editor] button{width:100%}}
#case-insights{margin-top:20px}
#case-insights .result-table .meta{margin-top:4px}
#case-insights a.case-count{display:inline-flex;min-width:52px;min-height:44px;align-items:center;justify-content:center;padding:0 10px;font-weight:700;color:var(--link);background:var(--surface-raised);border:1px solid var(--border);border-radius:6px;text-decoration:underline;text-underline-offset:3px}
#case-insights a.case-count:is(:hover,:focus-visible){border-color:currentColor}
#case-insights .case-comparison{display:flex;align-items:center;flex-wrap:wrap;gap:6px 10px;margin-top:8px;font-weight:400;font-size:.9rem}
#case-insights .case-comparison>*{white-space:normal;word-break:keep-all}
#case-insights .case-comparison a.case-count{padding:6px 10px;text-decoration:none}
#case-insights .case-comparison a.case-count:is(:hover,:focus-visible){text-decoration:underline}
@media(min-width:1101px){
 #case-insights .result-table th:first-child{width:55%}
 #case-insights .result-table tr>:not(:first-child){text-align:center;font-variant-numeric:tabular-nums}
}
@media(max-width:1100px){
 #case-insights .result-table tbody tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr))}
 #case-insights .result-table tbody th{grid-column:1/-1;display:block}
 #case-insights .result-table tbody tr td{display:block;text-align:center;border:0}
 #case-insights .cell-label{margin-bottom:4px}
}
@media(max-width:640px){
 #case-insights .ui-metrics{grid-template-columns:repeat(3,minmax(0,1fr));gap:6px}
 #case-insights .ui-metrics>div{display:flex;flex-direction:column;justify-content:space-between;padding:10px 6px;text-align:center;word-break:keep-all}
 #case-insights .ui-metrics dd{font-size:20px}
}
@media(max-width:880px){
 .assignment-create [data-language-settings] .grid{grid-template-columns:minmax(0,1fr);gap:0}
 .assignment-workshop button,.assignment-templates .actions a{width:100%}
 .grading-package ul{flex-direction:column}
}
.assignment-catalog .catalog-heading{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;margin:0 0 8px;gap:8px;border-bottom:1px solid var(--border);padding-bottom:8px}
.assignment-catalog .catalog-heading .ui-tabs{margin:0;border:0;gap:0;flex-wrap:nowrap}
.assignment-catalog .catalog-heading .ui-tabs a{padding:8px;white-space:nowrap}
.assignment-catalog .catalog-heading>.ui-action{flex:none}
.responsive-instructor .assignment-catalog .catalog-tools{display:grid;grid-template-columns:minmax(140px,1fr) minmax(150px,.6fr) auto;margin:4px 0;padding:4px 0 8px;gap:8px 12px;align-items:end;background:transparent;border:0}
.responsive-instructor .assignment-catalog .catalog-trash-tools{grid-template-columns:minmax(140px,1fr) auto}
.assignment-catalog .catalog-tools>div{min-width:0}
.assignment-catalog .catalog-tools label{margin:0 0 4px}
.assignment-catalog .catalog-search-actions{display:flex;align-items:center;gap:4px}
.assignment-catalog .catalog-search-actions button{margin:0;white-space:nowrap}
.assignment-catalog .catalog-search-actions .ui-action{padding-inline:10px}
.assignment-catalog .catalog-active-filters{display:flex;flex-wrap:wrap;gap:4px 8px;margin:0 0 4px}
.assignment-catalog .catalog-filter-chip{display:inline-flex;align-items:center;gap:8px;min-height:44px;padding:6px 10px;border:1px solid var(--border);border-radius:6px;color:var(--text);background:var(--surface);font-size:13px;text-decoration:none;max-width:100%;overflow-wrap:anywhere}
.assignment-catalog .catalog-filter-chip:hover{border-color:var(--accent);color:var(--link);background:var(--soft)}
.assignment-catalog .catalog-result-summary{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:4px 12px;min-height:44px;margin:0;font-size:13px;color:var(--muted)}
.assignment-catalog .catalog-result-count{margin:0}
.assignment-catalog .assignment-selection-tools{display:flex;align-items:center;flex-wrap:wrap;gap:4px 12px}
.assignment-catalog .assignment-selection-tools label{display:inline-flex;align-items:center;gap:6px;min-height:44px;margin:0;font-weight:500}
.assignment-catalog [data-assignment-selection-status]{font-variant-numeric:tabular-nums}
.assignment-catalog .assignment-bulk-panel{margin:0 0 8px;padding:8px 12px;border:1px solid var(--border);border-radius:6px;background:var(--surface)}
.assignment-catalog .assignment-bulk-panel[data-enhanced=true]{position:sticky;top:8px;z-index:2;background:var(--soft)}
.assignment-catalog .assignment-bulk-panel[data-enhanced=true]>summary{display:none}
.assignment-catalog .assignment-bulk-toolbar{display:flex;align-items:center;flex-wrap:wrap;gap:8px}
.assignment-catalog .assignment-bulk-toolbar button{margin:0}
.responsive-instructor .assignment-catalog .assignment-delete-action{color:var(--error);border:1px solid var(--error);background:var(--surface)}
.assignment-catalog .assignment-delete-action:hover:not(:disabled){background:var(--error-bg)}
.assignment-catalog .assignment-bulk-panel p{margin:4px 0;font-size:13px}
.assignment-catalog .assignment-bulk-help{margin:8px 0;font-size:13px;color:var(--muted)}
.assignment-catalog .assignment-bulk-help summary{min-height:44px;padding:8px 0}
.assignment-catalog .results-region{margin:0 0 8px}
.responsive-instructor .assignment-catalog .result-table caption{position:absolute;width:1px;height:1px;padding:0;margin:-1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap}
.assignment-catalog .assignment-selection{display:inline-flex;margin:0 8px 0 0;min-height:44px}
.assignment-catalog .catalog-actions{margin:12px 0}
@media(max-width:760px){
 .responsive-instructor .assignment-catalog .catalog-tools{grid-template-columns:minmax(0,1fr) auto}
 .assignment-catalog .catalog-search-field{grid-column:1/-1}
 .assignment-catalog .catalog-state-field{grid-column:1}
 .assignment-catalog .catalog-search-actions{grid-column:2;justify-content:flex-end}
 .assignment-catalog .catalog-heading>.ui-action{padding-inline:10px}
 .assignment-catalog .catalog-heading .ui-tabs a{padding-inline:6px}
 .assignment-catalog .catalog-trash-tools .catalog-search-field{grid-column:1}
 .assignment-catalog .catalog-tools button{width:auto}
}
"""
