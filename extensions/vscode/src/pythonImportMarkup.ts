interface Preview {
  nonce: string;
  title: string;
  course?: string;
  filename: string;
  before: string;
  after: string;
}

function escape(value: string): string {
  return value.replace(/[&<>"']/g, c => ({"&":"&amp;", "<":"&lt;", ">":"&gt;", '"':"&quot;", "'":"&#39;"}[c]!));
}

const lessonNames = new Set([
  "booking", "longest_run", "visits", "winner", "normalize", "missing_numbers",
  "rank_teams", "panel_totals", "edit", "summary", "rental_fee",
]);

// A local hint, not proof of assignment identity. Like the browser console, only
// compare unambiguous top-level lesson functions, ignoring quoted code and comments.
function lessonFunction(code: string): string | undefined {
  let quote = "", name: string | undefined;
  for (const line of code.split("\n")) {
    if (!quote) {
      const candidate = /^def[ \t]+([a-z_]+)[ \t]*\(/.exec(line)?.[1];
      if (candidate && lessonNames.has(candidate)) {
        if (name && name !== candidate) return undefined;
        name = candidate;
      }
    }
    for (let i = 0; i < line.length; i++) {
      const c = line[i];
      if (quote) {
        if (c === "\\") i++;
        else if (line.startsWith(quote, i)) { i += quote.length - 1; quote = ""; }
      } else if (c === "#") break;
      else if (c === '"' || c === "'") {
        quote = line.startsWith(c.repeat(3), i) ? c.repeat(3) : c;
        i += quote.length - 1;
      }
    }
  }
  return quote ? undefined : name;
}

// A linear prefix/suffix scan bounds work for large files, including long lines.
function comparison(before: string, after: string): string {
  const a = before.split("\n"), b = after.split("\n");
  const limit = Math.min(a.length, b.length);
  let start = 0, end = 0;
  while (start < limit && a[start] === b[start]) start++;
  while (end < limit - start && a[a.length - end - 1] === b[b.length - end - 1]) end++;
  function code(lines: string[], label: string): string {
    const section = (from: number, to: number) => escape(lines.slice(from, to).join("\n"));
    const stop = lines.length - end;
    const first = start ? section(0, start) + (start < lines.length ? "\n" : "") : "";
    const middle = stop > start ? `<mark>${section(start, stop)}</mark>` : "";
    const last = end ? (stop > start ? "\n" : "") + section(stop, lines.length) : "";
    return `<section><h2>${label}</h2><pre tabindex="0" aria-label="${label}"><code>${first}${middle}${last}</code></pre></section>`;
  }
  return `<p class="difference">${start + 1}행부터 다릅니다. 강조된 범위와 전체 코드를 확인하세요.</p>
<div class="compare">${code(a,"현재 main.py")}${code(b,"가져올 코드")}</div>`;
}

export function pythonImportHtml(data: Preview): string {
  const nonce = escape(data.nonce);
  const original = lessonFunction(data.before), incoming = lessonFunction(data.after);
  const warning = original && incoming && original !== incoming
    ? `<aside id="lesson-warning" role="note">
<strong>다른 과제의 답안인지 확인하세요.</strong>
기존 함수는 <code>${escape(original)}</code>이고 선택한 파일의 함수는 <code>${escape(incoming)}</code>입니다.</aside>`
    : "";
  const choose = '<button id="choose">다른 파일 선택</button>';
  return `<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${nonce}'; script-src 'nonce-${nonce}'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<style nonce="${nonce}">
*{box-sizing:border-box}
body{max-width:1160px;margin:auto;padding:20px;line-height:1.55;overflow-wrap:anywhere;word-break:keep-all}
h1{font-size:1.45em;margin:.35em 0}h2{font-weight:600;font-size:1em;margin:0 0 .4em}
p{margin:.6em 0}.meta,.difference{color:var(--vscode-descriptionForeground)}
#lesson-warning{margin:12px 0;padding:10px 14px;border-left:4px solid var(--vscode-editorWarning-foreground,currentColor);
 background:var(--vscode-inputValidation-warningBackground);color:var(--vscode-inputValidation-warningForeground,inherit)}
#lesson-warning strong{display:block}
.compare{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px;margin:16px 0}
pre{white-space:pre;tab-size:4;margin:0;padding:12px;overflow:auto;min-height:9em;max-height:47vh;
 background:var(--vscode-textCodeBlock-background);border:1px solid var(--vscode-widget-border,var(--vscode-contrastBorder,transparent));border-radius:4px}
code{font-family:var(--vscode-editor-font-family);font-size:var(--vscode-editor-font-size);unicode-bidi:plaintext}
mark{color:inherit;background:var(--vscode-diffEditor-removedTextBackground);text-decoration:underline dotted}
section+section mark{background:var(--vscode-diffEditor-insertedTextBackground)}
footer{display:flex;flex-wrap:wrap;gap:8px;padding-top:10px}
button{background:var(--vscode-button-secondaryBackground);color:var(--vscode-button-secondaryForeground);
 font:inherit;cursor:pointer;padding:7px 14px;min-height:36px;border-radius:3px;border:1px solid var(--vscode-button-border,transparent)}
button:hover{background:var(--vscode-button-secondaryHoverBackground)}
footer button:first-child{background:var(--vscode-button-background);color:var(--vscode-button-foreground)}
footer button:first-child:hover{background:var(--vscode-button-hoverBackground)}
:focus-visible{outline:2px solid var(--vscode-focusBorder);outline-offset:2px}
@media(max-width:740px){body{padding:14px}.compare{grid-template-columns:minmax(0,1fr)}pre{max-height:29vh;min-height:6em}}
</style></head><body>
<main>
<p class="meta">${data.course ? escape(data.course) + " · " : ""}Python 과제</p>
<h1>${escape(data.title)}</h1><p><bdi>${escape(data.filename)}</bdi>의 코드로 현재 과제의 <strong>main.py 전체</strong>를 바꿉니다.</p>
${warning}
${comparison(data.before, data.after)}
<p>선택한 원본 파일은 그대로 남습니다. 적용 후 편집기에서 실행 취소로 되돌릴 수 있습니다.</p>
<p>IDE 설정에 따라 자동 저장되거나 서버에 백업될 수 있습니다. 실행과 공식 제출은 별도입니다.</p>
<footer>${warning
    ? choose + '<button id="apply" aria-describedby="lesson-warning">현재 과제에 적용</button>'
    : '<button id="apply">main.py에 적용</button>' + choose}<button id="cancel">취소</button></footer>
</main>
<script nonce="${nonce}">
const api=acquireVsCodeApi();
document.querySelectorAll("button").forEach(button=>button.addEventListener("click",()=>{
  api.postMessage({action:button.id,nonce:"${nonce}"});
}));
</script></body></html>`;
}
