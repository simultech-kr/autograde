import { type ChildProcess, fork } from "node:child_process";
import { isUtf8 } from "node:buffer";
import * as path from "node:path";

export const MAX_LOCAL_PRACTICE_FILES = 128;
export const MAX_LOCAL_PRACTICE_FILE_BYTES = 512 * 1024;
export const MAX_LOCAL_PRACTICE_SOURCE_BYTES = 2 * 1024 * 1024;
export const MAX_LOCAL_PRACTICE_STDIN_BYTES = 64 * 1024;
export const MAX_LOCAL_PRACTICE_OUTPUT_BYTES = 64 * 1024;
export const LOCAL_PRACTICE_TIMEOUT_MS = 5_000;

export interface LocalPracticeFile {
  readonly path: string;
  readonly content: string;
}

export interface LocalPracticeInput {
  readonly entrypoint: string;
  readonly files: readonly LocalPracticeFile[];
  readonly stdin: string;
}

export type LocalPracticeStatus =
  | "completed" | "runtime_error" | "timeout" | "output_limit" | "cancelled" | "unavailable";

export interface LocalPracticeResult {
  readonly status: LocalPracticeStatus;
  readonly stdout: string;
  readonly invalidOutputEncoding?: true;
  readonly stderr: string;
  readonly exitCode: number | null;
}

const unavailableMessage = "로컬 Python 실행기를 시작할 수 없습니다. 설치된 런타임을 확인해 주세요.";

function inputProblem(input: LocalPracticeInput): string | undefined {
  if (input.files.length === 0 || input.files.length > MAX_LOCAL_PRACTICE_FILES) {
    return "로컬 연습 소스 파일 수가 허용 범위를 벗어났습니다.";
  }
  if (Buffer.byteLength(input.stdin) > MAX_LOCAL_PRACTICE_STDIN_BYTES) {
    return "표준 입력이 64 KiB를 초과합니다.";
  }
  const paths = new Set<string>();
  let totalBytes = 0;
  for (const file of input.files) {
    const parts = file.path.split("/");
    if (!/\.py$/i.test(file.path) || Buffer.byteLength(file.path) > 4096 ||
        /[\\:\x00-\x1f\x7f]/.test(file.path) ||
        parts.some(part => !part || part.startsWith(".") || Buffer.byteLength(part) > 255) ||
        paths.has(file.path)) {
      return "로컬 연습 파일의 상대 경로가 올바르지 않습니다.";
    }
    paths.add(file.path);
    const size = Buffer.byteLength(file.content);
    totalBytes += size;
    if (size > MAX_LOCAL_PRACTICE_FILE_BYTES || totalBytes > MAX_LOCAL_PRACTICE_SOURCE_BYTES) {
      return "로컬 연습 소스가 크기 제한을 초과합니다.";
    }
  }
  for (const name of paths) {
    const parts = name.split("/");
    parts.pop();
    while (parts.length) {
      if (paths.has(parts.join("/"))) {
        return "로컬 연습 파일과 폴더의 경로가 겹칩니다.";
      }
      parts.pop();
    }
  }
  return paths.has(input.entrypoint) ? undefined : "실행할 Python 파일이 소스 목록에 없습니다.";
}

/** Runs an explicit source snapshot in the installed WASI guest. */
export async function runLocalPractice(
  input: LocalPracticeInput,
  signal?: AbortSignal,
): Promise<LocalPracticeResult> {
  const empty = { stdout: "", stderr: "", exitCode: null };
  if (signal?.aborted) {
    return { ...empty, status: "cancelled" };
  }
  const problem = inputProblem(input);
  if (problem) {
    return { ...empty, status: "unavailable", stderr: problem };
  }
  const directory = path.resolve(__dirname, "../resources");
  let child: ChildProcess;
  try {
    child = fork(path.join(directory, "local-practice-worker.mjs"), [], {
      cwd: directory,
      env: { ELECTRON_RUN_AS_NODE: "1" },
      execArgv: [],
      stdio: ["ignore", "pipe", "pipe", "ipc"],
    });
  } catch {
    return { ...empty, status: "unavailable", stderr: unavailableMessage };
  }
  return new Promise<LocalPracticeResult>(resolve => {
    const stdout: Buffer[] = [];
    const stderr: Buffer[] = [];
    let captured = 0;
    let result: LocalPracticeStatus | undefined;
    let exitCode: number | null = null;
    function stop(status: LocalPracticeStatus): void {
      if (result === undefined) {
        result = status;
        child.kill("SIGKILL");
      }
    }
    function capture(chunks: Buffer[], data: Buffer): void {
      const size = Math.min(data.length, MAX_LOCAL_PRACTICE_OUTPUT_BYTES - captured);
      if (size) {
        chunks.push(data.subarray(0, size));
        captured += size;
      }
      if (size < data.length) {
        stop("output_limit");
      }
    }
    const onAbort = (): void => stop("cancelled");
    let timer = setTimeout(() => stop("timeout"), 15_000);
    child.stdout!.on("data", (data: Buffer) => capture(stdout, data));
    child.stderr!.on("data", (data: Buffer) => capture(stderr, data));
    child.on("error", () => stop("unavailable"));
    child.on("message", message => {
      if (result !== undefined || !message || typeof message !== "object" || !("status" in message)) {
        return;
      }
      if (message.status === "started") {
        clearTimeout(timer);
        timer = setTimeout(() => stop("timeout"), LOCAL_PRACTICE_TIMEOUT_MS);
      } else if (message.status === "completed" || message.status === "runtime_error" ||
                 message.status === "output_limit" || message.status === "unavailable") {
        result = message.status;
        if ("exitCode" in message && typeof message.exitCode === "number") {
          exitCode = message.exitCode;
        }
      }
    });
    child.once("close", () => {
      clearTimeout(timer);
      signal?.removeEventListener("abort", onAbort);
      const status = result ?? "unavailable";
      let errorText = Buffer.concat(stderr).toString("utf8");
      if (status === "unavailable") {
        errorText = unavailableMessage;
      } else if (status === "runtime_error" && !errorText && exitCode === null) {
        errorText = "로컬 Python 실행기가 프로그램 실행 중 중단되었습니다.";
      }
      const bytes = Buffer.concat(stdout);
      // A lossy decoder can make arbitrary bytes compare equal to a literal U+FFFD.
      resolve({ status, stdout: bytes.toString("utf8"), stderr: errorText, exitCode,
        ...(status === "completed" && !isUtf8(bytes) ? { invalidOutputEncoding: true as const } : {}) });
    });
    signal?.addEventListener("abort", onAbort, { once: true });
    child.send({ input, outputLimit: MAX_LOCAL_PRACTICE_OUTPUT_BYTES }, error => {
      if (error) {
        stop("unavailable");
      }
    });
  });
}
