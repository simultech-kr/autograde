import { randomUUID } from "node:crypto";
import type { AutogradeClient } from "./api";
import { awaitingPublication, processingReceipt } from "./learningJourney";
import type { Assignment, SubmissionSummary } from "./types";

/** No archive, credentials, filesystem paths or student identity in this session-only index. */
interface BundleIdentity {
  readonly assignmentId: string;
  readonly bundleSha256: string;
  readonly archiveBytes: number;
  readonly priorId: string | null;
}
export interface ReceiptAttempt extends BundleIdentity {
  readonly origin: string;
  readonly key: string;
  readonly phase: "sending" | "uncertain";
}

export function sameBundle(previous: ReceiptAttempt, bundle: {sha256: string; archive: Uint8Array}): boolean {
  return previous.bundleSha256 === bundle.sha256 && previous.archiveBytes === bundle.archive.byteLength;
}

export class ReceiptChecks {
  private readonly active = new Map<string, ReceiptAttempt>();
  private revision = 0;

  public clear(): void {
    this.active.clear();
    this.revision++;
  }

  /** An assignment list begun before an upload must not replace a newer receipt. */
  public snapshot(): () => boolean {
    const revision = this.revision;
    return () => this.revision === revision;
  }

  public get(origin: string, id: string): ReceiptAttempt | undefined {
    const item = this.active.get(id);
    return item?.origin === origin ? item : undefined;
  }

  public start(origin: string, assignmentId: string, priorId: string | null,
               bundle: {sha256: string; archive: Uint8Array}, reviewed: ReceiptAttempt | undefined): ReceiptAttempt {
    const previous = this.get(origin, assignmentId);
    if (reviewed !== previous || previous?.phase === "sending") {
      throw new Error("앞선 접수 상태가 바뀌었습니다. 접수 여부를 먼저 확인하세요.");
    }
    const item: ReceiptAttempt = previous && sameBundle(previous, bundle)
      ? { ...previous, phase: "sending" }
      : { origin, assignmentId, priorId, key: randomUUID(), phase: "sending",
          bundleSha256: bundle.sha256, archiveBytes: bundle.archive.byteLength };
    this.active.set(assignmentId, item);
    this.revision++;
    return item;
  }

  /** A definite rejection of a later upload cannot disprove an earlier lost acknowledgement. */
  public finish(attempt: ReceiptAttempt, result: "confirmed" | "uncertain" | "rejected",
                previous?: ReceiptAttempt): void {
    if (this.active.get(attempt.assignmentId) !== attempt) return;
    if (result === "uncertain") this.active.set(attempt.assignmentId, { ...attempt, phase: "uncertain" });
    else if (result === "rejected" && previous) this.active.set(attempt.assignmentId, previous);
    else this.active.delete(attempt.assignmentId);
    this.revision++;
  }

  /** Keep keys and source digests out of webviews and command arguments. */
  public project(origin: string, items: readonly Assignment[]): readonly Assignment[] {
    return items.map(item => {
      const phase = this.get(origin, item.id)?.phase;
      if (phase === item.receiptCheck) return item;
      const {receiptCheck: _, ...rest} = item;
      return phase ? {...rest, receiptCheck: phase} : rest;
    });
  }
}

function acknowledged(submission: SubmissionSummary, assignmentId: string): boolean {
  return /^bsub_[a-zA-Z0-9_-]+$/.test(submission.id) && submission.assignmentId === assignmentId
    && Boolean(submission.receivedAt && Number.isFinite(Date.parse(submission.receivedAt)));
}

export function matchesReceipt(submission: SubmissionSummary, request: BundleIdentity): boolean {
  return acknowledged(submission, request.assignmentId) && submission.id !== request.priorId
    && submission.sourceSize === request.archiveBytes && submission.sourceDigest === "sha256:" + request.bundleSha256;
}

/** A web upload and IDE workspace can package the same code differently.
 * Offer a read of the interrupted receipt without claiming identical files
 * or resolving an uncertain request from this session. */
export function reviewableInterruption(assignment: Assignment): SubmissionSummary | undefined {
  const latest = assignment.latestSubmission;
  if (assignment.receiptCheck || latest?.state !== "infra_failed" || latest.gradingInterrupted !== true) return;
  return acknowledged(latest, assignment.id) ? latest : undefined;
}

/** Only a matching, acknowledged server receipt can justify suggesting a read instead of a new upload. */
export function matchingPendingReceipt(assignment: Assignment, bundle: {sha256: string; archive: Uint8Array},
                                       options: {includePublished?: boolean} = {}): SubmissionSummary | undefined {
  const latest = assignment.latestSubmission;
  if (assignment.receiptCheck || !latest) return undefined;
  // The instructor can restart an interrupted grading job on the original receipt.
  const interrupted = latest.state === "infra_failed" && latest.gradingInterrupted === true;
  if (!interrupted && !processingReceipt(latest.state) && !awaitingPublication(latest.state)
    && !(options.includePublished && latest.state === "published")) return undefined;
  return matchesReceipt(latest, {assignmentId: assignment.id, archiveBytes: bundle.archive.byteLength,
    bundleSha256: bundle.sha256, priorId: null}) ? latest : undefined;
}

/**
 * Read only. Even a byte-identical receipt may come from another window. It can
 * be opened as a history entry, never as proof that our idempotency key was used.
 */
export async function findReceiptCandidate(
  client: Pick<AutogradeClient, "getSubmissionHistory" | "getSubmission">,
  attempt: BundleIdentity, current: () => boolean,
): Promise<SubmissionSummary | undefined> {
  if (!current()) return;
  const {submissions, hasMore} = await client.getSubmissionHistory(attempt.assignmentId);
  if (!current() || (hasMore && attempt.priorId === null)) return;
  const stop = attempt.priorId === null ? submissions.length : submissions.findIndex(row => row.id === attempt.priorId);
  if (stop <= 0) return;
  const candidates = submissions.slice(0, stop).filter(row => row.assignmentId === attempt.assignmentId
    && row.sourceDigest === attempt.bundleSha256 && row.sourceSize === attempt.archiveBytes);
  if (candidates.length !== 1) return;
  const [candidate] = candidates;
  if (!candidate) return;
  const receipt = await client.getSubmission(candidate.id);
  if (!current() || receipt.id !== candidate.id || receipt.receivedAt !== candidate.receivedAt
      || !matchesReceipt(receipt, attempt)) return;
  return receipt;
}
