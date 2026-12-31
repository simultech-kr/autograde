"""Course assignment catalog and authoring controls."""

STYLE = """
.assignment-import{word-break:keep-all;overflow-wrap:anywhere}
.assignment-import .import-target{display:flex;align-items:center;flex-wrap:wrap;gap:8px 20px}
.import-target>div{flex:1 1 24rem;min-width:0}
.import-target h3{margin:0;font-size:1.05rem}
.import-target p,.assignment-import .import-origin p{margin:5px 0;color:var(--muted);line-height:1.6;font-size:.94rem}
.assignment-import .import-privacy{font-size:.94rem;line-height:1.6;background:var(--soft);padding:12px 14px;
 border-inline-start:3px solid var(--link);margin-block:12px}
.assignment-import .import-origin{padding:12px 16px;background:var(--soft);border-radius:var(--radius-md);font-size:.94rem}
.assignment-import .import-origin code{white-space:normal;overflow-wrap:anywhere}
.assignment-import .import-origin details.import-guide{padding:0;border:0;margin:0;background:none}
.assignment-import .import-origin summary{padding-block:9px;min-height:var(--control-target)}
.assignment-import input[type=file]{box-sizing:border-box;min-width:0;width:100%}
.assignment-import .import-guide{padding:10px 14px;background:var(--soft);overflow-wrap:anywhere}
.assignment-import .import-guide summary{cursor:pointer;color:var(--link);font-weight:650}
.assignment-import .import-guide ul{padding-inline-start:1.4em}
.assignment-import .import-guide li{margin-block:8px}
.assignment-import .import-guide code{white-space:normal;overflow-wrap:anywhere}
.assignment-import h4{font-size:1.08rem;margin:18px 0 8px}
.assignment-import [data-import-check] h4:last-child{border-top:1px solid var(--border);padding-top:16px}
.assignment-import [data-save-status]:empty{display:none}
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
#browser-setup :is(h3,p,label){word-break:keep-all;overflow-wrap:anywhere}
#browser-setup form button{margin:0}
#browser-setup :is(p + p,p + .actions){margin-top:8px}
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
.responsive-instructor #draft-validation section[data-check-passed]{border-left-color:var(--success)}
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
.workshop-action{display:flex;align-items:center;gap:6px 16px;justify-content:space-between;flex-wrap:wrap}
.assignment-workshop form,.assignment-workshop button{margin:0}
.assignment-workshop #workshop-heading{margin:0 0 6px}
.assignment-workshop .workshop-more{margin:24px 0 10px;font-size:1.08rem}
.responsive-instructor .assignment-start{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:16px}
.assignment-start a.button{margin:0}
#offline-author{scroll-margin-top:10rem}
.lesson-starts{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,21.5rem),1fr));gap:16px;margin:16px 0 18px}
.lesson-starts article{display:flex;flex-direction:column;justify-content:space-between;gap:14px;min-width:0;
 border:1px solid var(--border);border-radius:var(--radius-md);padding:18px;background:var(--surface)}
.lesson-starts .lesson-kind{font-size:.9rem;color:var(--link);font-weight:650}
.lesson-starts article h4{font-size:1.16rem;margin:6px 0;line-height:1.4}
.lesson-starts p{font-size:.95rem;line-height:1.6;margin:6px 0;color:var(--text)}
.lesson-starts small{display:block;font-size:.9rem;line-height:1.5;color:var(--muted)}
.lesson-tools{display:flex;align-items:flex-start;gap:6px 16px;flex-wrap:wrap}
.lesson-tools details{min-width:0;max-width:100%}
.lesson-tools details[open]{flex-basis:100%}
.responsive-instructor .lesson-tools details{padding:0;margin:0;border:none;background:none}
.lesson-tools summary{min-height:var(--control-target);padding-block:10px;cursor:pointer;color:var(--link);font-weight:600}
.lesson-tools .lesson-examples{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,6.5rem),1fr));gap:6px;margin:0}
.lesson-examples>div{background:var(--soft);border-radius:var(--radius-md);padding:10px;font-size:.9rem}
.lesson-examples dd{margin:4px 0 0;font-weight:650}
.lesson-examples code{font-size:1rem}
.responsive-instructor .tariff-workshop{margin:-4px 0 20px;padding:12px 16px}
.tariff-workshop summary{font-weight:650;color:var(--link);cursor:pointer}
.tariff-fields{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,9rem),1fr));gap:12px}
.tariff-fields label,.tariff-fields input{width:100%;min-width:0;margin:0}
.tariff-fields input{margin-top:6px;font-variant-numeric:tabular-nums}
#tariff-preview{margin:10px 0 16px;padding:12px 14px;border-left:3px solid var(--link);line-height:1.8;font-weight:600;word-break:keep-all}
.tariff-workshop [data-creation-message]:empty{display:none}
@media(max-width:560px){
 .responsive-instructor .assignment-start{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
 .assignment-start a.button{padding-inline:4px;justify-content:center;text-align:center;word-break:keep-all;white-space:normal}
 .lesson-starts article{padding:14px}
 .lesson-tools form,.lesson-tools button{width:100%}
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
.assignment-catalog .catalog-creation{display:flex;flex-wrap:wrap;align-items:center;gap:8px}
@media(max-width:760px){
 .assignment-catalog .catalog-heading .ui-tabs,.assignment-catalog .catalog-creation{width:100%}
 .assignment-catalog .catalog-heading .ui-tabs a{flex:1;justify-content:center}
 .assignment-catalog .catalog-creation{display:grid;grid-template-columns:repeat(2,minmax(0,1fr))}
 .responsive-instructor .assignment-catalog .catalog-creation .ui-action{padding:8px;text-align:center;word-break:keep-all}
 .assignment-catalog .catalog-creation>:last-child:nth-child(odd){grid-column:1/-1}
}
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
.responsive-instructor .assignment-catalog [data-catalog-filters]{display:none}
.assignment-catalog .catalog-batch{display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:4px 12px;padding-inline:10px}
.assignment-catalog .catalog-batch .catalog-result-summary{justify-content:flex-start}
.assignment-catalog .assignment-selection-tools{display:flex;align-items:center;flex-wrap:wrap;gap:4px 12px}
.assignment-catalog .assignment-selection-tools label{display:inline-flex;align-items:center;gap:6px;min-height:44px;margin:0;font-weight:500}
.assignment-catalog [data-assignment-selection-status]{font-variant-numeric:tabular-nums}
.assignment-catalog .assignment-bulk-panel{margin:0 0 8px;padding:8px 12px;border:1px solid var(--border);border-radius:6px;background:var(--surface)}
.assignment-catalog .assignment-bulk-panel[data-enhanced=true]{margin:0;padding:0;border:0;background:transparent}
.assignment-catalog .catalog-batch:has([data-enhanced=true]:not([hidden])){background:var(--soft);box-shadow:inset 3px 0 var(--accent)}
.assignment-catalog .assignment-bulk-panel:not([data-enhanced]){width:100%}
.assignment-catalog .assignment-bulk-panel[data-enhanced=true] p{position:absolute;width:1px;height:1px;overflow:hidden;clip-path:inset(50%);white-space:nowrap;margin:0}
.assignment-catalog .assignment-bulk-panel[data-enhanced=true] button{padding:7px 12px;font-size:13px;white-space:nowrap}
.assignment-catalog .assignment-bulk-panel[data-enhanced=true] button:disabled{background:var(--surface-raised);color:var(--muted);border-color:var(--border);cursor:not-allowed}
.assignment-catalog .assignment-bulk-panel[data-enhanced=true] .assignment-delete-action:disabled{display:flex;flex-direction:column;align-items:center;justify-content:center;padding-block:2px;line-height:1.35}
.assignment-catalog .assignment-bulk-panel .assignment-delete-action:disabled::after{content:"보관 후 가능";font-size:11px;font-weight:500}
@media(min-height:550px){
 .assignment-catalog .catalog-batch:has([data-enhanced=true]:not([hidden])){position:sticky;top:0;z-index:2}
 .assignment-catalog .result-table :is(a,input){scroll-margin-top:120px}
}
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
.assignment-catalog .catalog-submission-method{display:flex;flex-wrap:wrap;align-items:center;gap:2px 10px;min-height:44px;padding-block:4px;font-size:14px;line-height:1.5;text-decoration:none}
.assignment-catalog .catalog-submission-method strong{color:var(--text);font-weight:600;overflow-wrap:anywhere}
.assignment-catalog .catalog-submission-method span{color:var(--link);text-decoration:underline;text-underline-offset:3px}
.assignment-catalog .catalog-item{display:grid;align-items:start;grid-template-columns:minmax(0,1fr)}
.assignment-catalog [data-assignment-bulk] .catalog-item{grid-template-columns:44px minmax(0,1fr);margin-left:-8px}
.assignment-catalog [data-assignment-bulk] .catalog-name{grid-column:2}
.assignment-catalog .assignment-selection{display:grid;place-items:center;min-height:44px;margin:0;cursor:pointer}
.assignment-catalog .assignment-selection input{margin:0;cursor:pointer}
.assignment-catalog .catalog-title{display:flex;align-items:center;line-height:1.45;min-height:44px;padding:8px 0;font-size:15px;word-break:keep-all}
.assignment-catalog .catalog-origin,.assignment-catalog .catalog-links{display:flex;flex-wrap:wrap;align-items:center;gap:0 14px;font-size:13px;color:var(--muted);font-weight:400;line-height:1.5}
.assignment-catalog .catalog-origin a,.assignment-catalog .catalog-links a{display:inline-flex;align-items:center;min-height:44px;font-weight:600;white-space:nowrap;color:var(--link);text-decoration:none}
.assignment-catalog :is(.catalog-origin,.catalog-links) a:hover{text-decoration:underline}
.assignment-catalog .catalog-identity{font-weight:400;font-size:13px;overflow-wrap:anywhere}
.assignment-catalog .result-table td .meta{display:block;font-size:13px}
.assignment-catalog .catalog-counts,.assignment-catalog time{font-variant-numeric:tabular-nums;word-break:keep-all;text-wrap:balance}
.assignment-catalog .result-table tbody tr:has([data-assignment-select]:checked){background:var(--soft);box-shadow:inset 3px 0 var(--accent)}
@media(min-width:1101px){
 .assignment-catalog .result-table thead th:first-child{width:34%}
 .assignment-catalog .result-table thead th:nth-child(2){width:22%}
 .assignment-catalog .result-table thead th:nth-child(3){width:18%}
 .responsive-instructor .assignment-catalog .result-table tbody th{padding-block:4px}
 .responsive-instructor .assignment-catalog .result-table tbody td{padding-block:14px 4px}
 .assignment-catalog .result-table td .meta{margin-top:3px}
}
@media(max-width:1100px){
 .responsive-instructor .assignment-catalog .results-region{border:0;padding:0;background:none}
 .responsive-instructor .assignment-catalog .result-table tbody th{display:block;padding:0}
 .assignment-catalog .result-table tbody th .cell-label{display:none}
 .responsive-instructor .assignment-catalog .result-table tbody td{grid-template-columns:5.5rem minmax(0,1fr);padding:8px 0}
 .assignment-catalog .result-table .cell-label{font-size:13px}
 .assignment-catalog .result-table tbody tr{padding:6px 14px}
}
@media(max-width:740px){
 .responsive-instructor .assignment-catalog [data-catalog-filters]{display:flex;align-items:center;justify-content:space-between;width:100%;padding-inline:12px;margin:0 0 4px}
 .assignment-catalog [data-catalog-filters]::after{content:"";border-right:2px solid;border-bottom:2px solid;width:7px;height:7px;margin-inline-end:4px;transform:rotate(45deg)}
 .assignment-catalog [data-catalog-filters][aria-expanded=true]::after{transform:rotate(225deg)}
 .responsive-instructor .assignment-catalog [data-catalog-filters]:not([hidden])[aria-expanded=false]+.catalog-tools{display:none}
 .assignment-catalog .catalog-batch{padding-inline:6px;gap:0}
 .assignment-catalog .catalog-batch .catalog-result-summary{justify-content:space-between;gap:0 6px}
 .assignment-catalog .catalog-batch:has([data-enhanced=true]:not([hidden])){padding-bottom:6px}
 .assignment-catalog .assignment-selection-tools{gap:4px}
 .assignment-catalog .assignment-selection-tools [data-assignment-selection-status]{min-width:70px;text-align:right}
 .assignment-catalog .assignment-bulk-panel[data-enhanced=true],.assignment-catalog .catalog-batch .catalog-result-summary{width:100%}
 .assignment-catalog .catalog-batch .assignment-bulk-toolbar{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:4px}
 .assignment-catalog .assignment-bulk-panel[data-enhanced=true] button{width:100%;padding:6px 2px}
}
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
