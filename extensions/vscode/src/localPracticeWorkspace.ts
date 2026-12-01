import { lstat, open, readdir, realpath } from "node:fs/promises";
import * as path from "node:path";
import { containsPath, validateExistingAssignment } from "./assignmentWorkspace";
import { isIgnoredDirectoryName, MAX_BUNDLE_FILES } from "./bundle";
import type { LearningCheckpointScope } from "./learningCheckpoint";
import { MAX_LOCAL_PRACTICE_FILES, MAX_LOCAL_PRACTICE_FILE_BYTES, MAX_LOCAL_PRACTICE_SOURCE_BYTES, type LocalPracticeFile } from "./localPractice";

interface PracticeDocument {
  readonly uri: {scheme: string; authority?: string; fsPath: string};
  readonly isDirty: boolean;
  getText(): string;
}

export function practiceDocumentPath(scope: LearningCheckpointScope, uri?: PracticeDocument["uri"]): string | undefined {
  if (!uri || uri.scheme !== scope.scheme || (uri.authority ?? "") !== scope.authority || !containsPath(scope.rootPath, uri.fsPath)) return undefined;
  return path.relative(scope.rootPath, uri.fsPath).split(path.sep).join("/");
}

/** Read only source files for this assignment. Editor buffers can be included without saving or uploading. */
export async function capturePracticeWorkspace(scope: LearningCheckpointScope, documents: readonly PracticeDocument[], guard: () => void) {
  await validateExistingAssignment(scope.rootPath, scope.baseUrl, scope.assignmentId);
  const root = await realpath(scope.rootPath);
  const dirty = new Map(documents.filter(doc => doc.isDirty).map(doc => [practiceDocumentPath(scope, doc.uri), doc]));
  const files: LocalPracticeFile[] = [];
  const nativeSources: string[] = [];
  let bytes = 0, entries = 0;
  const walk = async (directory: string, prefix: string): Promise<void> => {
    guard();
    if (await realpath(directory) !== directory) throw new Error("과제 폴더 경로가 변경되었습니다. 다시 실행하세요.");
    const children = await readdir(directory, {withFileTypes: true});
    if (prefix && children.some(child => child.name.toLowerCase() === ".autograde")) return;
    for (const child of children) {
      guard();
      if (++entries > MAX_BUNDLE_FILES) throw new Error("과제 폴더의 파일이 너무 많습니다. 빌드 파일을 정리하고 다시 실행하세요.");
      if (child.name.startsWith(".") || child.name.includes("\\") || /[:\x00-\x1f\x7f]/.test(child.name) || child.isSymbolicLink()) continue;
      const name = prefix + child.name, location = path.join(directory, child.name);
      if (child.isDirectory()) {
        if (!isIgnoredDirectoryName(child.name)) await walk(location, name + "/");
        continue;
      }
      if (!child.isFile()) continue;
      if (/\.(c|cpp|cc|cxx)$/.test(name)) { nativeSources.push(name); continue; }
      if (!name.endsWith(".py")) continue;
      if (files.length >= MAX_LOCAL_PRACTICE_FILES) throw new Error("Python 소스 파일 수가 로컬 실습 한도를 초과했습니다.");
      const before = await lstat(location);
      if (!before.isFile() || before.nlink !== 1 || await realpath(location) !== location) throw new Error("연결 파일은 실습에 포함할 수 없습니다.");
      if (before.size > MAX_LOCAL_PRACTICE_FILE_BYTES) throw new Error("Python 파일이 로컬 실습 크기 한도를 초과했습니다.");
      const editor = dirty.get(name);
      let content: string;
      if (editor) content = editor.getText();
      else {
        const handle = await open(location, "r");
        try {
          const actual = await handle.stat();
          if (!actual.isFile() || actual.dev !== before.dev || actual.ino !== before.ino || actual.nlink !== 1 || actual.size !== before.size) throw new Error("과제 파일이 변경되었습니다. 다시 실행하세요.");
          const data = Buffer.alloc(actual.size);
          let offset = 0;
          while (offset < data.length) {
            const {bytesRead} = await handle.read(data, offset, data.length - offset, offset);
            if (!bytesRead) throw new Error("과제 파일이 변경되었습니다. 다시 실행하세요.");
            offset += bytesRead;
          }
          const after = await handle.stat();
          if (after.mtimeMs !== before.mtimeMs || after.size !== actual.size) throw new Error("과제 파일이 변경되었습니다. 다시 실행하세요.");
          content = new TextDecoder("utf-8", {fatal: true}).decode(data);
        } finally { await handle.close(); }
      }
      const sourceBytes = Buffer.byteLength(content);
      bytes += sourceBytes;
      if (sourceBytes > MAX_LOCAL_PRACTICE_FILE_BYTES || bytes > MAX_LOCAL_PRACTICE_SOURCE_BYTES) throw new Error("Python 소스가 로컬 실습 크기 한도를 초과했습니다.");
      files.push({path: name, content});
    }
  };
  await walk(root, "");
  await validateExistingAssignment(scope.rootPath, scope.baseUrl, scope.assignmentId);
  guard();
  return {files: files.sort((a, b) => a.path.localeCompare(b.path)), nativeSources};
}
