import { ApiError, RequestCancelledError, isRetryableApiError } from "./api";
import { processingReceipt } from "./learningJourney";
import type { GradeResult, SubmissionSummary } from "./types";

export interface ResultScope { isCurrent(): boolean }
export interface ResultUpdate {
  readonly result: GradeResult;
  readonly notice: string;
  readonly watching: boolean;
}
export interface ResultWatchOptions {
  readonly submission: SubmissionSummary;
  readonly isSessionCurrent: () => boolean;
  readonly onUpdate: (update: ResultUpdate) => void;
  readonly onAuthenticationRequired: () => void;
}
interface MonitorClient {
  getSubmission(id: string, signal?: AbortSignal): Promise<SubmissionSummary>;
  getResult(id: string, signal?: AbortSignal): Promise<GradeResult>;
}
interface Watch extends ResultWatchOptions {
  readonly scope: ResultScope;
  result: GradeResult;
  expiresAt: number;
  stateSince: number;
  retryAt: number;
  failures: number;
  timer?: ReturnType<typeof setTimeout>;
  request?: Promise<void>;
  abort?: AbortController;
  paused: boolean;
}
const SLOW_AFTER_MS = 60_000;
const SLOW_INTERVAL_MS = 15_000;
const MAX_WATCH_MS = 10 * 60 * 1000;

/** One displayed receipt at a time. Responses from replaced views never reach the UI. */
export class SubmissionResultMonitor {
  private generation = 0;
  private watch?: Watch;

  public constructor(
    private readonly client: MonitorClient,
    private readonly now: () => number = Date.now,
    private readonly intervalMs = 3_000,
    private readonly maxWatchMs = MAX_WATCH_MS,
  ) {}

  public begin(): ResultScope {
    this.cancel();
    const generation = this.generation;
    return { isCurrent: () => this.generation === generation };
  }

  public cancel(): void {
    this.generation += 1;
    if (this.watch?.timer) clearTimeout(this.watch.timer);
    this.watch?.abort?.abort();
    this.watch = undefined;
  }

  public start(scope: ResultScope, options: ResultWatchOptions): void {
    if (!scope.isCurrent() || !options.isSessionCurrent()) return;
    const initial = options.submission;
    const watch: Watch = { ...options, scope,
      result: { state: initial.state === "published" ? "result_pending" : initial.state,
        gradingInterrupted: initial.gradingInterrupted,
        sourceDigest: initial.sourceDigest, headSha: initial.headSha, receivedAt: initial.receivedAt,
        previousBest: initial.previousBest, rubric: [], diagnostics: [] },
      failures: 0, stateSince: this.now(), retryAt: 0, expiresAt: this.now() + this.maxWatchMs, paused: false };
    this.watch = watch;
    this.emit(watch, "접수번호를 기준으로 최대 10분 동안 채점 상태를 자동 확인합니다.", true);
    void this.check(watch);
  }

  public refresh(): Promise<void> {
    const watch = this.watch;
    if (!watch || !this.current(watch)) return Promise.resolve();
    if (watch.request) {
      return watch.paused ? watch.request.then(() => this.current(watch) ? this.refresh() : undefined) : watch.request;
    }
    const remaining = watch.retryAt - this.now();
    if (remaining > 0) {
      const next = watch.timer ? "자동으로 다시 확인합니다." : "결과 다시 확인을 누르세요.";
      this.emit(watch, `서버에서 조회 간격을 조정했습니다. 약 ${Math.ceil(remaining / 1000)}초 후 ${next}`, Boolean(watch.timer));
      return Promise.resolve();
    }
    watch.paused = false;
    watch.failures = 0;
    watch.expiresAt = this.now() + this.maxWatchMs;
    if (watch.timer) clearTimeout(watch.timer);
    watch.timer = undefined;
    this.emit(watch, "이번 접수의 결과를 다시 확인합니다.", true);
    return this.check(watch);
  }

  public pause(): void {
    const watch = this.watch;
    if (!watch || !this.current(watch)) return;
    watch.paused = true;
    if (watch.timer) clearTimeout(watch.timer);
    watch.timer = undefined;
    watch.abort?.abort();
    this.emit(watch, "자동 확인을 중지했습니다. 서버의 접수·채점은 계속됩니다. 결과 다시 확인으로 재개할 수 있습니다.", false);
  }

  private current(watch: Watch): boolean {
    return this.watch === watch && watch.scope.isCurrent() && watch.isSessionCurrent();
  }

  private emit(watch: Watch, notice: string, watching: boolean): void {
    if (this.current(watch)) watch.onUpdate({ result: watch.result, notice, watching });
  }

  private check(watch: Watch): Promise<void> {
    if (!this.current(watch) || watch.paused) return Promise.resolve();
    if (watch.request) return watch.request;
    const request = this.fetch(watch);
    watch.request = request;
    void request.finally(() => { if (watch.request === request) watch.request = undefined; });
    return request;
  }

  private async fetch(watch: Watch): Promise<void> {
    const controller = new AbortController();
    watch.abort = controller;
    let nextDelay = this.intervalMs;
    let notice: string;
    const previousState = watch.result.state;
    try {
      const submission = await this.client.getSubmission(watch.submission.id, controller.signal);
      if (!this.current(watch) || watch.paused) return;
      if (submission.id !== watch.submission.id ||
          (watch.submission.assignmentId && submission.assignmentId && watch.submission.assignmentId !== submission.assignmentId) ||
          (watch.submission.sourceDigest && watch.submission.sourceDigest !== submission.sourceDigest) ||
          (watch.submission.headSha && submission.headSha && watch.submission.headSha !== submission.headSha)) {
        throw new ApiError("조회한 결과의 접수번호 또는 제출 파일 정보가 다릅니다.", 409, "submission_mismatch");
      }
      let result: GradeResult = { state: submission.state === "published" ? "result_pending" : submission.state, sourceDigest: submission.sourceDigest,
        gradingInterrupted: submission.gradingInterrupted,
        headSha: submission.headSha, receivedAt: submission.receivedAt ?? watch.submission.receivedAt, previousBest: submission.previousBest, rubric: [], diagnostics: [] };
      // An authorized status can revoke a previously displayed score even if the detail request then fails.
      watch.result = result;
      if (["graded", "published"].includes(submission.state)) {
        try {
          const details = await this.client.getResult(watch.submission.id, controller.signal);
          result = {...details, receivedAt: result.receivedAt ?? details.receivedAt};
        } catch (error) {
          if (!(error instanceof ApiError && error.code !== "submission_mismatch" && [404, 409, 425].includes(error.status))) throw error;
          if (error.retryAfterMs) watch.retryAt = this.now() + error.retryAfterMs;
        }
        if (!this.current(watch) || watch.paused) return;
        if ((submission.sourceDigest && submission.sourceDigest !== result.sourceDigest) ||
            (submission.headSha && result.headSha && submission.headSha !== result.headSha)) {
          throw new ApiError("조회한 채점 결과의 제출 파일 정보가 다릅니다.", 409, "submission_mismatch");
        }
      }
      watch.result = result;
      watch.failures = 0;
      if (!processingReceipt(result.state) && result.state !== "result_pending") {
        this.emit(watch, result.state === "graded" ? "자동 확인을 마쳤습니다. 공개 후 결과 다시 확인을 누르세요." :
          "이번 접수의 상태를 확인했습니다.", false);
        return;
      }
      if (previousState !== result.state) watch.stateSince = this.now();
      const slow = this.now() - watch.stateSince >= SLOW_AFTER_MS;
      if (slow) nextDelay = Math.max(nextDelay, SLOW_INTERVAL_MS);
      nextDelay = Math.max(nextDelay, watch.retryAt - this.now());
      notice = (slow ? "1분 이상 같은 상태입니다. " : "") +
        `약 ${Math.ceil(nextDelay / 1000)}초 간격으로 이 접수번호의 결과를 자동 확인합니다.`;
    } catch (error) {
      if (!this.current(watch) || watch.paused || error instanceof RequestCancelledError || controller.signal.aborted) return;
      if (error instanceof ApiError && error.status === 401) {
        watch.onAuthenticationRequired();
        this.cancel();
        return;
      }
      watch.failures += 1;
      if (error instanceof ApiError && ([403, 404].includes(error.status) || error.code === "submission_mismatch")) {
        watch.result = {state: "unavailable", receivedAt: watch.submission.receivedAt, rubric: [], diagnostics: []};
        this.emit(watch, error.code === "submission_mismatch" ? error.message :
          "이 제출을 조회할 수 없습니다. 수강 상태를 확인하거나 교수자에게 문의하세요.", false);
        return;
      }
      const transient = isRetryableApiError(error);
      if (transient && error.retryAfterMs) watch.retryAt = this.now() + error.retryAfterMs;
      if (!transient || watch.failures >= 3) {
        this.emit(watch, "채점 상태를 확인하지 못했습니다. 접수는 유지됩니다. 다시 제출하지 말고 연결을 확인한 뒤 결과 다시 확인을 누르세요.", false);
        return;
      }
      nextDelay = Math.max(watch.retryAt - this.now(), this.intervalMs * 2 ** watch.failures);
      notice = (error.status === 429 ? "서버가 일시적으로 조회를 제한했습니다." : "채점 상태 연결이 잠시 끊겼습니다.") +
        ` 접수는 유지됩니다. 약 ${Math.ceil(nextDelay / 1000)}초 후 자동으로 다시 확인합니다.`;
    } finally {
      if (watch.abort === controller) watch.abort = undefined;
    }
    if (!this.current(watch) || watch.paused) return;
    const rest = () => this.emit(watch, "10분이 지나 자동 확인을 쉬고 있습니다. 접수는 유지됩니다. 다시 제출하지 말고 결과 다시 확인으로 재개하세요.", false);
    const remaining = watch.expiresAt - this.now();
    if (remaining <= 0) return rest();
    if (nextDelay >= remaining && watch.retryAt >= watch.expiresAt) {
      this.emit(watch, "서버가 요청한 대기 시간이 자동 확인 기간을 넘습니다. 접수는 유지됩니다. 잠시 후 결과 다시 확인을 누르세요.", false);
      return;
    }
    watch.timer = setTimeout(() => {
      watch.timer = undefined;
      if (!this.current(watch) || watch.paused) return;
      if (this.now() >= watch.expiresAt) return rest();
      void this.check(watch);
    }, Math.min(nextDelay, remaining));
    this.emit(watch, notice, true);
  }
}
