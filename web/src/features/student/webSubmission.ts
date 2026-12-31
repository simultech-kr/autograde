import {StudentContractError, unwrap, type CourseData} from "./model.ts";

export type WebReceipt = {
  student_key: string; course_key: string; assignment_id: string;
  submission_id: string; received_at: string; replayed: boolean;
};

export type PythonSource = {name: string; preview: string; source: string; size: number};

export async function readPythonFile(file: File): Promise<PythonSource> {
  if (!/\.py$/i.test(file.name)) throw new Error("Python 소스 파일(.py) 한 개를 선택하세요.");
  if (file.size > 32768) throw new Error("32 KiB를 초과했습니다. 답안 코드만 담은 .py 파일을 선택하세요.");
  const bytes = new Uint8Array(await file.arrayBuffer());
  if (bytes.length !== file.size || bytes.length > 32768) throw new Error("파일을 저장한 뒤 다시 선택하세요.");
  return pythonSource(file.name, bytes);
}

// Only previously validated, unmodified UTF-8 text from this tab. Do not use
// a textarea to rebuild the upload: browsers normalize its line endings.
export function reviewPythonSource(preview: string): PythonSource {
  return pythonSource("main.py", new TextEncoder().encode(preview));
}

function pythonSource(name: string, bytes: Uint8Array): PythonSource {
  let preview: string;
  try { preview = new TextDecoder("utf-8", {fatal:true, ignoreBOM:true}).decode(bytes); }
  catch { throw new Error("파일을 UTF-8로 저장한 뒤 다시 선택하세요."); }
  if (preview.startsWith("\uFEFF")) throw new Error("BOM 없는 UTF-8로 저장한 뒤 다시 선택하세요.");
  if (!preview.trim()) throw new Error("파일이 비어 있습니다. 코드를 작성해 저장한 뒤 다시 선택하세요.");
  if (/[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]/.test(preview)) throw new Error("코드에 제어 문자가 있습니다. 탭과 줄바꿈만 사용할 수 있습니다.");
  // Encode exactly the bytes shown in the preview. Preserve CRLF and indentation.
  const source = btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
  return {name, preview, source, size:bytes.length};
}

// The source is returned only on an explicit POST, never as part of the course
// projection. Do not let a stale response populate a different editor.
export function parseRestoredSource(payload: unknown, student: string, course: string,
                                    assignment: string, submission: string, revision: string): string {
  const row = unwrap(payload) as Record<string, unknown>;
  if (row?.schema_version !== 1 || row.student_key !== student || row.course_key !== course ||
      row.assignment_id !== assignment || row.submission_id !== submission || row.revision !== revision ||
      !/^bsub_[A-Za-z0-9_-]{1,251}$/.test(submission) || !/^[a-f0-9]{64}$/.test(revision)) throw new StudentContractError();
  return decodePythonSource(row.source);
}

export function decodePythonSource(value:unknown):string {
  if (typeof value !== "string" || value.length > Math.ceil(32768 * 4 / 3) ||
      !/^[a-zA-Z0-9_-]+$/.test(value)) throw new StudentContractError();
  try {
    const raw = atob(value.replaceAll("-", "+").replaceAll("_", "/"));
    const parsed = pythonSource("main.py", Uint8Array.from(raw, c => c.charCodeAt(0)));
    if (parsed.source !== value || parsed.size > 32768) throw new StudentContractError();
    return parsed.preview;
  } catch {
    throw new StudentContractError();
  }
}

export function parseWebReceipt(payload: unknown, student: string, course: string, assignment: string): WebReceipt {
  const row = unwrap(payload) as Partial<WebReceipt> & {schema_version?: unknown};
  if (row?.schema_version !== 1 || row.student_key !== student || row.course_key !== course || row.assignment_id !== assignment ||
    typeof row.submission_id !== "string" || !/^bsub_[A-Za-z0-9_-]{1,251}$/.test(row.submission_id) ||
    typeof row.received_at !== "string" || !/^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d+)?Z$/.test(row.received_at) ||
    !Number.isFinite(Date.parse(row.received_at)) || typeof row.replayed !== "boolean") throw new StudentContractError();
  return {student_key:student, course_key:course, assignment_id:assignment, submission_id:row.submission_id,
    received_at:row.received_at, replayed:row.replayed};
}

// A course refresh can lag the POST, or another device can submit a newer version.
// Neither may replace the receipt being followed with an unrelated score.
export function webAttempt(data: CourseData, receipt: WebReceipt) {
  if (receipt.course_key !== data.course.course_key || receipt.student_key !== data.student_key ||
    receipt.assignment_id !== data.assignment_scope) return;
  return [...data.overview.latest, ...data.overview.history].find(row =>
    row.assignment_id === receipt.assignment_id && row.submission_id === receipt.submission_id);
}
