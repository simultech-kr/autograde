import * as vscode from "vscode";
import { ApiError, type AutogradeClient } from "./api";
import { submissionLabel, submissionTime } from "./learningJourney";
import { HISTORY_PAGE_SIZE, type HistoryPage, type SubmissionVersion } from "./submissionHistory";

type Item = vscode.QuickPickItem & {readonly version: SubmissionVersion};
type Move = number | "jump" | "accept";
interface HistoryOptions {
  readonly assignment: {id: string; title: string};
  readonly multiple: boolean;
  readonly selectionLimit?: number;
  readonly guard: () => void;
  readonly signal: AbortSignal;
}

export function versionLabel(version: SubmissionVersion): string {
  return (version.ordinal ? `버전 ${version.ordinal} · ` : "") + submissionTime(version.receivedAt);
}

function choice(version: SubmissionVersion): Item {
  return { label: versionLabel(version), version, detail: version.id,
    description: `${submissionLabel(version.state, version.gradingInterrupted)} · ${version.sourceDigest.slice(0, 12)}` };
}

/** Bound every dialog to the same seat as the history read. */
export async function withHistoryToken<T>(signal: AbortSignal, task: (token: vscode.CancellationToken) => Thenable<T>): Promise<T> {
  const cancellation = new vscode.CancellationTokenSource();
  const cancel = () => cancellation.cancel();
  signal.addEventListener("abort", cancel, {once: true});
  try {
    signal.throwIfAborted();
    return await task(cancellation.token);
  } finally {
    signal.removeEventListener("abort", cancel);
    cancellation.dispose();
  }
}

// Keep navigation out of the selectable rows. In particular, Select All must
// never download another page, and changing pages must not confirm an export.
async function selectPage(title: string, items: Item[], cursor: HistoryPage, options: HistoryOptions,
  selected: ReadonlyMap<string, SubmissionVersion>, focus?: number) {
  const {page, total} = cursor;
  const pages = Math.ceil(total / HISTORY_PAGE_SIZE);
  const picker = vscode.window.createQuickPick<Item>();
  const buttons = new Map<vscode.QuickInputButton, Move>();
  const button = (icon: string, tooltip: string, move: Move) =>
    buttons.set({iconPath: new vscode.ThemeIcon(icon), tooltip}, move);
  if (page > 2) button("chevron-left", "최신 제출 페이지", 1);
  if (page > 1) button("arrow-left", "최근 제출 방향으로 한 페이지", page - 1);
  button("go-to-file", "버전 번호로 이동", "jump");
  if (page < pages) button("arrow-right", "과거 제출 방향으로 한 페이지", page + 1);
  if (page < pages - 1) button("chevron-right", "최초 제출 페이지", pages);
  picker.buttons = [...buttons.keys()];
  picker.ignoreFocusOut = true;
  picker.canSelectMany = options.multiple;
  picker.matchOnDescription = picker.matchOnDetail = true;
  picker.placeholder = options.multiple
    ? "현재 페이지 검색 · 다른 페이지에서도 선택한 뒤 Enter로 확정"
    : "현재 페이지 검색 · 상단에서 버전 번호나 페이지로 이동";
  picker.items = items;
  const previous = items.filter(row => selected.has(row.version.id));
  if (options.multiple) picker.selectedItems = previous;
  const focused = items.find(row => row.version.ordinal === focus);
  if (focused) picker.activeItems = [focused];
  const count = () => selected.size - previous.length + picker.selectedItems.length;
  const tooMany = () => options.multiple && options.selectionLimit !== undefined && count() > options.selectionLimit;
  const updateTitle = () => {
    const info = `${page}/${pages}페이지 · 총 ${total}건` + (options.multiple ? ` · ${count()}개 선택` : "");
    picker.title = tooMany() ? `최대 ${options.selectionLimit}개까지 선택하세요 · ${info}` : `${info} · ${title}`;
  };
  updateTitle();
  const cancelled = () => picker.hide();
  options.signal.addEventListener("abort", cancelled, {once:true});
  try {
    options.signal.throwIfAborted();
    return await new Promise<{move: Move; rows: readonly Item[]} | undefined>(resolve => {
      picker.onDidChangeSelection(updateTitle);
      picker.onDidTriggerButton(b => {
        const move = buttons.get(b);
        if (move && !tooMany()) resolve({move, rows: picker.selectedItems});
      });
      picker.onDidAccept(() => {
        if (!tooMany()) resolve({move:"accept", rows:picker.selectedItems});
      });
      picker.onDidHide(() => resolve(undefined));
      picker.show();
    });
  } finally {
    options.signal.removeEventListener("abort", cancelled);
    picker.dispose();
  }
}

export async function pickSubmissionVersions(client: Pick<AutogradeClient, "getSubmissionHistory">,
  options: HistoryOptions): Promise<SubmissionVersion[] | undefined> {
  const {assignment, guard, multiple, signal} = options;
  const title = assignment.title.replace(/[\u0000-\u001f\u007f]/g, " ").replace(/\$\(/g, "＄(")
    + (multiple ? " · 제출본 선택" : " · 제출 기록");
  const selected = new Map<string, SubmissionVersion>();
  let cursor: HistoryPage | undefined;
  let focus: number | undefined;
  for (;;) {
    guard();
    let history;
    try {
      history = await client.getSubmissionHistory(assignment.id, cursor, signal);
    } catch (error) {
      guard();
      if (!(error instanceof ApiError && error.status === 409 && error.code === "history_changed")) throw error;
      selected.clear();
      const retry = await withHistoryToken(signal, token => vscode.window.showQuickPick(["최신 기록부터 다시 보기"],
        {title:"조회 중 제출 기록이 바뀌어 선택을 초기화했습니다.", ignoreFocusOut:true}, token));
      if (!retry) return;
      cursor = undefined;
      focus = undefined;
      continue;
    }
    guard();
    if (!history.submissions.length) return [];
    const items = history.submissions.map(choice);
    const current = history.pagination;
    if (!current || current.total <= HISTORY_PAGE_SIZE) {
      const config = {title: title + (history.hasMore ? " · 이전 서버에서 최근 100건만 조회 가능" : " · 최신순"),
        placeHolder: multiple ? "내보낼 버전을 하나 이상 선택하세요." : "결과를 보거나 복원할 버전을 선택하세요.",
        ignoreFocusOut:true, matchOnDescription:true, matchOnDetail:true};
      if (multiple) {
        const picks = await withHistoryToken(signal, token => vscode.window.showQuickPick(items, {...config, canPickMany:true}, token));
        guard(); return picks?.length ? picks.map(item => item.version) : undefined;
      }
      const pick = await withHistoryToken(signal, token => vscode.window.showQuickPick(items, config, token));
      guard(); return pick && [pick.version];
    }

    const answer = await selectPage(title, items, current, options, selected, focus);
    guard();
    if (!answer) return;
    if (multiple) {
      for (const item of items) selected.delete(item.version.id);
      for (const item of answer.rows) selected.set(item.version.id, item.version);
    }
    if (answer.move === "accept") {
      if (!multiple) return answer.rows[0] && [answer.rows[0].version];
      return selected.size ? [...selected.values()] : undefined;
    }
    focus = undefined;
    if (answer.move === "jump") {
      const invalid = (value: string) => /^[1-9]\d*$/.test(value) && Number(value) <= current.total
        ? undefined : `1부터 ${current.total}까지의 버전 번호를 입력하세요.`;
      const value = await withHistoryToken(signal, token => vscode.window.showInputBox({
        title: "버전 번호로 이동", prompt: `1은 최초 제출, ${current.total}은 최신 제출입니다.`,
        validateInput: invalid, ignoreFocusOut:true,
      }, token));
      guard();
      if (value === undefined || invalid(value)) return;
      focus = Number(value);
      cursor = {...current, page: Math.floor((current.total - focus) / HISTORY_PAGE_SIZE) + 1};
    } else {
      cursor = {...current, page:answer.move};
    }
  }
}
