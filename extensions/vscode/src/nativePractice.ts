import { constants } from "node:fs";
import { access, lstat, mkdtemp, realpath, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import * as path from "node:path";
import { containsPath } from "./assignmentWorkspace";

export interface NativePracticeTask {
  readonly phase: "compile" | "run";
  readonly program: string;
  readonly args: string[];
  readonly cwd: string;
}

export type NativeTaskRunner = (task: NativePracticeTask, signal: AbortSignal) => Promise<number | undefined>;

export async function findNativeCompiler(c: boolean, platform = process.platform, env = process.env): Promise<string> {
  let candidates: string[];
  let guidance: string;
  if (platform === "win32") {
    const tools = env.VCToolsInstallDir;
    candidates = env.AUTOGRADE_NATIVE_TOOLCHAIN !== "remote" && tools && path.isAbsolute(tools)
      ? [path.join(tools, "bin", "Hostx64", "x64", "cl.exe")] : [];
    guidance = "MSVC를 찾지 못했습니다. Visual Studio Build Tools의 ‘C++를 사용한 데스크톱 개발’과 Windows SDK 설치 후 IDE를 다시 여세요.";
  } else {
    candidates = c ? ["/usr/bin/cc", "/usr/bin/clang", "/usr/bin/gcc"]
      : ["/usr/bin/c++", "/usr/bin/clang++", "/usr/bin/g++"];
    guidance = platform === "darwin"
      ? "macOS의 Xcode 명령줄 도구를 설치한 뒤 다시 실행하세요."
      : "실습실 담당자에게 이 컴퓨터 또는 WSL에 GCC/G++ 또는 Clang 설치를 요청하세요.";
  }
  for (const candidate of candidates) {
    if (await access(candidate, constants.X_OK).then(() => true, () => false)) return candidate;
  }
  throw new Error(guidance);
}

/** Follows the classroom compiler tasks' single saved translation-unit semantics. */
export async function runNativePractice(
  rootPath: string, entry: string, signal: AbortSignal, guard: () => void, execute: NativeTaskRunner,
): Promise<string> {
  guard();
  if (!/\.(c|cc|cpp|cxx)$/.test(entry) || entry.split("/").some(part => !part || part.startsWith(".")) ||
      /[\\:\x00-\x1f\x7f]/.test(entry)) throw new Error("현재 과제의 C 또는 C++ 소스를 선택하세요.");
  const root = await realpath(rootPath);
  const source = path.join(root, entry);
  const stat = await lstat(source);
  if (!stat.isFile() || stat.nlink !== 1 || !containsPath(root, source) || await realpath(source) !== source) {
    throw new Error("현재 과제의 일반 소스 파일을 선택하세요.");
  }
  const c = entry.endsWith(".c"), windows = process.platform === "win32";
  const compiler = await findNativeCompiler(c);
  const build = await mkdtemp(path.join(tmpdir(), "autograde-native-"));
  try {
    const output = path.join(build, windows ? "practice.exe" : "practice");
    // VS Code expands task variables in process arguments as well as in shell tasks.
    if ([source, build, compiler].some(value => value.includes("${"))) {
      throw new Error("IDE 작업 변수가 포함된 경로입니다. 소스와 과제 폴더의 이름을 확인하세요.");
    }
    // Some Apple command-line toolchains keep libc++ headers inside the active SDK.
    const sdkIncludes = !c && process.platform === "darwin" ? ["-iwithsysroot", "/usr/include/c++/v1"] : [];
    const args = windows
      ? ["/nologo", "/utf-8", c ? "/TC" : "/TP", c ? "/std:c17" : "/std:c++17",
        ...(c ? [] : ["/EHsc"]), source, "/Fe:" + output]
      : [c ? "-std=c17" : "-std=c++17", ...sdkIncludes, source, "-o", output, ...(c ? ["-lm"] : [])];
    guard();
    const built = await execute({phase: "compile", program: compiler, args, cwd: build}, signal);
    guard();
    if (built !== 0) return "컴파일이 완료되지 않았습니다. IDE 터미널의 컴파일러 진단을 확인하세요.";
    const code = await execute({phase: "run", program: output, args: [], cwd: root}, signal);
    guard();
    return code === undefined ? "터미널 실행이 종료되었습니다." : `터미널 실행 종료 · 종료 코드 ${code}`;
  } finally {
    await rm(build, {recursive: true, force: true, maxRetries: 3, retryDelay: 100});
  }
}
