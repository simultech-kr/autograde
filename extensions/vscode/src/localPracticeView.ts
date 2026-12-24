import { randomUUID } from "node:crypto";
import * as vscode from "vscode";
import { sameLearningScope, type LearningCheckpointScope } from "./learningCheckpoint";
import { runLocalPractice, MAX_LOCAL_PRACTICE_STDIN_BYTES, type LocalPracticeResult } from "./localPractice";
import { capturePracticeWorkspace, practiceDocumentPath } from "./localPracticeWorkspace";
import { comparePracticeOutput } from "./practiceExamples";
import type { PracticeExample } from "./types";

import { runNativePractice, type NativeTaskRunner } from "./nativePractice";
import { executeNativeTask } from "./nativePracticeTask";

export const LOCAL_PRACTICE_COMMAND = "autograde.localPractice";
export interface PracticeScope extends LearningCheckpointScope {
  readonly environmentPackage?: string;
  readonly practiceExamples?: readonly PracticeExample[];
}

function examplesFor(scope: PracticeScope | undefined): readonly PracticeExample[] | undefined {
  return scope?.environmentPackage === "python-3.12" ? scope.practiceExamples : undefined;
}

const labels: Record<LocalPracticeResult["status"], string> = {
  completed: "실행 완료", runtime_error: "실행 오류", timeout: "실행 시간 초과 · 반복문의 종료 조건과 입력 크기를 확인하세요.",
  output_limit: "출력 한도 도달 · 반복 출력과 디버깅용 print를 줄여 보세요.",
  cancelled: "실행 취소", unavailable: "Python 3.12 준비 필요",
};
const prompt = "표준입력이 필요한 과제라면 먼저 값을 입력하고 실행하세요.";
const chooseEntry = "실행할 Python 파일을 선택하세요.";
const inputTooLarge = "표준입력은 UTF-8 기준 64 KiB까지 가능합니다. 입력을 줄여 주세요.";
const inputHasNul = "표준입력에 사용할 수 없는 문자(NUL)가 있습니다. 해당 문자를 지워 주세요.";
const edited = "입력이 변경되었습니다. 실행 버튼을 눌러 결과를 확인하세요.";
function executionMessage(result: LocalPracticeResult): string {
  if (result.status === "runtime_error") {
    if (/^EOFError:/m.test(result.stderr)) return "입력이 부족합니다. input()을 호출하는 횟수에 맞춰 표준입력에 한 줄씩 적고 다시 실행하세요.";
    if (/^ValueError: invalid literal for int\(/m.test(result.stderr)) return "정수 형식을 확인하세요. 표준입력에 안내 문구나 단위를 제외한 정수를 입력해 보세요.";
    if (/^ModuleNotFoundError:/m.test(result.stderr)) return "모듈을 찾지 못했습니다. 파일명과 import 구문을 확인하세요. 외부 패키지는 내장 Python에서 지원하지 않습니다.";
    if (/^(SyntaxError|IndentationError|TabError):/m.test(result.stderr)) return "문법 오류입니다. 표준오류에 표시된 줄과 바로 윗줄의 들여쓰기, 괄호, 따옴표를 확인하세요.";
  }
  return labels[result.status];
}
const escape = (value: string) => value.replace(/[<>&"']/g, c => ({"<":"&lt;",">":"&gt;","&":"&amp;",'"':"&quot;","'":"&#39;"}[c]!));

/** A session-scoped local panel. It has no client, checkpoint or submission API. */
export class LocalPracticeView implements vscode.Disposable {
  private panel?: vscode.WebviewPanel;
  private scope?: PracticeScope;
  private flight?: AbortController;
  private nonce = "";
  private entries: readonly string[] = [];
  private selected = "";
  private nativeEntries: readonly string[] = [];
  private nativeSelected = "";
  private stdin = "";
  private exampleIndex?: number;
  private result?: LocalPracticeResult;
  private status = "";
  constructor(private readonly options: {
    currentScope(): PracticeScope | undefined;
    validateRoot(rootPath: string): Promise<void>;
    run?: typeof runLocalPractice;
    executeNativeTask?: NativeTaskRunner;
  }) {}

  private current(): PracticeScope | undefined { return vscode.workspace.isTrusted ? this.options.currentScope() : undefined; }
  private matches(scope: PracticeScope): boolean {
    const current = this.current();
    if (!sameLearningScope(scope, current) || scope.environmentPackage !== current?.environmentPackage) return false;
    const previous = examplesFor(scope), next = examplesFor(current);
    return previous === next || Boolean(previous && next && previous.length === next.length && previous.every((item, index) =>
      item.title === next[index]?.title && item.input === next[index]?.input && item.output === next[index]?.output));
  }
  reconcile(): void { if (this.scope && !this.matches(this.scope)) this.dispose(); }
  async show(resource?: vscode.Uri): Promise<void> {
    this.reconcile();
    const scope = this.current();
    if (!scope) throw new Error("이 컴퓨터 또는 WSL에서 현재 수령 코드에 연결된 과제 폴더를 신뢰한 뒤 실행하세요.");
    const active = practiceDocumentPath(scope, resource ?? vscode.window.activeTextEditor?.document.uri);
    if (resource && !active) throw new Error("현재 과제 폴더의 소스 파일을 선택하세요.");
    if (!this.panel) {
      this.scope = scope;
      const panel = vscode.window.createWebviewPanel("autograde.localPractice", "로컬 연습 실행", vscode.ViewColumn.One,
        {enableScripts: true, enableCommandUris: false, localResourceRoots: [], retainContextWhenHidden: false});
      this.panel = panel;
      panel.onDidDispose(() => { if (this.panel === panel) { this.panel = undefined; this.dispose(); } });
      panel.onDidChangeViewState(() => {
        if (this.panel !== panel) return;
        this.reconcile();
        if (this.panel !== panel) return;
        if (!panel.visible) { this.nonce = ""; panel.webview.html = ""; }
        else if (!this.nonce) this.render();
      });
      panel.webview.onDidReceiveMessage(value => { if (this.panel === panel) return this.handle(value); });
    } else this.panel.reveal();
    await this.execute(scope, active);
  }

  private async handle(value: unknown): Promise<void> {
    if (!this.panel?.visible || !this.scope || !this.nonce || !value || typeof value !== "object") return;
    const data = value as Record<string, unknown>;
    if (!this.matches(this.scope)) { this.reconcile(); return; }
    if (data.nonce !== this.nonce) return;
    if (data.action === "cancel" && Object.keys(data).length === 2) { this.flight?.abort(); return; }
    if (data.action === "invalidate" && Object.keys(data).length === 2 && !this.flight) {
      this.exampleIndex = undefined; this.result = undefined; this.status = prompt; this.stdin = "";
      return;
    }
    if (data.action === "runNative" && Object.keys(data).length === 3 && !this.flight &&
        typeof data.entry === "string" && this.nativeEntries.includes(data.entry)) {
      await this.execute(this.scope, data.entry, "native");
      return;
    }
    const hasExample = Object.hasOwn(data, "example");
    if ((data.action !== "run" && data.action !== "draft") || Object.keys(data).length !== (hasExample ? 5 : 4) || this.flight ||
      typeof data.entry !== "string" || !this.entries.length || typeof data.stdin !== "string" ||
      (data.entry !== "" && !this.entries.includes(data.entry))) return;
    let exampleIndex: number | undefined;
    if (hasExample) {
      const index = data.example;
      if (typeof index !== "number" || !Number.isInteger(index) || index < 0 ||
          examplesFor(this.scope)?.[index]?.input !== data.stdin) return;
      exampleIndex = index;
    }
    const problem = data.stdin.includes("\0") ? inputHasNul :
      Buffer.byteLength(data.stdin) > MAX_LOCAL_PRACTICE_STDIN_BYTES ? inputTooLarge : undefined;
    if (problem || (!data.entry && data.action === "run")) {
      if (data.action === "run") { this.status = problem ?? chooseEntry; this.result = undefined; this.render(); }
      return;
    }
    // Keep drafts only in this assignment/session. Webview state is persisted by VS Code.
    this.selected = data.entry;
    this.stdin = data.stdin;
    this.exampleIndex = exampleIndex;
    if (data.action === "draft") {
      this.result = undefined;
      this.status = this.selected ? edited : chooseEntry;
      return;
    }
    await this.execute(this.scope, data.entry, "python");
  }

  private async execute(scope: PracticeScope, preferred?: string, action: "prepare" | "python" | "native" = "prepare"): Promise<void> {
    if (this.flight) return;
    const flight = new AbortController(); this.flight = flight;
    const guard = () => { if (this.flight !== flight || flight.signal.aborted || !this.matches(scope)) throw new Error("실행을 중단했습니다."); };
    this.result = undefined; this.status = "현재 과제의 소스 확인 중"; this.render();
    try {
      guard();
      await this.options.validateRoot(scope.rootPath);
      const {files, nativeSources} = await capturePracticeWorkspace(scope, vscode.workspace.textDocuments, guard);
      guard();
      if (scope.environmentPackage && scope.environmentPackage !== "python-3.12") {
        throw new Error("이 IDE는 과제에 지정된 로컬 실행환경을 지원하지 않습니다.");
      }
      this.entries = files.map(file => file.path);
      this.nativeEntries = scope.environmentPackage ? [] : nativeSources.sort();
      const preferredNative = preferred !== undefined && this.nativeEntries.includes(preferred);
      this.nativeSelected = preferredNative ? preferred : this.nativeEntries.includes(this.nativeSelected) ? this.nativeSelected
        : this.nativeEntries.find(name => /(^|\/)main\.(c|cc|cpp|cxx)$/.test(name)) ?? this.nativeEntries[0] ?? "";
      if (action === "native") {
        if (!preferredNative) throw new Error("선택한 C/C++ 파일이 변경되었습니다. 다시 선택하세요.");
        const unsaved = vscode.workspace.textDocuments.some(doc => {
          if (!doc.isDirty) return false;
          const name = practiceDocumentPath(scope, doc.uri);
          return name === preferred || (name !== undefined && /\.(h|hh|hpp|hxx|inl|inc)$/i.test(name));
        });
        if (unsaved) throw new Error("변경한 C/C++ 소스와 헤더를 저장한 뒤 다시 실행하세요.");
        this.status = "IDE 터미널에서 C/C++ 컴파일 및 실행 중"; this.render();
        this.status = await runNativePractice(scope.rootPath, preferred, flight.signal, guard,
          this.options.executeNativeTask ?? executeNativeTask);
        return;
      }
      if (action === "python" && (!preferred || !this.entries.includes(preferred))) {
        this.selected = "";
        throw new Error("선택한 Python 파일이 사라졌습니다. 실행할 파일을 다시 선택하세요.");
      }
      if (this.nativeEntries.length && (!this.entries.length || preferredNative)) {
        this.status = "실행할 C/C++ 파일을 선택하고 터미널에서 컴파일·실행을 누르세요.";
        return;
      }
      if (!files.length) throw new Error("과제 폴더에 실행할 .py 파일을 만든 뒤 다시 실행하세요.");
      const mainEntries = this.entries.filter(name => /(^|\/)(main|__main__)\.py$/.test(name));
      const chosen = preferred && this.entries.includes(preferred) ? preferred : this.entries.includes(this.selected) ? this.selected
        : this.entries.includes("main.py") ? "main.py" : mainEntries.length === 1 ? mainEntries[0] : files.length === 1 ? files[0]!.path : undefined;
      if (!chosen) { this.selected = ""; this.status = chooseEntry; return; }
      this.selected = chosen;
      if (action === "prepare") {
        this.status = examplesFor(scope)?.length ? "공개 예제를 선택하거나 직접 입력하고 실행하세요." : prompt;
        return;
      }
      this.status = "이 컴퓨터에서 Python 3.12 실행 중"; this.render();
      const result = await (this.options.run ?? runLocalPractice)({entrypoint: chosen, files, stdin: this.stdin}, flight.signal);
      if (this.matches(scope) && this.flight === flight) { this.result = result; this.status = executionMessage(result); }
    } catch (error) {
      if (this.flight === flight && this.matches(scope)) this.status = flight.signal.aborted ? "실행 취소"
        : error instanceof Error && /[가-힣]/.test(error.message) ? error.message : "과제 소스를 읽지 못했습니다. UTF-8 파일과 폴더 연결 상태를 확인하세요.";
    } finally {
      if (this.flight === flight) { this.flight = undefined; this.reconcile(); this.render(); }
    }
  }
  private render(): void {
    if (!this.panel?.visible) return;
    const nonce = this.nonce = randomUUID();
    const result = this.result;
    const busy = Boolean(this.flight);
    const examples = examplesFor(this.scope);
    const example = this.exampleIndex === undefined ? undefined : examples?.[this.exampleIndex];
    const comparison = example && result?.status === "completed" && result.exitCode === 0
      ? result.invalidOutputEncoding
        ? { match: false, feedback: "출력에 UTF-8로 읽을 수 없는 바이트가 있습니다. print()로 문자열을 출력하세요." }
        : comparePracticeOutput(result.stdout, example.output)
      : undefined;
    this.panel.webview.html = `<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${nonce}'; script-src 'nonce-${nonce}'; base-uri 'none'; form-action 'none'">
<style nonce="${nonce}">
body{font:var(--vscode-font-size)/1.55 var(--vscode-font-family);color:var(--vscode-foreground);max-width:720px;margin:20px auto;padding:0 16px;overflow-wrap:anywhere}
h1{font-size:1.4em;margin:0}h2{font-size:1.1em}p{margin:6px 0}label{display:block;margin:14px 0 4px;font-weight:600}
select,textarea,button{font:inherit;padding:8px;color:var(--vscode-input-foreground);background:var(--vscode-input-background);border:1px solid var(--vscode-input-border,var(--vscode-contrastBorder,transparent))}
textarea,select{width:100%;box-sizing:border-box}textarea,pre{font-family:var(--vscode-editor-font-family,monospace)}textarea{resize:vertical;min-height:64px}
button{max-width:100%;color:var(--vscode-button-foreground);background:var(--vscode-button-background);cursor:pointer}
button:hover:not(:disabled){background:var(--vscode-button-hoverBackground)}button:disabled{opacity:.55;cursor:default}
:focus-visible{outline:2px solid var(--vscode-focusBorder);outline-offset:2px}
.actions{display:flex;align-items:center;gap:8px;flex-wrap:wrap;margin:6px 0 12px}
.hint,#bytes{color:var(--vscode-descriptionForeground)}#problem{color:var(--vscode-errorForeground)}#status{margin-top:14px;font-weight:600}
pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:45vh;overflow:auto;background:var(--vscode-textCodeBlock-background);padding:12px}
#expected-output{margin:4px 0;white-space:break-spaces}
#expected-output:empty::before{content:"출력 없음";color:var(--vscode-descriptionForeground)}
#comparison{padding:8px 12px;border-left:3px solid var(--vscode-editorWarning-foreground,currentColor);background:var(--vscode-textBlockQuote-background)}
#comparison[data-match="true"]{border-color:var(--vscode-testing-iconPassed,currentColor)}
select{max-width:100%;text-overflow:ellipsis}#expected h2{margin:8px 0 0}
</style></head>
<body><h1>로컬 연습 실행</h1><p class="hint">연습 결과는 점수에 반영되지 않습니다. 채점은 학습 홈에서 공식 제출을 선택하세요.</p>
<p id="status" role="status" aria-live="polite">${escape(this.status)}</p>
${this.entries.length ? `<label for="entry">실행할 Python 파일</label><select id="entry"${busy ? " disabled" : ""}>${this.selected ? "" : '<option value="">파일 선택</option>'}${this.entries.map(entry => `<option${entry === this.selected ? " selected" : ""}>${escape(entry)}</option>`).join("")}</select>
${examples?.length ? `<label for="practice-example">연습 예제</label>
<select id="practice-example" aria-describedby="inputHelp"${busy ? " disabled" : ""}>
<option value="">직접 입력</option>${examples.map((item, index) =>
  `<option value="${index}" data-input="${escape(item.input)}" data-output="${escape(item.output)}"${index === this.exampleIndex ? " selected" : ""}>공개 예제 ${index + 1}${item.title ? " · " + escape(item.title) : ""}</option>`).join("")}</select>` : ""}
<label for="stdin">표준입력</label>
<p id="inputHelp" class="hint">${examples?.length ? "예제를 선택하고 실행하면 예상 출력과 비교합니다. 입력을 수정하면 직접 입력으로 전환됩니다." : "과제에 나온 입력 예시를 한 번에 하나씩 넣으세요. 입력이 없으면 비워 두세요."}</p>
<textarea id="stdin" rows="3" spellcheck="false" autocomplete="off" aria-describedby="inputHelp bytes problem"${busy ? " disabled" : ""}>
${escape(this.stdin)}</textarea>
<p id="problem" role="alert" hidden></p>
${examples?.length ? `<div id="expected"${example ? "" : " hidden"}><h2>예상 출력</h2><pre id="expected-output">
${escape(example?.output ?? "")}</pre></div>` : ""}
<div class="actions"><button id="run"${busy || !this.selected ? " disabled" : ""}>${result ? "이 컴퓨터에서 다시 실행" : "이 컴퓨터에서 실행"}</button><span id="bytes"></span></div>
<p class="hint">내장 Python 3.12에서는 수정 중인 코드와 과제 폴더의 .py 모듈로 연습합니다. 웹에서 만든 표준 입출력 과제는 과제 폴더 최상위의 <code>main.py</code> 한 파일만 채점합니다.</p>` : ""}
${this.nativeEntries.length ? `<label for="nativeEntry">실행할 C/C++ 파일</label><select id="nativeEntry"${busy ? " disabled" : ""}>${this.nativeEntries.map(entry => `<option${entry === this.nativeSelected ? " selected" : ""}>${escape(entry)}</option>`).join("")}</select>
<p>선택한 소스 한 파일과 헤더의 저장된 내용으로 빌드합니다. 프로그램은 현재 사용자 계정 권한으로 실행되며 터미널에서 입력과 출력을 확인할 수 있습니다.</p>
<button id="runNative"${busy ? " disabled" : ""}>터미널에서 컴파일·실행</button>` : ""}
${busy ? '<button id="cancel">실행 취소</button>' : ""}
${result ? `<section id="result">${comparison ? `<p id="comparison" data-match="${comparison.match}" role="status"><strong>${comparison.match ? "예제 일치" : "예제 불일치"}</strong> · ${escape(comparison.feedback)}</p>` : ""}<h2>표준출력</h2><pre>${result.stdout.startsWith("\n") ? "\n" : ""}${escape(result.stdout || "출력 없음")}</pre><h2>표준오류</h2><pre>${escape(result.stderr || "오류 없음")}</pre>${result.exitCode === null ? "" : `<p>종료 코드 ${result.exitCode}</p>`}</section>` : ""}
<script nonce="${nonce}">const api=acquireVsCodeApi(),nonce=${JSON.stringify(nonce)},byId=id=>document.getElementById(id);
byId("cancel")?.addEventListener("click",()=>api.postMessage({action:"cancel",nonce}));
byId("runNative")?.addEventListener("click",()=>api.postMessage({action:"runNative",nonce,entry:byId("nativeEntry").value}));
const run=byId("run"),entry=byId("entry"),stdin=byId("stdin");
if (run) {
  const example=byId("practice-example");
  const encoder=new TextEncoder(),limit=${MAX_LOCAL_PRACTICE_STDIN_BYTES};
  function validate(){
    const bytes=encoder.encode(stdin.value).length;
    const problem=stdin.value.includes("\\0")?${JSON.stringify(inputHasNul)}:bytes>limit?${JSON.stringify(inputTooLarge)}:"";
    byId("problem").textContent=problem;
    byId("problem").hidden=!problem;
    stdin.setAttribute("aria-invalid",problem?"true":"false");
    byId("bytes").textContent=bytes.toLocaleString()+" / "+limit.toLocaleString()+" B";
    run.disabled=stdin.disabled||!entry.value||Boolean(problem);
    return !problem;
  }
  function send(action){
    const message={action,nonce,entry:entry.value,stdin:stdin.value};
    if (example?.value) message.example=Number(example.value);
    api.postMessage(message);
  }
  function change(){
    if (stdin.disabled) return;
    if (byId("result")) byId("result").hidden=true;
    byId("comparison")?.remove();
    byId("status").textContent=entry.value?${JSON.stringify(edited)}:${JSON.stringify(chooseEntry)};
    if (validate()) send("draft");
    else if (example) api.postMessage({action:"invalidate",nonce});
  }
  function displayExample(){
    const data=example.value?example.selectedOptions[0].dataset:undefined;
    byId("expected").hidden=!data;
    byId("expected-output").textContent=data?.output??"";
    if (data) stdin.value=data.input;
    change();
  }
  validate();
  example?.addEventListener("change",displayExample);
  entry.addEventListener("change",change);
  stdin.addEventListener("input",()=>{
    if (example?.value) {example.value="";displayExample();}
    else change();
  });
  run.addEventListener("click",()=>{
    if (validate() && !run.disabled) send("run");
  });
}
</script></body></html>`;
  }
  dispose(): void {
    this.flight?.abort(); this.flight = undefined;
    const panel = this.panel; this.panel = undefined; this.scope = undefined;
    this.nonce = ""; this.selected = ""; this.entries = []; this.nativeEntries = []; this.nativeSelected = ""; this.stdin = ""; this.exampleIndex = undefined; this.result = undefined; this.status = ""; panel?.dispose();
  }
}
