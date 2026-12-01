import { randomUUID } from "node:crypto";
import * as vscode from "vscode";
import { sameLearningScope, type LearningCheckpointScope } from "./learningCheckpoint";
import { runLocalPractice, MAX_LOCAL_PRACTICE_STDIN_BYTES, type LocalPracticeResult } from "./localPractice";
import { capturePracticeWorkspace, practiceDocumentPath } from "./localPracticeWorkspace";

import { runNativePractice, type NativeTaskRunner } from "./nativePractice";
import { executeNativeTask } from "./nativePracticeTask";

export const LOCAL_PRACTICE_COMMAND = "autograde.localPractice";
export interface PracticeScope extends LearningCheckpointScope { readonly environmentPackage?: string }

const labels: Record<LocalPracticeResult["status"], string> = {
  completed: "실행 완료", runtime_error: "실행 오류", timeout: "실행 시간 초과", output_limit: "출력 한도 도달",
  cancelled: "실행 취소", unavailable: "Python 3.12 준비 필요",
};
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
    return sameLearningScope(scope, current) && scope.environmentPackage === current?.environmentPackage;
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
      panel.webview.onDidReceiveMessage(value => this.handle(value));
    } else this.panel.reveal();
    await this.execute(scope, active);
  }

  private async handle(value: unknown): Promise<void> {
    if (!this.panel || !this.scope || !value || typeof value !== "object") return;
    const data = value as Record<string, unknown>;
    if (!this.matches(this.scope)) { this.reconcile(); return; }
    if (data.nonce !== this.nonce) return;
    if (data.action === "cancel" && Object.keys(data).length === 2) { this.flight?.abort(); return; }
    if (data.action === "runNative" && Object.keys(data).length === 3 && !this.flight &&
        typeof data.entry === "string" && this.nativeEntries.includes(data.entry)) {
      await this.execute(this.scope, data.entry, true);
      return;
    }
    if (data.action !== "run" || Object.keys(data).length !== 4 || this.flight ||
      typeof data.entry !== "string" || !this.entries.includes(data.entry) || typeof data.stdin !== "string" ||
      Buffer.byteLength(data.stdin) > MAX_LOCAL_PRACTICE_STDIN_BYTES || data.stdin.includes("\0")) return;
    this.stdin = data.stdin;
    await this.execute(this.scope, data.entry);
  }

  private async execute(scope: PracticeScope, preferred?: string, nativeRun = false): Promise<void> {
    if (this.flight) return;
    const flight = new AbortController(); this.flight = flight;
    const guard = () => { if (this.flight !== flight || flight.signal.aborted || !this.matches(scope)) throw new Error("실행을 중단했습니다."); };
    this.result = undefined; this.status = "현재 과제의 소스 확인 중"; this.render();
    try {
      guard();
      await this.options.validateRoot(scope.rootPath);
      const {files, nativeSources} = await capturePracticeWorkspace(scope, vscode.workspace.textDocuments, guard);
      guard();
      this.entries = files.map(file => file.path);
      if (scope.environmentPackage && scope.environmentPackage !== "python-3.12") {
        throw new Error("이 IDE는 과제에 지정된 로컬 실행환경을 지원하지 않습니다.");
      }
      this.nativeEntries = scope.environmentPackage ? [] : nativeSources.sort();
      const preferredNative = preferred !== undefined && this.nativeEntries.includes(preferred);
      this.nativeSelected = preferredNative ? preferred : this.nativeEntries.includes(this.nativeSelected) ? this.nativeSelected
        : this.nativeEntries.find(name => /(^|\/)main\.(c|cc|cpp|cxx)$/.test(name)) ?? this.nativeEntries[0] ?? "";
      if (nativeRun) {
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
      if (this.nativeEntries.length && (!this.entries.length || preferredNative)) {
        this.status = "실행할 C/C++ 파일을 선택하고 터미널에서 컴파일·실행을 누르세요.";
        return;
      }
      if (!files.length) throw new Error("과제 폴더에 실행할 .py 파일을 만든 뒤 다시 실행하세요.");
      const mainEntries = this.entries.filter(name => /(^|\/)(main|__main__)\.py$/.test(name));
      const chosen = preferred && this.entries.includes(preferred) ? preferred : this.entries.includes(this.selected) ? this.selected
        : this.entries.includes("main.py") ? "main.py" : mainEntries.length === 1 ? mainEntries[0] : files.length === 1 ? files[0]!.path : undefined;
      if (!chosen) { this.selected = ""; this.status = "실행할 Python 파일을 선택하세요."; return; }
      this.selected = chosen;
      this.status = "이 컴퓨터에서 Python 3.12 실행 중"; this.render();
      const result = await (this.options.run ?? runLocalPractice)({entrypoint: chosen, files, stdin: this.stdin}, flight.signal);
      if (this.matches(scope) && this.flight === flight) { this.result = result; this.status = labels[result.status]; }
    } catch (error) {
      if (this.flight === flight && this.matches(scope)) this.status = flight.signal.aborted ? "실행 취소"
        : error instanceof Error && /[가-힣]/.test(error.message) ? error.message : "과제 소스를 읽지 못했습니다. UTF-8 파일과 폴더 연결 상태를 확인하세요.";
    } finally {
      if (this.flight === flight) { this.flight = undefined; this.reconcile(); this.render(); }
    }
  }
  private render(): void {
    if (!this.panel) return;
    const nonce = this.nonce = randomUUID();
    const result = this.result;
    const busy = Boolean(this.flight);
    this.panel.webview.html = `<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'nonce-${nonce}'; script-src 'nonce-${nonce}'; base-uri 'none'; form-action 'none'">
<style nonce="${nonce}">body{font:var(--vscode-font-size)/1.6 var(--vscode-font-family);color:var(--vscode-foreground);max-width:780px;margin:24px auto;padding:0 16px}h1{font-size:1.6em}h2{font-size:1.2em}label{display:block;margin-top:12px}select,textarea,button{font:inherit;padding:8px;color:var(--vscode-input-foreground);background:var(--vscode-input-background);border:1px solid var(--vscode-input-border,var(--vscode-contrastBorder))}textarea,select{width:100%;box-sizing:border-box}button{margin-top:12px;color:var(--vscode-button-foreground);background:var(--vscode-button-background);cursor:pointer}pre{white-space:pre-wrap;overflow-wrap:anywhere;max-height:45vh;overflow:auto;background:var(--vscode-textCodeBlock-background);padding:12px}</style></head>
<body><h1>로컬 연습 실행</h1><p>이 컴퓨터에서 과제 코드를 연습합니다. 성적은 학습 홈의 공식 제출을 통해 서버에서 채점합니다.</p>
<p role="status" aria-live="polite">${escape(this.status)}</p>
${this.entries.length ? `<label for="entry">실행할 Python 파일</label><select id="entry"${busy ? " disabled" : ""}>${this.selected ? "" : '<option value="">파일 선택</option>'}${this.entries.map(entry => `<option${entry === this.selected ? " selected" : ""}>${escape(entry)}</option>`).join("")}</select>
<label for="stdin">표준입력</label><textarea id="stdin" rows="4"${busy ? " disabled" : ""}>${escape(this.stdin)}</textarea>
<button id="run"${busy ? " disabled" : ""}>이 컴퓨터에서 다시 실행</button>` : ""}
${this.nativeEntries.length ? `<label for="nativeEntry">실행할 C/C++ 파일</label><select id="nativeEntry"${busy ? " disabled" : ""}>${this.nativeEntries.map(entry => `<option${entry === this.nativeSelected ? " selected" : ""}>${escape(entry)}</option>`).join("")}</select>
<p>선택한 소스 한 파일과 헤더의 저장된 내용으로 빌드합니다. 프로그램은 현재 사용자 계정 권한으로 실행되며 터미널에서 입력과 출력을 확인할 수 있습니다.</p>
<button id="runNative"${busy ? " disabled" : ""}>터미널에서 컴파일·실행</button>` : ""}
${busy ? '<button id="cancel">실행 취소</button>' : ""}
${result ? `<h2>표준출력</h2><pre>${escape(result.stdout || "출력 없음")}</pre><h2>표준오류</h2><pre>${escape(result.stderr || "오류 없음")}</pre>${result.exitCode === null ? "" : `<p>종료 코드 ${result.exitCode}</p>`}` : ""}
<script nonce="${nonce}">const api=acquireVsCodeApi(),nonce=${JSON.stringify(nonce)},byId=id=>document.getElementById(id);
byId("cancel")?.addEventListener("click",()=>api.postMessage({action:"cancel",nonce}));
byId("runNative")?.addEventListener("click",()=>api.postMessage({action:"runNative",nonce,entry:byId("nativeEntry").value}));
byId("run")?.addEventListener("click",()=>api.postMessage({action:"run",nonce,entry:byId("entry").value,stdin:byId("stdin").value}));</script></body></html>`;
  }
  dispose(): void {
    this.flight?.abort(); this.flight = undefined;
    const panel = this.panel; this.panel = undefined; this.scope = undefined;
    this.nonce = ""; this.selected = ""; this.entries = []; this.nativeEntries = []; this.nativeSelected = ""; this.stdin = ""; this.result = undefined; this.status = ""; panel?.dispose();
  }
}
