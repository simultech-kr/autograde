import {studentRequest} from "./client.ts";
import {coursePath, practiceDraftInfo, StudentContractError, unwrap, type PracticeDraftInfo} from "./model.ts";
import {decodePythonSource, reviewPythonSource} from "./webSubmission.ts";

export type DraftScope = {student:string; course:string; assignment:string; csrf:string; revision:string};
export type DraftAction = "status" | "save" | "restore" | "delete";

// Use the version seen in the panel. A background course refresh must never
// silently authorize a replacement or deletion of a subsequently saved copy.
export async function requestDraft(scope:DraftScope, action:DraftAction, saved:PracticeDraftInfo|null,
                                   signal:AbortSignal, code?:string) {
  const {course,assignment,csrf,revision,student} = scope;
  const path = coursePath(course) + "/assignments/" + assignment + "/practice-draft";
  if (!/^[A-Za-z0-9_-]{1,256}$/.test(assignment) || !/^[0-9a-f]{64}$/.test(revision) || !student || !csrf ||
      ((action === "restore" || action === "delete") && !saved) ||
      (action === "save") !== (code !== undefined)) throw new StudentContractError();
  const form:Record<string,string> = {action,csrf,revision};
  if (action !== "status") form.version = saved?.version ?? "none";
  if (action === "save") form.source = reviewPythonSource(code!).source;
  const response = await studentRequest(path, form, signal);
  signal.throwIfAborted();
  const row = unwrap(response) as Record<string,unknown>;
  if (row?.schema_version !== 1 || row.student_key !== student || row.course_key !== course ||
      row.assignment_id !== assignment || row.revision !== revision ||
      (action !== "restore" && "source" in row)) throw new StudentContractError();
  const head = practiceDraftInfo(row.practice_draft);
  if (head === undefined || (action === "save" && (!head || head.version === saved?.version)) || (action === "delete" && head) ||
      (action === "restore" && (!head || head.version !== saved?.version || head.saved_at !== saved.saved_at)))
    throw new StudentContractError();
  return {head, code:action === "restore" ? decodePythonSource(row.source) : undefined};
}
