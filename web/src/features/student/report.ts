import {StudentContractError, coursePath, unwrap} from "./model.ts";
import {allowedStudentPath, StudentApiError} from "./client.ts";

export type ReportScope = {student:string; course:string; assignment:string};
export type Submission = {
  submission_id:string; version:number; received_at:string; score:number | null; max_score:number | null;
};
export type BrowserRun = {kind:"browser"; source:string; stdin:string; stdout:string};
export type OfficialRun = Submission & {kind:"submission"; source:string};
export type Evidence = BrowserRun | OfficialRun;
export type Block = {
  id:string; title:string; prompt:string; required:boolean; markdown:string; evidence:Evidence | null;
};
export type Report = {
  title:string; editable:boolean; template_version:number; head:string; commit:string;
  blocks:Block[]; history:{commit:string; saved_at:string; version:number}[]; submissions:Submission[];
};

export function reportPath({course,assignment}: ReportScope) {
  const path = coursePath(course) + "/assignments/" + assignment + "/report";
  if (!allowedStudentPath(path)) throw new StudentContractError();
  return path;
}

const bytes = (text:string) => new TextEncoder().encode(text).length;
const check: (ok:unknown) => asserts ok = ok => { if (!ok) throw new StudentContractError(); };
const positive = (value:unknown) => Number.isSafeInteger(value) && Number(value) > 0;
const hash = (value:string) => typeof value === "string" && /^[0-9a-f]{40}$/.test(value);
const text = (value:unknown, limit:number) => typeof value === "string" && bytes(value) <= limit;
const date = (value:unknown) => typeof value === "string" && Number.isFinite(Date.parse(value));
const validSubmission = (s:Submission) => s && positive(s.version) && date(s.received_at) &&
  typeof s.submission_id === "string" && /^[a-zA-Z0-9_-]{1,256}$/.test(s.submission_id) &&
  [s.score,s.max_score].every(value => value === null || Number.isFinite(value));
const validRun = (run:Evidence) => run && text(run.source,32768) && (run.kind === "submission"
  ? validSubmission(run) : run.kind === "browser" && text(run.stdin,4096) && text(run.stdout,4096));

function scoped(payload:unknown, scope:ReportScope) {
  const row = unwrap(payload) as Record<string, unknown>;
  check(row && row.student_key === scope.student && row.course_key === scope.course && row.assignment_id === scope.assignment);
  return row;
}

export function parseSource(payload:unknown, scope:ReportScope, id:string): OfficialRun {
  const run = scoped(payload,scope).evidence as OfficialRun;
  check(validRun(run) && run.kind === "submission" && run.submission_id === id);
  return run;
}

export function parseReport(payload:unknown, scope:ReportScope, commit?:string): Report {
  const row = scoped(payload, scope);
  const report = row as Report;
  check(row.schema_version === 1 && positive(report.template_version) && text(report.title,2048) &&
    typeof report.editable === "boolean" && (report.head === "" || hash(report.head)) &&
    report.commit === (commit ?? report.head) && (!commit || hash(commit)));
  const {blocks,history,submissions} = report;
  check(Array.isArray(history) && history.length <= 100 && history.every(h => h && hash(h.commit) && date(h.saved_at) && positive(h.version)) &&
    (history[0]?.commit ?? "") === report.head && new Set(history.map(h => h.commit)).size === history.length);
  check(Array.isArray(submissions) && submissions.length <= 100 && submissions.every(validSubmission));
  check(Array.isArray(blocks) && blocks.length && blocks.length <= 20 && blocks.every(block => block &&
    typeof block.id === "string" && /^[a-zA-Z0-9_-]{1,128}$/.test(block.id) && text(block.title,512) &&
    typeof block.required === "boolean" && text(block.prompt,8192) && text(block.markdown,8192) &&
    (block.evidence === null || validRun(block.evidence))) &&
    new Set(blocks.map(b => b.id)).size === blocks.length && blocks.filter(b => b.evidence).length <= 4);
  return report;
}

// Send only the reference for an official submission. The server owns its grade and main.py.
export function reportJSON(blocks:Block[]) {
  return JSON.stringify(blocks.map(({id,title,prompt,required,markdown,evidence}) => ({
    id,title,prompt,required,markdown,
    evidence:evidence?.kind === "submission" ? {kind:"submission",submission_id:evidence.submission_id} :
      evidence ? {kind:"browser",source:evidence.source,stdin:evidence.stdin,stdout:evidence.stdout} : null,
  })));
}
export const extraBlock = (id:string) => /^extra_[0-9a-f]{32}$/.test(id);
export function newBlock():Block {
  const id = Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2,"0")).join("");
  return {id:"extra_"+id,title:"추가 기록",required:false,prompt:"",markdown:"",evidence:null};
}
export function reportIssue(blocks:Block[]) {
  for (const [index,block] of blocks.entries()) {
    if (!block.title.trim() || [...block.title].length > 80) return (index+1)+"번 제목을 1~80자로 작성하세요.";
    if (bytes(block.markdown) > 8192) return (index+1)+"번 본문을 8 KiB 이하로 줄이세요.";
    if (block.evidence && !validRun(block.evidence)) return (index+1)+"번 코드와 입출력 크기를 확인하세요.";
  }
  if (blocks.filter(b => b.evidence).length > 4) return "근거는 보고서당 4개까지 연결할 수 있습니다.";
  if (bytes(reportJSON(blocks)) > 48128) return "보고서 전체가 47 KiB를 넘었습니다. 본문을 줄이거나 실행 근거를 해제하세요.";
  return "";
}
export function encodedBlocks(blocks:Block[]) {
  const data = new TextEncoder().encode(reportJSON(blocks));
  check(data.length <= 48128);
  return btoa(String.fromCharCode(...data)).replaceAll("+","-").replaceAll("/","_").replace(/=+$/,"");
}

export async function reportArchive(scope:ReportScope, csrf:string, commit:string, signal:AbortSignal) {
  check(hash(commit));
  const response = await fetch(reportPath(scope), {method:"POST", mode:"same-origin", credentials:"same-origin",
    redirect:"error", cache:"no-store", signal:AbortSignal.any([signal,AbortSignal.timeout(30000)]),
    body:new URLSearchParams({action:"export",csrf,commit})});
  if (!response.ok) throw new StudentApiError(response.status, "report_export", "기록을 내려받지 못했습니다. 잠시 후 다시 시도하세요.");
  check(response.headers.get("Content-Type")?.split(";")[0].trim() === "application/zip");
  const zip = await response.blob();
  const signature = new Uint8Array(await zip.slice(0,4).arrayBuffer());
  check(signature.join() === "80,75,3,4");
  return zip;
}
