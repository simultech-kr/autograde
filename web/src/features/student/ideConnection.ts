import { courseKey, StudentContractError, unwrap } from "./model.ts";

export type IdeConnection = {
  schema_version: 1;
  course_key: string;
  student_key: string;
  session_count: number;
  approval_count: number;
  claim_count: number;
  connected_at: string | null;
  last_seen_at: string | null;
  review: string | null;
  disconnected: boolean;
};

function count(value: unknown): number {
  if (typeof value !== "number" || !Number.isSafeInteger(value) || value < 0) throw new StudentContractError();
  return value;
}

function timestamp(value: unknown): string | null {
  if (value === null) return null;
  // Python emits UTC with up to six fractional digits. Date.parse alone also
  // accepts local times and silently rolls e.g. February 30 into March.
  if (typeof value !== "string" || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?Z$/.test(value) ||
      !Number.isFinite(Date.parse(value)) || new Date(value).toISOString().slice(0, 19) !== value.slice(0, 19))
    throw new StudentContractError();
  return value;
}

export function parseIdeConnection(value: unknown, course: string, student: string, disconnected: boolean): IdeConnection {
  const body = unwrap(value);
  if (!body || typeof body !== "object" || Array.isArray(body)) throw new StudentContractError();
  const row = body as Record<string, unknown>;
  if (row.schema_version !== 1 || courseKey(row.course_key) !== course ||
      row.student_key !== student || !/^\d{4,20}$/.test(student) ||
      typeof row.disconnected !== "boolean" || row.disconnected !== disconnected) throw new StudentContractError();

  const session_count = count(row.session_count), approval_count = count(row.approval_count), claim_count = count(row.claim_count);
  const connected_at = timestamp(row.connected_at), last_seen_at = timestamp(row.last_seen_at);
  const pending = session_count > 0 || approval_count > 0 || claim_count > 0;
  const review = row.review;
  if ((session_count > 0) !== (connected_at !== null) || (!session_count && last_seen_at !== null) ||
      (review !== null && (typeof review !== "string" || !/^\d{1,16}\.[a-f0-9]{64}$/.test(review))) ||
      pending !== (review !== null) || (disconnected && pending)) throw new StudentContractError();

  return {schema_version: 1, course_key: course, student_key: student, session_count, approval_count, claim_count,
    connected_at, last_seen_at, review, disconnected};
}
