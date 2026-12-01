import { randomUUID } from "node:crypto";
import * as vscode from "vscode";
import type { NativeTaskRunner } from "./nativePractice";

export const executeNativeTask: NativeTaskRunner = async (step, signal) => {
  signal.throwIfAborted();
  const id = randomUUID();
  const isRun = step.phase === "run";
  const task = new vscode.Task({type: "autograde.localNative", runId: id}, vscode.TaskScope.Workspace,
    isRun ? "C/C++ 프로그램 실행" : "C/C++ 컴파일", "Autograde",
    new vscode.ProcessExecution(step.program, step.args, {cwd: step.cwd}));
  task.presentationOptions = {
    reveal: vscode.TaskRevealKind.Always, focus: isRun, panel: vscode.TaskPanelKind.Shared, clear: false,
  };
  let execution: vscode.TaskExecution | undefined;
  let finish!: (code: number | undefined) => void;
  const ended = new Promise<number | undefined>(resolve => { finish = resolve; });
  const processEnd = vscode.tasks.onDidEndTaskProcess(event => {
    if (event.execution.task.definition.runId === id) finish(event.exitCode);
  });
  const taskEnd = vscode.tasks.onDidEndTask(event => {
    // Includes termination before a process was started.
    if (event.execution.task.definition.runId === id) finish(undefined);
  });
  const stop = () => execution?.terminate();
  signal.addEventListener("abort", stop, {once: true});
  try {
    execution = await vscode.tasks.executeTask(task);
    if (signal.aborted) stop();
    return await ended;
  } catch {
    throw new Error("로컬 IDE 터미널 작업을 시작하지 못했습니다. 컴파일러와 터미널 상태를 확인하세요.");
  } finally {
    signal.removeEventListener("abort", stop);
    taskEnd.dispose();
    processEnd.dispose();
  }
};
