import { randomUUID } from "node:crypto";
import * as path from "node:path";
import * as vscode from "vscode";
import { sameLearningScope, type LearningCheckpointScope } from "./learningCheckpoint";
import { readPythonImport, readPythonTarget } from "./pythonImport";
import { pythonImportHtml } from "./pythonImportMarkup";

export const PYTHON_IMPORT_COMMAND = "autograde.importPython";
interface Scope extends LearningCheckpointScope {
  readonly folder: vscode.Uri;
  readonly title: string;
  readonly course?: string;
}

interface Review {
  readonly scope: Scope;
  readonly source: vscode.Uri;
  readonly target: vscode.Uri;
  readonly before: Awaited<ReturnType<typeof readPythonTarget>>;
  readonly after: Awaited<ReturnType<typeof readPythonImport>>;
  readonly panel: vscode.WebviewPanel;
  nonce: string;
  applying: boolean;
}

const stale = "비교 중 과제나 파일이 변경되었습니다. 현재 main.py를 확인하고 다시 가져오세요.";
const unsaved = "main.py에 저장하지 않은 변경이 있습니다. 현재 코드를 먼저 저장하거나 별도로 보관한 뒤 다시 가져오세요.";

function requireClean(uri: vscode.Uri, expected?: string): void {
  for (const doc of vscode.workspace.textDocuments) {
    if (doc.uri.scheme !== uri.scheme || doc.uri.authority !== uri.authority ||
      path.relative(doc.uri.fsPath, uri.fsPath) !== "") continue;
    if (doc.isDirty) throw new Error(unsaved);
    if (expected !== undefined && doc.getText().replace(/\r\n?/g, "\n") !== expected) throw new Error(stale);
  }
}

/** File selection stays in the host. The webview cannot submit code, file paths or command names. */
export class PythonImportView implements vscode.Disposable {
  private review?: Review;

  constructor(private readonly options: {
    currentScope(): Scope | undefined;
    validateRoot(root: string): Promise<void>;
    runExclusive(action: () => Promise<void>): Promise<void>;
  }) {}

  private current(): Scope | undefined {
    return vscode.workspace.isTrusted ? this.options.currentScope() : undefined;
  }

  private check(scope: Scope, review?: Review): void {
    if (!sameLearningScope(this.current(), scope) || review && this.review !== review) throw new Error(stale);
  }

  reconcile(): void {
    if (this.review && !sameLearningScope(this.current(), this.review.scope)) this.dispose();
  }

  focusPendingReview(): boolean {
    this.reconcile();
    if (!this.review) return false;
    this.review.panel.reveal();
    return true;
  }

  async show(): Promise<void> {
    if (this.focusPendingReview()) return;
    const scope = this.current();
    if (!scope) throw new Error("수령 코드로 연결하고 신뢰한 Python 과제 폴더를 열어 주세요.");
    const target = vscode.Uri.joinPath(scope.folder, "main.py");
    if (target.scheme !== scope.scheme || target.authority !== scope.authority ||
        path.relative(path.join(scope.rootPath, "main.py"), target.fsPath)) throw new Error(stale);
    requireClean(target);
    const selection = await vscode.window.showOpenDialog({
      title: "브라우저에서 저장한 Python 연습 파일 선택", openLabel: "현재 main.py와 비교",
      canSelectFiles: true, canSelectFolders: false, canSelectMany: false, filters: {Python: ["py"]},
    });
    if (!selection?.length) return;
    this.check(scope);
    const source = selection[0]!;
    if (selection.length !== 1 || source.scheme !== scope.scheme || source.authority !== scope.authority ||
        source.query || source.fragment) {
      throw new Error("현재 과제와 같은 환경의 .py 파일을 선택하세요. WSL에서는 /mnt/c 아래의 다운로드 폴더도 사용할 수 있습니다.");
    }
    await this.options.validateRoot(scope.rootPath);
    this.check(scope);
    const before = await readPythonTarget(scope, () => this.check(scope));
    const after = await readPythonImport(source.fsPath);
    this.check(scope);
    requireClean(target, before.text);
    if (before.text === after.text) {
      void vscode.window.showInformationMessage("이미 같은 코드가 main.py에 있습니다. 변경하지 않았습니다.");
      return;
    }
    const panel = vscode.window.createWebviewPanel("autograde.pythonImport", "Python 연습 파일 비교",
      vscode.ViewColumn.One, {enableScripts: true, enableCommandUris: false, localResourceRoots: [], retainContextWhenHidden: false});
    const review: Review = {scope, source, target, before, after, panel, nonce: "", applying: false};
    this.review = review;
    panel.onDidDispose(() => { if (this.review === review) this.review = undefined; });
    panel.onDidChangeViewState(() => {
      this.reconcile();
      if (this.review !== review) return;
      if (!panel.visible) {
        review.nonce = "";
        panel.webview.html = "";
      } else if (!review.nonce) this.render(review);
    });
    panel.webview.onDidReceiveMessage(message => this.receive(review, message));
    this.render(review);
  }

  private render(review: Review): void {
    review.nonce = randomUUID();
    review.panel.webview.html = pythonImportHtml({
      nonce: review.nonce, title: review.scope.title, course: review.scope.course,
      filename: path.basename(review.source.fsPath), before: review.before.text, after: review.after.text,
    });
  }

  private async receive(review: Review, message: unknown): Promise<void> {
    this.reconcile();
    if (this.review !== review || !review.nonce || !review.panel.visible || review.applying ||
        !message || typeof message !== "object" || Array.isArray(message)) return;
    const input = message as Record<string, unknown>;
    if (input.nonce !== review.nonce || Object.keys(input).length !== 2) return;
    if (input.action === "cancel") { this.dispose(); return; }
    if (input.action !== "apply" && input.action !== "choose") return;
    await this.options.runExclusive(async () => {
      this.reconcile();
      if (this.review !== review || review.applying || review.nonce !== input.nonce) return;
      if (input.action === "choose") {
        this.dispose();
        return this.show();
      }
      review.applying = true;
      try { await this.apply(review); }
      finally { if (this.review === review) this.dispose(); }
    });
  }

  private async apply(review: Review): Promise<void> {
    const {scope, source, target, before, after} = review;
    const guard = () => this.check(scope, review);
    guard();
    await this.options.validateRoot(scope.rootPath);
    guard();
    requireClean(target, before.text);
    if ((await readPythonImport(source.fsPath)).digest !== after.digest) throw new Error(stale);
    if ((await readPythonTarget(scope, guard)).digest !== before.digest) throw new Error(stale);
    const document = await vscode.workspace.openTextDocument(target).then(doc => doc, () => {
      throw new Error("main.py를 열 수 없습니다. 파일과 폴더 권한을 확인하세요.");
    });
    guard();
    const version = document.version;
    const editor = await vscode.window.showTextDocument(document, {preview: false}).then(value => value, () => {
      throw new Error("main.py 편집기를 열 수 없습니다. 현재 과제 폴더를 확인하세요.");
    });
    guard();
    await this.options.validateRoot(scope.rootPath);
    guard();
    if ((await readPythonImport(source.fsPath)).digest !== after.digest) throw new Error(stale);
    if ((await readPythonTarget(scope, guard)).digest !== before.digest) throw new Error(stale);
    guard();
    requireClean(target, before.text);
    if (editor.document !== document || document.isClosed || document.version !== version || document.isDirty ||
        document.getText().replace(/\r\n?/g, "\n") !== before.text) throw new Error(stale);
    // One editor undo step. Never write a second copy into the submission directory.
    const range = new vscode.Range(document.positionAt(0), document.positionAt(document.getText().length));
    const applied = await editor.edit(edit => edit.replace(range, after.text),
      {undoStopBefore: true, undoStopAfter: true}).then(ok => ok, () => false);
    if (!applied) throw new Error("main.py에 적용하지 못했습니다. 편집 권한과 현재 코드를 확인하고 다시 가져오세요.");
    if (!sameLearningScope(this.current(), scope)) return;
    void vscode.window.showInformationMessage("main.py에 적용했습니다. 실행 취소로 되돌릴 수 있습니다. 코드를 저장하고 연습한 뒤 별도로 공식 제출하세요.");
  }

  dispose(): void {
    const old = this.review;
    this.review = undefined;
    old?.panel.dispose();
  }
}
