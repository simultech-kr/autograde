import {randomBytes} from "node:crypto";
import * as path from "node:path";
import * as vscode from "vscode";
import type {ClassroomCommandContext, ScreenSharePolicy} from "./classroomCommands";
import {ShareAction, ShareSignal, relayVideoSdp} from "./screenShare";
import {screenSharePanel} from "./screenSharePanel";

const windowShareCommand = "_autograde.controlOwnWindowShare";

export async function isScreenShareSupported(context: vscode.ExtensionContext): Promise<boolean> {
  const {appName, appRoot, remoteName} = vscode.env;
  if (!appRoot || remoteName || (appName !== "Autograde IDE" && appName !== "Autograde IDE Dev")
    || context.extensionMode !== vscode.ExtensionMode.Production || context.extension.id !== "autograde.autograde-vscode"
    || context.extensionUri.scheme !== "file" || path.relative(path.join(appRoot, "extensions", "autograde"), context.extensionPath) !== "") {
    return false;
  }
  // Packaged launchers can set VSCODE_DEV. The renderer checks the actual built-in
  // extension, local host and launcher platform without capturing any pixels.
  try { return await vscode.commands.executeCommand(windowShareCommand, "supported", "", "") === "supported"; }
  catch { return false; }
}

type Request = NonNullable<ShareSignal["share"]>;
interface SignalClient {
  screenShareSignal(scope: ClassroomCommandContext, action: ShareAction, id?: string, sdp?: string): Promise<ShareSignal>;
}
interface OpenShare {
  readonly request: Request;
  readonly scope: ClassroomCommandContext;
  panel?: vscode.WebviewPanel;
  readonly key: string;
  readonly preview: string;
  approved: boolean;
  accepting: boolean;
  answered: boolean;
  deadline: number;
}
function sameScope(a?: ClassroomCommandContext, b?: ClassroomCommandContext): boolean {
  return !!a && !!b && a.baseUrl === b.baseUrl && a.generation === b.generation
    && a.clientSessionId === b.clientSessionId && a.assignmentId === b.assignmentId && a.workspaceKey === b.workspaceKey;
}
export class ScreenShareView implements vscode.Disposable {
  private request?: Request;
  private scope?: ClassroomCommandContext;
  private open?: OpenShare;
  private notified?: string;
  private polling = false;
  private prompting = false;
  private disposed = false;
  private nextPoll = 0;
  private readonly stopItem = vscode.window.createStatusBarItem("autograde.stopShare", vscode.StatusBarAlignment.Left, 1000);
  private timer?: ReturnType<typeof setInterval>;
  private policy?: ScreenSharePolicy;
  private policyMessage?: string;
  private revision = 0;

  constructor(private readonly client: SignalClient, private readonly context: () => ClassroomCommandContext | undefined,
    private readonly supported: boolean, private readonly refresh: () => void = () => {}) {
    this.stopItem.command = "autograde.stopScreenShare";
  }
  public get unavailableReason(): string | undefined { return this.policyMessage; }
  private pause(reason?: string): void {
    clearInterval(this.timer);
    this.timer = undefined;
    // Invalidate outstanding polls and confirmation dialogs even without an open panel.
    this.revision++;
    this.request = undefined;
    this.notified = undefined;
    this.stop();
    this.nextPoll = 0;
    if (this.policyMessage !== reason) {
      this.policyMessage = reason;
      this.refresh();
    }
  }
  public reconcile(): void {
    const next = this.supported && !this.disposed ? this.context() : undefined;
    if (sameScope(this.scope, next) || !this.scope && !next) return;
    this.scope = next;
    this.policy = undefined;
    this.pause(next ? "교수자 요청에 연결해 이 수업의 창 공유 설정을 확인하고 있습니다." : undefined);
  }
  /** Configuration is an optimization only. All consent and LAN checks still run. */
  public setPolicy(scope: ClassroomCommandContext, policy: ScreenSharePolicy): void {
    if (!this.supported || this.disposed) return;
    this.reconcile();
    if (!sameScope(scope, this.scope) || this.policy === policy) return;
    if (policy === "legacy" && this.policy !== undefined) return;
    this.policy = policy;
    if (policy === "disabled" || policy === "invalid") {
      this.pause(policy === "disabled" ? "이 수업에서는 IDE 창 공유를 사용하지 않습니다."
        : "창 공유 설정을 확인할 수 없어 요청 조회를 중지했습니다. 교수자에게 알려 주세요.");
      return;
    }
    if (this.timer) return;
    this.policyMessage = undefined;
    this.timer = setInterval(() => this.tick(), 500);
    this.refresh();
  }
  private tick(): void {
    if (this.disposed) return;
    this.reconcile();
    const now = Date.now();
    if (this.open && now >= this.open.deadline) this.stop();
    if (this.timer && !this.polling && this.scope && now >= this.nextPoll) void this.poll(this.scope);
  }
  private current(open: OpenShare): boolean {
    return this.open === open && !this.disposed && sameScope(open.scope, this.context()) && Date.now() < open.deadline;
  }
  private async poll(scope: ClassroomCommandContext): Promise<void> {
    const revision = this.revision;
    this.polling = true;
    this.nextPoll = Date.now() + 3000;
    try {
      const result = await this.client.screenShareSignal(scope, "poll");
      if (this.disposed || this.revision !== revision || !sameScope(scope, this.context())) return;
      this.request = result.share ?? undefined;
      const open = this.open;
      if (open) {
        const share = result.share;
        if (!share || share.share_id !== open.request.share_id || share.instructor_name !== open.request.instructor_name
          || share.course_key !== open.request.course_key || ["stopped","declined"].includes(share.status)
          || open.approved && share.status === "requested" || !open.approved && !open.accepting && share.status !== "requested") {
          this.stop(); return;
        }
        open.deadline = Math.min(Date.now() + 8500, Date.parse(share.expires_at));
        if (!this.current(open)) { this.stop(); return; }
        if (open.approved && !await this.bridge("renew",open.key,String(open.deadline-Date.now()))) {
          this.failed(open); return;
        }
        if (!this.current(open)) return;
        if (open.approved && share.status === "answered" && share.answer && !open.answered) {
          open.answered = true;
          await this.bridge("answer",open.key,share.answer);
        }
      } else if (result.share?.status === "requested" && Date.parse(result.share.expires_at) > Date.now()
        && this.notified !== result.share.share_id && !this.prompting) {
        this.notified = result.share.share_id;
        void this.prompt(scope, result.share);
      }
    } catch (error) {
      if (this.disposed || this.revision !== revision || !sameScope(scope, this.context())) return;
      if (error instanceof Error && "status" in error && error.status === 404 &&
          "code" in error && error.code === "screen_share_disabled") {
        // A legacy command poll omits the capability. Do not probe again until
        // a new classroom context or a change in the reported policy.
        this.pause("이 수업 서버에서는 IDE 창 공유를 사용하지 않습니다.");
        return;
      }
      this.request = undefined;
      if (this.open) { this.stop(); void vscode.window.showWarningMessage("교내 화면 공유 연결이 끊겨 공유를 중지했습니다."); }
      this.nextPoll = Date.now() + 15000;
    } finally { this.polling = false; }
  }
  public async show(): Promise<void> {
    this.reconcile();
    if (!this.supported) { void vscode.window.showInformationMessage("IDE 창 공유는 이 기능이 포함된 Autograde IDE의 로컬 창에서 사용할 수 있습니다. Ubuntu 데스크톱, Mac, Windows 또는 WSL2·WSLg의 수업용 실행기로 여세요."); return; }
    if (this.open) { if (this.open.panel) this.open.panel.reveal();
      else void vscode.window.showInformationMessage("IDE 창을 공유하고 있습니다. 상태 표시줄에서 즉시 중지할 수 있습니다."); return; }
    if (!this.scope) { void vscode.window.showInformationMessage("수업에 연결하고 신뢰한 과제 폴더를 여세요."); return; }
    if (this.policyMessage) { void vscode.window.showInformationMessage(this.policyMessage); return; }
    const scope = this.scope;
    if (!this.request && !this.polling) await this.poll(this.scope);
    if (this.disposed || !sameScope(scope, this.context())) return;
    if (this.policyMessage) { void vscode.window.showInformationMessage(this.policyMessage); return; }
    if (this.request?.status === "requested" && this.scope) await this.prompt(this.scope, this.request);
    else if (!this.prompting) void vscode.window.showInformationMessage("담당 교수자가 교실에서 내 좌석에 공유를 요청하면 이곳에서 승인할 수 있습니다.");
  }
  private async prompt(scope: ClassroomCommandContext, request: Request): Promise<void> {
    if (this.prompting || this.open) return;
    this.prompting = true;
    const revision = this.revision;
    const valid = () => !this.disposed && this.revision === revision && sameScope(scope, this.context()) && this.request?.share_id === request.share_id
      && this.request.instructor_name === request.instructor_name && this.request.course_key === request.course_key
      && this.request.status === "requested" && Date.parse(this.request.expires_at) > Date.now();
    let previewKey: string | undefined;
    try {
      const choice = await vscode.window.showInformationMessage(`${request.instructor_name} 교수자가 ${request.course_key} 수업의 IDE 창 공유를 요청했습니다.`,
        {modal: true, detail: "이 IDE 창만 캡처합니다. 미리보기는 내 컴퓨터에서만 보이며, 공유 시작을 다시 눌러야 교수자에게 전송됩니다. 파일명·코드·터미널 출력을 확인하세요."}, "이 창 미리보기", "거절");
      if (!valid()) return;
      if (choice !== "이 창 미리보기") {
        await this.client.screenShareSignal(scope, "decline", request.share_id);
        return;
      }
      const key = previewKey = randomBytes(16).toString("hex");
      const preview = await this.bridge("preview", key);
      if (!preview?.startsWith("/9j/") || preview.length > 12*1024*1024) throw new Error();
      if (!valid()) return;
      const panel = vscode.window.createWebviewPanel("autograde.screenShare","내 IDE 창 공유",vscode.ViewColumn.Beside,
        {enableScripts:true,localResourceRoots:[],enableCommandUris:false});
      const open: OpenShare = this.open = {request,scope,panel,preview,key,approved:false,accepting:false,answered:false,deadline: Math.min(Date.now()+8500,Date.parse(request.expires_at))};
      panel.onDidDispose(() => { if (this.open === open && open.panel === panel) this.stop(); });
      panel.onDidChangeViewState(() => { if (this.open === open && open.panel === panel && !panel.visible) this.stop(); });
      panel.webview.onDidReceiveMessage(msg => { void this.message(open,msg).catch(() => this.failed(open)); });
      panel.webview.html = screenSharePanel(request.instructor_name, request.course_key, randomBytes(20).toString("hex"));
      previewKey = undefined; // The panel now owns the preview until approval or stop.
    } catch { void vscode.window.showWarningMessage("IDE 창 미리보기를 열 수 없습니다. 화면 공유를 지원하는 Autograde IDE 버전을 확인하세요."); }
    finally {
      if (previewKey) {
        if (this.open?.key === previewKey) this.stop();
        else void this.bridge("stop", previewKey).catch(() => {});
      }
      this.prompting = false;
    }
  }
  private async bridge(operation: string, key: string, payload = ""): Promise<string | undefined> {
    return vscode.commands.executeCommand<string>(windowShareCommand, operation, key, payload);
  }
  private async message(open: OpenShare, value: {action?: unknown; sdp?: unknown} | null): Promise<void> {
    if (!this.current(open) || !value || typeof value !== "object") return;
    switch (value.action) {
      case "ready": if (!open.approved) await open.panel?.webview.postMessage({type:"frame", frame:open.preview}); break;
      case "stop": this.stop(); break;
      case "approve": {
        if (open.approved || open.accepting) return;
        this.revision++;
        open.accepting = true;
        const result = await this.client.screenShareSignal(open.scope,"approve",open.request.share_id);
        if (!this.current(open)) { void this.client.screenShareSignal(open.scope,"stop",open.request.share_id).catch(() => {}); return; }
        this.revision++;
        if (result.share?.share_id !== open.request.share_id || result.share.instructor_name !== open.request.instructor_name
          || result.share.course_key !== open.request.course_key || result.share.status !== "approved" || !result.ice_servers?.length) throw new Error();
        open.approved = true;
        open.deadline = Math.min(Date.now()+8500, Date.parse(result.share.expires_at));
        if (!this.current(open)) { this.stop(); return; }
        this.stopItem.text = "$(debug-stop) " + open.request.instructor_name.replace(/\$\(/g, "＄(") + " · 화면 공유 중지";
        this.stopItem.backgroundColor = new vscode.ThemeColor("statusBarItem.warningBackground");
        this.stopItem.show();
        const panel = open.panel;
        open.panel = undefined;
        panel?.dispose();
        const offer = await this.bridge("start",open.key,JSON.stringify({servers:result.ice_servers,lease:open.deadline-Date.now()}));
        if (!this.current(open)) { void this.bridge("stop",open.key).catch(() => {}); return; }
        if (!relayVideoSdp(offer, "sendonly")) throw new Error();
        await this.client.screenShareSignal(open.scope,"offer",open.request.share_id,offer);
        break;
      }
    }
  }
  private failed(open: OpenShare): void {
    if (this.open !== open) return;
    this.stop();
    void vscode.window.showWarningMessage("IDE 창 공유를 중지했습니다. 교내 TURN 릴레이 연결과 IDE 버전을 확인하세요.");
  }
  public stop(): void {
    const open = this.open;
    this.open = undefined;
    this.stopItem.hide();
    if (!open) return;
    this.revision++;
    // Stop the native sender before notifying the signaling service.
    void this.bridge("stop",open.key).catch(() => {});
    open.panel?.dispose();
    void this.client.screenShareSignal(open.scope, open.approved || open.accepting ? "stop" : "decline", open.request.share_id).catch(() => {});
  }
  public dispose(): void { this.disposed = true; clearInterval(this.timer); this.stop(); this.stopItem.dispose(); }
}
