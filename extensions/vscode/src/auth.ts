import * as os from "node:os";

import * as vscode from "vscode";

import { ApiError, AutogradeClient } from "./api";
import {
  type DeviceTokenPollOptions,
  OperationCancelledError,
  pollForDeviceToken,
} from "./deviceAuth";
import { isInsecureHttpPilotUrl } from "./helpers";
import type { TokenResponse } from "./types";

const INSECURE_HTTP_CONTINUE_ACTION = "위험을 이해하고 계속";
type DeviceTokenPoller = (options: DeviceTokenPollOptions) => Promise<TokenResponse>;

export class AuthenticationController {
  public constructor(
    private readonly client: AutogradeClient,
    private readonly extensionVersion: string,
    private readonly onAuthenticationChanged: (authenticated: boolean) => void | Promise<void>,
    private readonly tokenPoller: DeviceTokenPoller = pollForDeviceToken,
  ) {}

  public async signIn(): Promise<void> {
    const serviceBaseUrl = this.client.transport.getBaseUrl();
    let generation = this.client.tokens.getSessionGeneration?.();
    const ensureCurrent = () => {
      if (generation !== this.client.tokens.getSessionGeneration?.() ||
          serviceBaseUrl !== this.client.transport.getBaseUrl()) {
        throw new ApiError("로그인 또는 서버가 변경되어 이전 기기 연결을 중단했습니다.", 401, "login_required");
      }
    };
    if (isInsecureHttpPilotUrl(serviceBaseUrl)) {
      const proceed = await vscode.window.showWarningMessage(
        "암호화되지 않은 외부 파일럿 서버에 연결하려고 합니다.",
        {
          modal: true,
          detail:
            `접속할 서버: ${new URL(serviceBaseUrl).origin}\n` +
            "같은 네트워크의 다른 사람이 활성화 코드, token 또는 제출 내용을 보거나 바꿀 수 있습니다. " +
            "교수자가 관리하는 신뢰된 사설 LAN에서 진행하는 짧은 파일럿일 때만 계속하세요.",
        },
        INSECURE_HTTP_CONTINUE_ACTION,
      );
      if (proceed !== INSECURE_HTTP_CONTINUE_ACTION) {
        return;
      }
    }

    const hasSession = await this.client.tokens.hasSession();
    ensureCurrent();
    if (hasSession) {
      const replace = await vscode.window.showWarningMessage(
        "이 VS Code에는 이미 Autograde 로그인이 있습니다.",
        {
          modal: true,
          detail: "기존 서버 세션을 종료한 뒤 새 계정으로 다시 로그인합니다.",
        },
        "기존 세션 종료 후 다시 로그인",
      );
      if (replace !== "기존 세션 종료 후 다시 로그인") {
        return;
      }
      ensureCurrent();
      if (!(await this.endSession(true))) {
        return;
      }
      if (generation !== undefined) generation += 1;
      ensureCurrent();
    }

    const serviceOrigin = new URL(serviceBaseUrl).origin;
    const deviceName = [os.hostname(), vscode.env.remoteName ?? process.platform]
      .filter(Boolean)
      .join(" / ");
    const authorization = await this.client.createDeviceAuthorization(
      deviceName,
      this.extensionVersion,
      undefined,
      serviceBaseUrl,
    );
    ensureCurrent();
    validateDeviceAuthorization(authorization);
    validateVerificationUrl(authorization.verification_uri, serviceBaseUrl);
    if (authorization.verification_uri_complete !== undefined) {
      validateVerificationUrl(authorization.verification_uri_complete, serviceBaseUrl);
    }
    const verificationUrl = authorization.verification_uri_complete ?? authorization.verification_uri;
    const openBrowserAction = `${new URL(serviceBaseUrl).host}에서 로그인`;

    const action = await vscode.window.showInformationMessage(
      "Autograde 웹사이트에 학생 활성화 코드를 입력해 VS Code를 연결하세요.",
      {
        modal: true,
        detail: `접속할 서버: ${serviceOrigin}\n연결 코드: ${authorization.user_code}\n코드는 잠시 후 만료됩니다.`,
      },
      openBrowserAction,
      "코드 복사",
    );
    if (!action) {
      return;
    }
    ensureCurrent();
    if (action === "코드 복사") {
      await vscode.env.clipboard.writeText(authorization.user_code);
      ensureCurrent();
      const openAfterCopy = await vscode.window.showInformationMessage(
        "연결 코드를 복사했습니다. 표시된 Autograde 서버에서 로그인을 계속할까요?",
        {
          modal: true,
          detail: `접속할 서버: ${serviceOrigin}\n연결 코드: ${authorization.user_code}`,
        },
        openBrowserAction,
      );
      if (openAfterCopy !== openBrowserAction) {
        return;
      }
    } else if (action !== openBrowserAction) {
      return;
    }

    ensureCurrent();
    const opened = await vscode.env.openExternal(vscode.Uri.parse(verificationUrl));
    ensureCurrent();
    if (!opened) {
      throw new Error("인증 페이지를 열 수 없습니다.");
    }

    let tokens: TokenResponse;
    try {
      tokens = await vscode.window.withProgress(
        {
          location: vscode.ProgressLocation.Notification,
          title: `Autograde 연결 코드 ${authorization.user_code}`,
          cancellable: true,
        },
        async (progress, cancellationToken) => this.tokenPoller({
          deviceCode: authorization.device_code,
          expiresInSeconds: authorization.expires_in,
          initialIntervalSeconds: authorization.poll_interval ?? authorization.interval ?? 5,
          cancellationToken,
          exchange: (deviceCode, signal) => {
            ensureCurrent();
            return this.client.exchangeDeviceCode(deviceCode, signal, serviceBaseUrl);
          },
          onProgress: (remainingSeconds) => {
            ensureCurrent();
            progress.report({ message: `승인 대기 중 (${remainingSeconds}초)` });
          },
        }),
      );
    } catch (error) {
      if (error instanceof OperationCancelledError) {
        throw new vscode.CancellationError();
      }
      throw error;
    }

    ensureCurrent();
    await this.client.tokens.storeSession(tokens, serviceBaseUrl);
    if (generation !== undefined) generation += 1;
    ensureCurrent();
    await this.onAuthenticationChanged(true);
    ensureCurrent();
    void vscode.window.showInformationMessage("Autograde에 연결되었습니다.");
  }

  public async signOut(): Promise<boolean> {
    return this.endSession(false);
  }

  private async endSession(replacing: boolean): Promise<boolean> {
    const generation = this.client.tokens.getSessionGeneration?.();
    const current = () => generation === this.client.tokens.getSessionGeneration?.();
    // Each clear (including a successful remote revoke) advances the student
    // identity once. A second transition belongs to someone else.
    const cleared = () => generation === undefined || this.client.tokens.getSessionGeneration?.() === generation + 1;
    const resetStudentUi = async () => {
      if (!cleared()) return false;
      await this.onAuthenticationChanged(false);
      return cleared();
    };
    const hasSession = await this.client.tokens.hasSession();
    if (!current()) return false;
    if (!hasSession) {
      // Even a guest may have a claim exchange in flight. Advance its identity
      // boundary so the late token response cannot sign the student back in.
      await this.client.tokens.clear();
      if (!await resetStudentUi()) return false;
      void vscode.window.showInformationMessage(
        "현재 Autograde 로그인 세션이 없습니다. 진행 중인 수령 연결을 중단하고 남아 있던 채점 화면을 지웠습니다.",
      );
      return true;
    }
    try {
      await this.client.revokeCurrentSession();
    } catch {
      if (!current()) {
        // Refresh during revocation can itself expire the same session.
        if (cleared() && !(await this.client.tokens.hasSession()) && cleared()) {
          await this.onAuthenticationChanged(false);
        }
        return false;
      }
      const action = replacing ? "로컬 로그인 삭제 후 계속" : "이 기기에서만 로그아웃";
      const localOnly = await vscode.window.showWarningMessage(
        replacing ? "기존 서버 세션을 종료할 수 없습니다." : "서버에서 현재 세션을 종료할 수 없습니다.",
        {
          modal: true,
          detail: "이 기기의 로그인 정보만 삭제할 수 있습니다. 서버 세션은 만료되거나 별도 장치 관리에서 폐기할 때까지 남을 수 있습니다.",
        },
        action,
      );
      if (localOnly !== action || !current()) {
        return false;
      }
      await this.client.tokens.clear();
      if (!await resetStudentUi()) return false;
      if (replacing) return true;
      void vscode.window.showWarningMessage(
        "이 기기의 로그인 정보와 채점 화면은 지웠지만 서버 세션 폐기는 확인하지 못했습니다. 공용 PC의 작업 파일은 자동 삭제되지 않습니다.",
      );
      return true;
    }
    if (!await resetStudentUi()) return false;
    if (replacing) return true;
    void vscode.window.showInformationMessage(
      "Autograde에서 로그아웃하고 채점 화면을 지웠습니다. 공용 PC의 작업 파일은 자동 삭제되지 않습니다.",
    );
    return true;
  }
}

export function validateVerificationUrl(value: string, serviceBaseUrl: string): void {
  let parsed: URL;
  let service: URL;
  try {
    parsed = new URL(value);
    service = new URL(serviceBaseUrl);
  } catch {
    throw new Error("서비스가 올바르지 않은 인증 URL을 반환했습니다.");
  }
  const localHosts = new Set(["localhost", "127.0.0.1", "::1", "[::1]"]);
  const allowedHttp = parsed.protocol === "http:" && (
    localHosts.has(parsed.hostname.toLowerCase()) ||
    (isInsecureHttpPilotUrl(serviceBaseUrl) && isInsecureHttpPilotUrl(value))
  );
  if (
    parsed.username ||
    parsed.password ||
    (parsed.protocol !== "https:" && !allowedHttp) ||
    parsed.origin !== service.origin
  ) {
    throw new Error("인증 페이지 주소가 설정된 Autograde 서버와 일치하지 않습니다.");
  }
}

function validateDeviceAuthorization(value: {
  device_code: string;
  user_code: string;
  verification_uri: string;
  expires_in: number;
}): void {
  if (
    !value ||
    typeof value.device_code !== "string" ||
    !value.device_code ||
    typeof value.user_code !== "string" ||
    !value.user_code ||
    typeof value.verification_uri !== "string" ||
    !value.verification_uri ||
    typeof value.expires_in !== "number" ||
    value.expires_in <= 0
  ) {
    throw new Error("서비스가 유효하지 않은 device authorization을 반환했습니다.");
  }
}
