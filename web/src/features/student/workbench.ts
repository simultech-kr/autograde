import {courseKey, guidanceSummary, StudentContractError, unwrap, validScore, type GuidanceSummary, type Receipt} from "./model.ts";
import {StudentApiError} from "./client.ts";

export type MaterialItem = {
  id: string; kind: "material" | "exam"; title: string; filename: string | null; format: "pdf" | "zip";
  size_bytes: number | null; updated_at: string; opens_at: string; closes_at: string;
  availability: "open" | "scheduled" | "closed"; revision: number; file_revision: number; edition: number;
  instructions: string; change_note: string; requested: boolean; download_path: string | null;
};
export type MaterialCatalog = {items: MaterialItem[]; truncated: boolean; total?: number; page?: number; page_size?: number};
export type FeedbackCriterion = {
  key: string; title: string; score: number | null; max_score: number | null;
  status?: "passed" | "partial" | "failed" | "blocked"; feedback: string; hint: string; location?: string;
};
export type SubmissionFeedback = {
  submission_id: string; assignment_id: string; published_at: string; feedback_available: boolean; source_sha256?: string;
  score: number | null; max_score: number | null; criteria: FeedbackCriterion[]; diagnostics: {message: string; location?: string}[];
};
const record = (value: unknown): Record<string, unknown> => {
  if (!value || typeof value !== "object" || Array.isArray(value)) throw new StudentContractError();
  return value as Record<string, unknown>;
};
const text = (value: unknown, max = 16000): string => {
  if (typeof value !== "string" || value.length > max || /[\u0000-\u0008\u000b\u000c\u000e-\u001f]/.test(value)) throw new StudentContractError();
  return value;
};
const optionalText = (value: unknown, max = 16000) => value === undefined || value === null ? "" : text(value, max);
const identifier = (value: unknown): string => {const id = text(value, 256); if (!/^[A-Za-z0-9_-]+$/.test(id)) throw new StudentContractError(); return id;};
const date = (value: unknown): string => {const result = text(value, 80); if (!Number.isFinite(Date.parse(result))) throw new StudentContractError(); return result;};
const bool = (value: unknown) => {if (typeof value !== "boolean") throw new StudentContractError(); return value;};
const positive = (value: unknown) => {if (!Number.isSafeInteger(value) || Number(value) < 1) throw new StudentContractError(); return Number(value);};
const score = (value: unknown): number | null => {if (value === undefined || value === null) return null; if (typeof value !== "number" || !Number.isFinite(value) || value < 0) throw new StudentContractError(); return value;};

export function materialDownloadPath(course: string, kind: MaterialItem["kind"], id: string): string {
  const segment = kind === "material" ? "materials" : "exam-papers";
  if (!(kind === "material" ? /^mat_[A-Za-z0-9_-]+$/ : /^ep_[A-Za-z0-9_-]+$/).test(id)) throw new StudentContractError();
  return `/student/api/course/${courseKey(course)}/${segment}/${identifier(id)}/download`;
}

export function parseMaterialCatalog(value: unknown, course: string): MaterialCatalog | undefined {
  if (value === undefined) return undefined;
  const catalog = record(value), seen = new Set<string>();
  if (!Array.isArray(catalog.items) || catalog.items.length > 1000) throw new StudentContractError();
  const truncated = bool(catalog.truncated);
  const pagination: Pick<MaterialCatalog, "total" | "page" | "page_size"> = {};
  if (catalog.total !== undefined || catalog.page !== undefined || catalog.page_size !== undefined) {
    const total = Number(catalog.total), page = positive(catalog.page), size = positive(catalog.page_size);
    if (!Number.isSafeInteger(catalog.total) || total < 0 || size > 200 ||
        page > Math.max(1, Math.ceil(total / size)) || truncated !== (page * size < total) ||
        catalog.items.length !== Math.min(size, total - (page - 1) * size)) throw new StudentContractError();
    Object.assign(pagination, {total, page, page_size:size});
  }
  return {...pagination, truncated, items: catalog.items.map(raw => {
    const item = record(raw), id = identifier(item.id), kind = text(item.kind), availability = text(item.availability), format = text(item.format);
    if (!["material", "exam"].includes(kind) || !["open", "scheduled", "closed"].includes(availability) || !["pdf", "zip"].includes(format) || kind === "exam" && format !== "pdf" || seen.has(id)) throw new StudentContractError();
    seen.add(id);
    const expected = materialDownloadPath(course, kind as MaterialItem["kind"], id);
    const filename = item.filename === null ? null : text(item.filename, 255);
    if (filename !== null && (!filename.trim() || /[\\/\u0000-\u001f\u007f]/.test(filename) || filename === "." || filename === "..")) throw new StudentContractError();
    const size_bytes = item.size_bytes === null ? null : positive(item.size_bytes);
    const cap = (kind === "exam" ? 10 : 25) * 1024 * 1024;
    if (size_bytes !== null && size_bytes > cap) throw new StudentContractError();
    if (availability === "open" ? item.download_path !== expected || filename === null || size_bytes === null : item.download_path !== null || filename !== null || size_bytes !== null) throw new StudentContractError();
    return {id, kind: kind as MaterialItem["kind"], title: text(item.title, 1000), filename, format: format as MaterialItem["format"], size_bytes,
      updated_at: date(item.updated_at), opens_at: date(item.opens_at), closes_at: date(item.closes_at), availability: availability as MaterialItem["availability"],
      revision: positive(item.revision), file_revision: positive(item.file_revision), edition: positive(item.edition),
      instructions: optionalText(item.instructions), change_note: optionalText(item.change_note), requested: bool(item.requested), download_path: availability === "open" ? expected : null};
  })};
}

export function parseMaterialSearch(value: unknown, course: string, student: string): MaterialCatalog {
  const result = record(unwrap(value));
  if (result.course_key !== course || result.student_key !== student) throw new StudentContractError();
  const page = parseMaterialCatalog(result, course);
  if (!page?.page) throw new StudentContractError();
  return page;
}

export function feedbackPath(course: string, submission: string) {return `/student/api/course/${courseKey(course)}/submissions/${identifier(submission)}`;}

export type Guidance = GuidanceSummary & { message: string; version: number; received_at: string };
export type GuidanceTarget = {
  course: string; student: string; assignment: string; submission: string; revision: number;
  receipt?: Receipt; earlierThan?: number;
};

// The ordinary rubric reader discards instructor text. Only an explicit
// request for this receipt may put the comment in a mounted panel.
export function parseGuidance(value: unknown, target: GuidanceTarget, ack?: Guidance): Guidance | null {
  const envelope = record(unwrap(value));
  const {course, student, assignment, submission, receipt, earlierThan} = target;
  if (envelope.course_key !== course || envelope.student_key !== student ||
      envelope.assignment_id !== assignment || envelope.submission_id !== submission) throw new StudentContractError();
  if (!ack) {
    const details = parseSubmissionFeedback(value, course, student, submission, assignment);
    if (!details.feedback_available || envelope.instructor_guidance == null) return null;
    if (!validScore(details.score, details.max_score) || (receipt && (
        details.score !== receipt.score || details.max_score !== receipt.max_score ||
        details.published_at !== receipt.published_at ||
        (details.source_sha256 != null && details.source_sha256 !== receipt.code_version)))) throw new StudentContractError();
  }
  const item = record(envelope.instructor_guidance), message = text(item.message, 2000);
  const note = {...guidanceSummary(item), version:positive(item.version), received_at:date(item.received_at), message};
  if (!message.trim() || Array.from(message).length > 1000 || note.revision < target.revision ||
      (receipt && (note.version !== receipt.version || note.received_at !== receipt.received_at)) ||
      (earlierThan !== undefined && note.version >= earlierThan) ||
      (ack && (!note.acknowledged_at || note.revision !== ack.revision || note.message !== ack.message ||
        note.version !== ack.version || note.received_at !== ack.received_at || note.updated_at !== ack.updated_at))) {
    throw new StudentContractError();
  }
  return note;
}
function location(item: Record<string, unknown>): string | undefined {
  if (item.path === undefined || item.path === null) return undefined;
  const path = text(item.path, 512);
  // Locations are display-only relative source paths, never links to a host path.
  if (!path || path.startsWith("/") || /[\\:\u0000-\u001f\u007f\u202a-\u202e\u2066-\u2069]/.test(path) || path.split("/").some(part => !part || part === "." || part === "..")) return undefined;
  const line = Number.isSafeInteger(item.line) && Number(item.line) > 0 && Number(item.line) <= 10000000 ? Number(item.line) : null;
  const column = line && Number.isSafeInteger(item.column) && Number(item.column) > 0 && Number(item.column) <= 10000000 ? Number(item.column) : null;
  return `${path}${line ? `:${line}${column ? `:${column}` : ""}` : ""}`;
}
export function parseSubmissionFeedback(value: unknown, course: string, student: string, submission: string, assignment: string): SubmissionFeedback {
  const envelope = record(unwrap(value)), result = record(envelope.result), available = bool(envelope.feedback_available);
  if (envelope.course_key !== courseKey(course) || envelope.student_key !== student || envelope.submission_id !== submission || envelope.assignment_id !== assignment || result.submission_id !== submission || result.state !== "published") throw new StudentContractError();
  const rubric = record(result.rubric), diagnostics = result.diagnostics;
  if (Object.keys(rubric).length > 1000 || !Array.isArray(diagnostics) || diagnostics.length > 1000 || !available && (Object.keys(rubric).length || diagnostics.length)) throw new StudentContractError();
  const titles: Record<string, string> = {compile:"컴파일", execution:"프로그램 실행", output:"출력 결과", correctness:"정확성"};
  return {submission_id: identifier(submission), assignment_id: identifier(assignment), published_at: date(result.published_at), feedback_available: available,
    source_sha256: result.source_sha256 == null ? undefined : text(result.source_sha256, 128),
    score: score(result.score), max_score: score(result.max_score), criteria: Object.entries(rubric).map(([key, raw], index) => {
      const item = record(raw), status = item.status;
      if (status !== undefined && !["passed", "partial", "failed", "blocked"].includes(String(status))) throw new StudentContractError();
      const supplied = optionalText(item.title, 1000).trim();
      const name = /^(?:case|test)[_-](\d+)$/i.exec(supplied || key);
      const title = name ? `평가 항목 ${name[1]}` : supplied && supplied !== key ? supplied :
        Object.hasOwn(titles, key) ? titles[key] : /^[A-Za-z0-9_-]+$/.test(key) ? `평가 항목 ${index + 1}` : key;
      return {key: text(key, 256), title, score: score(item.score), max_score: score(item.max_score),
        status: status as FeedbackCriterion["status"], feedback: optionalText(item.feedback), hint: optionalText(item.hint), location: location(item)};
    }), diagnostics: diagnostics.map(raw => {const item = record(raw); return {message: text(item.message), location: location(item)};})};
}

export function criterionVerdict(item: FeedbackCriterion) {
  const comparable = validScore(item.score, item.max_score);
  const status = item.status === "blocked" ? "blocked" : item.status === "failed" || item.status === "partial" ? item.status : comparable ? item.score === item.max_score ? "passed" : item.score! > 0 ? "partial" : "failed" : item.status === "passed" && item.score === null && item.max_score === null ? "passed" : "unknown";
  const mismatch = comparable && (item.status === "passed" && item.score !== item.max_score || item.status === "partial" && (item.score === 0 || item.score === item.max_score) || (item.status === "failed" || item.status === "blocked") && item.score !== 0);
  const labels = {passed:"충족", partial:"부분 충족 · 수정 필요", failed:"수정 필요", blocked:"선행 단계 해결 후 재검사", unknown:"판정 없음"};
  return {status, label: labels[status] + (mismatch ? " · 점수·판정 확인 필요" : ""), mismatch, needsWork: status === "failed" || status === "partial", rank: {failed:0, partial:0, blocked:1, unknown:2, passed:3}[status]};
}

export function fileSize(bytes: number | null) {
  if (bytes === null) return "크기 미공개";
  if (bytes >= 1024 * 1024) return `${(bytes / 1024 / 1024).toLocaleString("ko-KR", {maximumFractionDigits:1})} MB`;
  if (bytes >= 1024) return `${(bytes / 1024).toLocaleString("ko-KR", {maximumFractionDigits:1})} KB`;
  return `${bytes.toLocaleString("ko-KR")} B`;
}

/** A bounded, same-origin POST keeps download errors inside the learning page. */
export async function fetchMaterial(item: MaterialItem, course: string, csrf: string, signal: AbortSignal, fetcher: typeof fetch = fetch): Promise<Blob> {
  if (signal.aborted) throw new StudentApiError(0,"download_cancelled","다운로드가 중단되었습니다. 다시 시도하세요.");
  if (item.availability !== "open" || item.download_path !== materialDownloadPath(course, item.kind, item.id) || !item.filename || !item.size_bytes) throw new StudentContractError();
  const response = await fetcher(item.download_path, {method:"POST", credentials:"same-origin", cache:"no-store", redirect:"error", signal,
    headers:{Accept:"application/pdf, application/zip, application/json", "Content-Type":"application/x-www-form-urlencoded;charset=UTF-8"},
    body:new URLSearchParams({csrf, revision:String(item.revision), file_revision:String(item.file_revision)}).toString()});
  if (!response.ok) {
    const messages: Record<number,string> = {401:"로그인이 만료되었습니다. 다시 로그인한 뒤 다운로드하세요.",403:"배포 기간이나 수강 상태가 변경되었습니다. 목록을 새로고침해 주세요.",404:"이 자료를 더 이상 받을 수 없습니다. 교수자에게 배정 여부를 확인하세요.",409:"자료가 수정되었습니다. 목록을 새로고침한 뒤 최신 파일을 받으세요."};
    throw new StudentApiError(response.status,"download_failed",messages[response.status] || "자료를 내려받지 못했습니다. 잠시 후 다시 시도하세요.");
  }
  const cap = (item.kind === "exam" ? 10 : 25) * 1024 * 1024;
  return readDownload(response, signal, item.format === "pdf" ? "application/pdf" : "application/zip", cap, {expected:item.size_bytes});
}

class PracticeBodyInterrupted extends Error {}

// The browser builds the path from the current assignment. Never accept a
// download URL, filename or executable HTML from an assignment field.
export async function fetchPracticeZip(course: string, assignmentId: string, csrf: string, signal: AbortSignal, fetcher: typeof fetch = fetch): Promise<Blob> {
  signal.throwIfAborted();
  const path = `/student/api/course/${courseKey(course)}/assignments/${identifier(assignmentId)}/practice.zip`;
  const body = new URLSearchParams({csrf}).toString();
  let lastRequestId: string | null = null;
  // Only a broken 200 body can restart this read-only POST. Never combine
  // partial bytes or repeat a request that failed before returning headers.
  for (let attempt = 0; attempt < 2; attempt++) {
    signal.throwIfAborted();
    const response = await fetcher(path, {method:"POST", mode:"same-origin", credentials:"same-origin", cache:"no-store", redirect:"error", signal,
      headers:{Accept:"application/zip, application/json", "Content-Type":"application/x-www-form-urlencoded;charset=UTF-8"}, body});
    signal.throwIfAborted();
    try {
      return await readPracticeZip(response, signal);
    } catch (error) {
      signal.throwIfAborted();
      if (!(error instanceof PracticeBodyInterrupted)) throw error;
      // Never fall back to an earlier attempt's ID if the final response lacks one.
      lastRequestId = response.headers.get("X-Request-ID");
    }
  }
  const help = lastRequestId && /^[a-f0-9]{32}$/.test(lastRequestId)
    ? ` 문제가 계속되면 교수자에게 다음 요청 ID를 알려 주세요. ${lastRequestId}` : "";
  throw new StudentApiError(0, "practice_download_interrupted",
    "연습 ZIP 다운로드가 중단되었습니다. 연결을 확인하고 다시 시도하세요." + help);
}

async function readPracticeZip(response: Response, signal: AbortSignal) {
  if (response.redirected) throw new StudentContractError();
  if (response.status !== 200) {
    const busy = "연습 ZIP을 준비하는 요청이 많습니다. 잠시 후 다시 시도하세요.";
    if (response.status === 503) {
      // A missing lab template needs instructor intervention. Only trust the
      // known error codes, never a proxy page or a server diagnostic string.
      let code: unknown;
      try {
        const body = await readDownload(response, signal, "application/json", 4096);
        const payload = record(JSON.parse(await body.text()));
        if (payload.ok === false) code = record(payload.error).code;
      } catch { /* Fall back to the generic service message. */ }
      signal.throwIfAborted();
      if (code === "practice_unavailable")
        throw new StudentApiError(503, code, "이 과제의 연습 ZIP을 만들 수 없습니다. 교수자에게 과제명과 함께 실습 파일 확인을 요청하세요.");
      if (code === "lab_busy") throw new StudentApiError(503, code, busy);
    }
    const messages: Record<number,string> = {
      401:"로그인이 만료되었습니다. 다시 로그인한 뒤 연습 ZIP을 받으세요.",
      403:"수강 권한이나 로그인 상태가 바뀌었습니다. 상태를 새로고침해 주세요.",
      404:"이 과제의 연습 ZIP을 더 이상 받을 수 없습니다. 공개 여부와 마감 시간을 확인하세요.",
      409:"과제 내용이 바뀌었습니다. 상태를 새로고침한 뒤 최신 연습 ZIP을 받으세요.",
      429:busy, 503:"연습 ZIP을 받을 수 없습니다. 잠시 후 다시 시도하고 문제가 계속되면 교수자에게 알려 주세요.",
    };
    throw new StudentApiError(response.status,"practice_download_failed",messages[response.status] || "연습 ZIP을 받지 못했습니다. 잠시 후 다시 시도하세요.");
  }
  const blob = await readDownload(response, signal, "application/zip", 16 * 1024 * 1024 - 1, {practice:true});
  // The ZIP prefix has already been checked during streaming. Our archive has no comment.
  if (await blob.slice(-22,-18).text() !== "PK\x05\x06") throw new StudentContractError();
  signal.throwIfAborted();
  return blob;
}

const sha256 = /^sha256:[a-f0-9]{64}$/;

export function hasSourceReceipt(receipt: Receipt) {
  return /^bsub_[A-Za-z0-9_-]{1,251}$/.test(receipt.submission_id) &&
    /^[A-Za-z0-9_-]{1,256}$/.test(receipt.assignment_id) && sha256.test(receipt.code_version) &&
    Number.isSafeInteger(receipt.version) && receipt.version > 0;
}

// The source digest identifies the original submission. The ZIP is newly
// packaged, so its bytes must match a separate checksum from the same response.
export async function fetchSubmittedZip(course: string, csrf: string, receipt: Receipt, signal: AbortSignal,
                                       fetcher: typeof fetch = fetch) {
  signal.throwIfAborted();
  if (!csrf || !hasSourceReceipt(receipt)) throw new StudentContractError();
  if (!globalThis.crypto?.subtle) throw new StudentApiError(0, "verification_unavailable",
    "이 연결에서는 파일을 검증할 수 없습니다. HTTPS 학생 포털에서 다시 시도하세요.");
  const path = feedbackPath(course, receipt.submission_id) + "/source";
  const filename = `submission-v${receipt.version}-${receipt.submission_id}.zip`;
  const response = await fetcher(path, {method:"POST", mode:"same-origin", credentials:"same-origin",
    cache:"no-store", redirect:"error", referrerPolicy:"same-origin", signal,
    headers:{Accept:"application/zip, application/json", "Content-Type":"application/x-www-form-urlencoded;charset=UTF-8"},
    body:new URLSearchParams({csrf, assignment_id:receipt.assignment_id, code_version:receipt.code_version}).toString()});
  if (response.status !== 200) {
    await response.body?.cancel().catch(()=>{});
    signal.throwIfAborted();
    const hints: Record<number,string> = {
      401:"로그인이 만료되었습니다. 다시 로그인하세요.",
      403:"로그인과 수강 권한을 다시 확인하세요.",
      404:"현재 이 제출본을 받을 수 없습니다. 수업과 과제의 공개 상태를 확인하세요.",
      409:"제출 기록이 변경되었습니다. 상태를 새로고침하고 버전을 다시 선택하세요.",
      413:"제출본이 웹 다운로드 한도인 25 MiB를 넘습니다. 교수자에게 문의하세요.",
      429:"다운로드 요청이 많습니다. 잠시 후 다시 시도하세요.",
      503:"서버에서 제출본을 준비하지 못했습니다. 다시 시도하고 문제가 계속되면 교수자에게 알려 주세요.",
    };
    throw new StudentApiError(response.status, "source_download_failed",
      hints[response.status] || "제출 코드를 받지 못했습니다. 잠시 후 다시 시도하세요.");
  }
  const headers = response.headers, digest = headers.get("X-Autograde-SHA256") || "";
  if (!headers.has("Content-Length") || !sha256.test(digest) ||
      headers.get("X-Autograde-Submission") !== receipt.submission_id ||
      headers.get("X-Autograde-Source") !== receipt.code_version ||
      headers.get("Content-Disposition") !== 'attachment; filename="' + filename + '"') {
    await response.body?.cancel().catch(()=>{});
    throw new StudentContractError();
  }
  const blob = await readDownload(response, signal, "application/zip", 25 * 1024 * 1024);
  if (await blob.slice(0,4).text() !== "PK\x03\x04" || await blob.slice(-22,-18).text() !== "PK\x05\x06")
    throw new StudentContractError();
  signal.throwIfAborted();
  const hash = await crypto.subtle.digest("SHA-256", await blob.arrayBuffer());
  signal.throwIfAborted();
  if ("sha256:" + Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2,"0")).join("") !== digest)
    throw new StudentContractError();
  return {filename, blob};
}

async function readDownload(response: Response, signal: AbortSignal, mime: string, cap: number,
                            {expected, practice}: {expected?: number; practice?: true} = {}) {
  if (response.headers.get("Content-Type")?.split(";")[0].trim().toLowerCase() !== mime) throw new StudentContractError();
  const advertised = response.headers.get("Content-Length");
  if (advertised !== null) {
    if (!/^[1-9]\d*$/.test(advertised) || Number(advertised) > cap ||
        expected !== undefined && Number(advertised) !== expected) throw new StudentContractError();
    expected = Number(advertised);
  }
  // Even the markers we check need four header bytes and the 22-byte ZIP footer.
  if (practice && expected !== undefined && expected < 4 + 22) throw new StudentContractError();
  const reader = response.body?.getReader();
  if (!reader) throw new StudentContractError();
  const chunks: Uint8Array<ArrayBuffer>[] = []; let received = 0;
  try {
    while (true) {
      const {value, done} = await reader.read().catch(error => {
        if (practice && error instanceof TypeError && !signal.aborted) throw new PracticeBodyInterrupted();
        throw error;
      });
      if (done) break;
      if (practice) {
        // A bad header is a format error even if the transfer then breaks.
        if (!(value instanceof Uint8Array)) throw new StudentContractError();
        for (let i = 0; i < value.length && received + i < 4; i++) {
          if (value[i] !== "PK\x03\x04".charCodeAt(received + i)) throw new StudentContractError();
        }
      }
      received += value.length;
      if (signal.aborted || received > cap || expected !== undefined && received > expected) throw new StudentContractError();
      chunks.push(new Uint8Array(value));
    }
  } catch (error) {await reader.cancel().catch(()=>{}); throw error;} finally {reader.releaseLock();}
  if (practice && !signal.aborted && expected !== undefined && received < expected) throw new PracticeBodyInterrupted();
  if (!received || signal.aborted || expected !== undefined && received !== expected) throw new StudentContractError();
  return new Blob(chunks, {type:mime});
}
