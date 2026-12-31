import { sha256Hex } from "./bundle";
import { normalizeSubmission } from "./helpers";
import type { SubmissionSummary } from "./types";

export interface SubmissionVersion {
  readonly ordinal?: number;
  readonly id: string;
  readonly assignmentId: string;
  readonly state: string;
  readonly gradingInterrupted?: boolean;
  readonly receivedAt: string;
  readonly sourceDigest: string;
  readonly sourceSize: number;
}

export const HISTORY_PAGE_SIZE = 100;
export interface HistoryPage { readonly page: number; readonly total: number; readonly version: string }
export interface SubmissionHistory {
  submissions: SubmissionVersion[];
  hasMore: boolean;
  pagination?: HistoryPage;
}

function validPage({page, total, version}: HistoryPage): boolean {
  return Number.isSafeInteger(total) && total >= 0 && total <= 999999999 * HISTORY_PAGE_SIZE &&
    Number.isSafeInteger(page) && page >= 1 && page <= Math.max(1, Math.ceil(total / HISTORY_PAGE_SIZE)) &&
    typeof version === "string" && /^[0-9a-f]{64}$/.test(version);
}

export function historyPath(assignmentId: string, cursor?: HistoryPage): string {
  const path = `/v1/assignments/${encodeURIComponent(assignmentId)}/history`;
  if (!cursor) return path;
  if (!validPage(cursor)) throw new Error("제출 기록 페이지를 확인하세요.");
  return `${path}?page=${cursor.page}&version=${cursor.version}`;
}

export function parseSubmissionHistory(payload: unknown, assignmentId: string, cursor?: HistoryPage): SubmissionHistory {
  const value = payload as Record<string, unknown> | null;
  if (!value || !Array.isArray(value.submissions) || value.submissions.length > HISTORY_PAGE_SIZE ||
      typeof value.has_more !== "boolean") throw new Error("제출 기록 응답이 올바르지 않습니다.");
  let pagination: HistoryPage | undefined;
  // A legacy unpaged response can only satisfy the first, unqualified request.
  // Never reinterpret a repeated first page as an older set of receipts.
  if (cursor || "page" in value || "total" in value || "version" in value) {
    const {page, total, version} = value;
    if (typeof page !== "number" || typeof total !== "number" || typeof version !== "string" ||
        !validPage({page, total, version}) || value.limit !== HISTORY_PAGE_SIZE || page !== (cursor?.page ?? 1) ||
        (cursor && (cursor.version !== version || cursor.total !== total)) ||
        value.submissions.length !== Math.min(HISTORY_PAGE_SIZE, total - (page - 1) * HISTORY_PAGE_SIZE) ||
        value.has_more !== (page * HISTORY_PAGE_SIZE < total)) {
      throw new Error("제출 기록의 범위가 일치하지 않습니다. 제출 기록을 다시 여세요.");
    }
    pagination = {page, total, version};
  }
  const newest = pagination ? pagination.total - (pagination.page - 1) * HISTORY_PAGE_SIZE
    : value.has_more ? undefined : value.submissions.length;
  const ids = new Set<string>();
  const submissions = value.submissions.map((row: Record<string, unknown>, index: number) => {
    if (!row || typeof row.submission_id !== "string" || !/^bsub_[A-Za-z0-9_-]+$/.test(row.submission_id) ||
        ids.has(row.submission_id) || row.assignment_id !== assignmentId ||
        typeof row.state !== "string" || typeof row.received_at !== "string" ||
        !Number.isFinite(Date.parse(row.received_at)) || typeof row.source_sha256 !== "string" ||
        !/^sha256:[a-f0-9]{64}$/.test(row.source_sha256) || typeof row.source_size_bytes !== "number" ||
        !Number.isSafeInteger(row.source_size_bytes) || row.source_size_bytes < 1 ||
        row.source_size_bytes > 25 * 1024 * 1024) throw new Error("제출 기록의 과제 또는 파일 정보가 일치하지 않습니다.");
    ids.add(row.submission_id);
    return { id: row.submission_id, assignmentId, state: row.state, receivedAt: row.received_at,
      ordinal: newest === undefined ? undefined : newest - index,
      gradingInterrupted: normalizeSubmission(row)?.gradingInterrupted,
      sourceDigest: row.source_sha256.slice(7), sourceSize: row.source_size_bytes };
  });
  return { submissions, hasMore: value.has_more, pagination };
}

// Download verification uses raw hex. The receipt and result endpoints both
// use the full algorithm-prefixed digest for this same immutable submission.
export function historyReceipt(version: SubmissionVersion): SubmissionSummary {
  return { id: version.id, assignmentId: version.assignmentId, state: version.state, receivedAt: version.receivedAt,
    gradingInterrupted: version.gradingInterrupted, sourceDigest: `sha256:${version.sourceDigest}` };
}

export function verifySubmissionSource(bytes: Uint8Array, version: SubmissionVersion): void {
  if (bytes.byteLength !== version.sourceSize || sha256Hex(bytes) !== version.sourceDigest) {
    throw new Error("복원 파일이 서버 제출 기록의 크기 또는 SHA-256과 일치하지 않습니다.");
  }
}
