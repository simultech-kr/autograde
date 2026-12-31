import type { PreviousBestScore, SubmissionSummary } from "./types";

const publicationStep = "채점 완료 · 공개 대기";
export const publicationGuidance = (state?: string): string => state === "result_pending"
  ? "서버에서 이번 제출의 공개 결과를 준비 중입니다. 잠시 후 다시 확인하세요. 다시 제출할 필요는 없습니다."
  : "교수자가 결과를 공개한 뒤 다시 확인하세요. 다시 제출할 필요는 없습니다.";
export const awaitingPublication = (state?: string): boolean => state === "graded" || state === "result_pending";
export const processingReceipt = (state?: string): boolean =>
  ["received", "pinning", "verifying", "accepted", "queued", "running"].includes(state ?? "");
export const waitingGuidance = (state?: string): string => (state === "queued"
  ? "접수한 답안이 채점 순서를 기다리고 있습니다."
  : state === "running" ? "서버에서 접수한 답안을 채점하고 있습니다." : "서버에서 접수한 답안을 확인하고 있습니다.") +
  " 같은 답안을 다시 제출할 필요는 없습니다. 결과 탭을 닫아도 학습 홈에서 결과를 다시 확인할 수 있습니다.";
export const interruptionGuidance = "답안은 접수됐으며 0점으로 처리되지 않았습니다. 채점은 자동으로 재개되지 않습니다. 교수자에게 접수번호를 알려 같은 답안의 채점을 다시 시작할 수 있는지 문의하세요. 이후 같은 접수번호의 결과를 다시 확인하세요.";

/** The same receipt states are used by the student portal. Saving is not submitting. */
export function submissionLabel(state?: string, gradingInterrupted = false): string {
  if (state === "unavailable") return "결과 조회 중단";
  if (state === "infra_failed" && gradingInterrupted) return "채점 중단 · 접수 유지";
  return ({ received: "제출 접수", pinning: "제출 접수", verifying: "제출 접수",
    accepted: "제출 접수", queued: "채점 대기", running: "채점 중",
    graded: publicationStep, result_pending: publicationStep, published: "결과 공개",
    rejected: "처리 확인 필요", infra_failed: "처리 확인 필요", assessment_failed: "처리 확인 필요", failed: "처리 확인 필요",
  } as Record<string, string>)[state ?? ""] ?? (state ? "처리 확인 필요" : "공식 제출 전");
}

export function publicSubmissionScore(value?: Pick<SubmissionSummary, "state" | "score" | "maxScore">): string | undefined {
  if (value?.state !== "published" || !Number.isFinite(value.score) || !Number.isFinite(value.maxScore)
      || value.maxScore! <= 0 || value.score! < 0 || value.score! > value.maxScore!) return undefined;
  return `${value.score} / ${value.maxScore}점`;
}

export function priorPublicScore(best: PreviousBestScore | undefined, receipt: string, receivedAt?: string): PreviousBestScore | undefined {
  if (!best || best.submissionId === receipt || !Number.isFinite(Date.parse(best.receivedAt)) ||
      (receivedAt && Date.parse(best.receivedAt) > Date.parse(receivedAt))) return undefined;
  return publicSubmissionScore({state: "published", score: best.score, maxScore: best.maxScore}) ? best : undefined;
}

export function submissionTime(value?: string): string {
  if (!value || !Number.isFinite(Date.parse(value))) return "서버 제공 시각 없음";
  return new Intl.DateTimeFormat("ko-KR", { timeZone: "Asia/Seoul", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false }).format(new Date(value)) + " (한국 시간)";
}

export function receiptProgress(state?: string): { label: string; current: boolean; complete: boolean }[] {
  const steps = ["제출 접수", "채점 대기", "채점 중", publicationStep, "결과 공개"];
  const current = steps.indexOf(submissionLabel(state));
  return steps.map((label, index) => ({label, current: index === current, complete: index < current}));
}
