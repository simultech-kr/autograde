import { createHash } from "node:crypto";
import { constants, type BigIntStats } from "node:fs";
import { lstat, open, readdir, realpath } from "node:fs/promises";
import * as path from "node:path";
import { validateExistingAssignment } from "./assignmentWorkspace";
import type { LearningCheckpointScope } from "./learningCheckpoint";
import { MAX_LOCAL_PRACTICE_FILE_BYTES } from "./localPractice";

/** text is editor-ready. digest covers the exact disk bytes, including any BOM and CRs. */
interface PythonSnapshot { text: string; digest: string }

class PythonReadError extends Error {}
const changed = "확인하는 동안 파일이 변경되었습니다. 저장을 마친 뒤 다시 가져오세요.";
const invalidText = "UTF-8로 저장한 Python 텍스트 파일만 가져올 수 있습니다. 파일 인코딩을 확인하세요.";
const linked = "링크나 폴더는 사용할 수 없습니다. 일반 파일과 실제 과제 폴더를 선택하세요.";

function absolutePath(input: string): string {
  // VS Code supplies fsPath in the extension host's native syntax (POSIX under WSL).
  const root = path.parse(input).root;
  if (!path.isAbsolute(input) || /[\x00-\x1f\x7f]/.test(input)
      || input.split(path.sep === "\\" ? /[\\/]/ : "/").includes("..")
      || (process.platform === "win32" && (!/^[A-Za-z]:[\\/]$/.test(root) || input.slice(root.length).includes(":")))) {
    throw new PythonReadError("로컬 실습 환경의 파일 선택 창에서 원본 파일을 다시 선택하세요.");
  }
  return path.resolve(input);
}

function canonicalName(name: string): string {
  // Darwin exposes system temporary folders under both /var and /private/var.
  if (process.platform === "darwin") return name.normalize("NFC").replace(/^\/(var|tmp|etc)\//, "/private/$1/");
  return name;
}

async function plainFile(filename: string): Promise<BigIntStats> {
  const info = await lstat(filename, { bigint: true });
  if (!info.isFile() || info.nlink !== 1n ||
      path.relative(canonicalName(filename), canonicalName(await realpath(filename))) !== "") {
    throw new PythonReadError(linked);
  }
  return info;
}

function unchanged(before: BigIntStats, after: BigIntStats): void {
  if (!after.isFile() || after.nlink !== 1n || before.dev !== after.dev || before.ino !== after.ino
      || before.size !== after.size || before.mtimeNs !== after.mtimeNs || before.ctimeNs !== after.ctimeNs) {
    throw new PythonReadError(changed);
  }
}

async function readSource(filename: string, before: BigIntStats, allowEmpty: boolean): Promise<PythonSnapshot> {
  if (before.size > BigInt(MAX_LOCAL_PRACTICE_FILE_BYTES)) {
    throw new PythonReadError("Python 파일을 512 KiB 이하로 줄인 뒤 다시 가져오세요.");
  }
  // Windows has no O_NOFOLLOW. Check the opened object as well as the name before and after.
  const handle = await open(filename, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0) | (constants.O_NONBLOCK ?? 0));
  const size = Number(before.size), data = Buffer.alloc(size + 1);
  try {
    unchanged(before, await handle.stat({ bigint: true }));
    let offset = 0;
    while (offset < data.length) {
      const { bytesRead } = await handle.read(data, offset, data.length - offset, offset);
      if (!bytesRead) break;
      offset += bytesRead;
    }
    if (offset !== size) throw new PythonReadError(changed);
    unchanged(before, await handle.stat({ bigint: true }));
  } finally { await handle.close(); }
  const bytes = data.subarray(0, size);
  let text: string;
  try { text = new TextDecoder("utf-8", { fatal: true }).decode(bytes).replace(/\r\n?/g, "\n"); }
  catch { throw new PythonReadError(invalidText); }
  if (/[\x00-\x08\x0b\x0e-\x1f\x7f-\x9f]/.test(text)) throw new PythonReadError(invalidText);
  if (!allowEmpty && !text.trim()) throw new PythonReadError("선택한 파일이 비어 있습니다. 연습 코드를 저장한 .py 파일을 선택하세요.");
  return { text, digest: createHash("sha256").update(bytes).digest("hex") };
}

/** Read the single file chosen by the student. Never search Downloads or open sibling files. */
export async function readPythonImport(selectedPath: string): Promise<PythonSnapshot> {
  try {
    const filename = absolutePath(selectedPath);
    if (path.extname(filename).toLowerCase() !== ".py") throw new PythonReadError("Python 코드가 담긴 .py 파일을 선택하세요.");
    const before = await plainFile(filename);
    const source = await readSource(filename, before, false);
    unchanged(before, await plainFile(filename));
    return source;
  } catch (error) {
    if (error instanceof PythonReadError) throw error;
    throw new PythonReadError("선택한 Python 파일을 읽을 수 없습니다. 다운로드가 끝났는지와 읽기 권한을 확인하세요.");
  }
}

async function assignmentMarker(scope: LearningCheckpointScope): Promise<BigIntStats> {
  try {
    const marker = await plainFile(path.join(scope.rootPath, ".autograde", "assignment.json"));
    await validateExistingAssignment(scope.rootPath, scope.baseUrl, scope.assignmentId);
    return marker;
  } catch {
    throw new PythonReadError("현재 과제와 폴더의 과제 정보가 일치하는지 확인할 수 없습니다. 수령한 과제 폴더를 다시 여세요.");
  }
}

/** Only the selected assignment's existing, top-level main.py can be the destination. */
export async function readPythonTarget(scope: LearningCheckpointScope, guard: () => void): Promise<PythonSnapshot> {
  const check = () => {
    try { guard(); }
    catch { throw new PythonReadError("연결된 과제가 변경되었습니다. 현재 과제를 확인하고 다시 가져오세요."); }
  };
  try {
    check();
    if (!(scope.scheme === "file" && !scope.authority) &&
        !(scope.scheme === "vscode-remote" && /^wsl\+[^/\\]+$/i.test(scope.authority))) {
      throw new PythonReadError("로컬 또는 WSL에서 수령한 과제 폴더를 여세요.");
    }
    const root = absolutePath(scope.rootPath);
    const marker = await assignmentMarker(scope);
    // Even on case-insensitive volumes, Main.py is not the server's main.py.
    if (!(await readdir(root)).includes("main.py")) {
      throw new PythonReadError("과제 폴더 최상위에 main.py가 없습니다. 수령한 과제와 파일 이름을 확인하세요.");
    }
    const filename = path.join(root, "main.py");
    const before = await plainFile(filename);
    check();
    const target = await readSource(filename, before, true);
    check();
    unchanged(marker, await assignmentMarker(scope));
    unchanged(before, await plainFile(filename));
    check();
    return target;
  } catch (error) {
    if (error instanceof PythonReadError) throw error;
    throw new PythonReadError("과제 폴더의 main.py를 읽을 수 없습니다. 파일과 읽기 권한을 확인하세요.");
  }
}
