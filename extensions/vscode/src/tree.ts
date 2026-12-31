import * as vscode from "vscode";

import { isAssignmentDownloadable, isBundleAssignment } from "./helpers";
import type { Assignment } from "./types";
import { checkReceiptLabel, previousBestScore, receiptNotice } from "./learningHome";
import { publicSubmissionScore, submissionLabel, submissionTime } from "./learningJourney";
import { AssignmentDocumentState } from "./assignmentDocument";

export class AssignmentTreeItem extends vscode.TreeItem {
  public constructor(public readonly assignment: Assignment) {
    super(assignment.title, vscode.TreeItemCollapsibleState.Collapsed);
    this.id = assignment.id;
    this.tooltip = buildTooltip(assignment);
    if (assignment.receiptCheck) {
      this.description = receiptNotice[assignment.receiptCheck].title;
      // Suppress the manifest's inline submit and last-result shortcuts for this upload.
      this.contextValue = "autograde.receiptCheck";
      this.iconPath = new vscode.ThemeIcon(assignment.receiptCheck === "sending" ? "loading~spin" : "warning");
      return;
    }
    this.description = describeAssignment(assignment);
    this.contextValue = assignment.latestSubmission
      ? "autograde.assignmentWithSubmission"
      : "autograde.assignment";
    this.iconPath = new vscode.ThemeIcon(iconForStatus(assignment.latestSubmission?.state ?? assignment.status));
  }
}

class DetailTreeItem extends vscode.TreeItem {
  public assignmentId?: string;
  public constructor(label: string, description?: string, icon?: string) {
    super(label, vscode.TreeItemCollapsibleState.None);
    this.description = description;
    if (icon) {
      this.iconPath = new vscode.ThemeIcon(icon);
    }
  }
}

export class AssignmentsTreeProvider implements vscode.TreeDataProvider<AssignmentTreeItem | DetailTreeItem> {
  private readonly changed = new vscode.EventEmitter<AssignmentTreeItem | DetailTreeItem | undefined>();
  public readonly onDidChangeTreeData = this.changed.event;
  private assignments: readonly Assignment[] = [];

  public constructor(private readonly documents = new AssignmentDocumentState()) {}

  public setAssignments(assignments: readonly Assignment[]): void {
    this.assignments = assignments;
    this.changed.fire(undefined);
  }

  public clear(): void {
    this.setAssignments([]);
  }

  public getAssignments(): readonly Assignment[] {
    return this.assignments;
  }

  public getTreeItem(element: AssignmentTreeItem | DetailTreeItem): vscode.TreeItem {
    return element;
  }

  public getChildren(element?: AssignmentTreeItem | DetailTreeItem): Array<AssignmentTreeItem | DetailTreeItem> {
    if (!element) {
      return this.assignments.map((assignment) => new AssignmentTreeItem(assignment));
    }
    if (!(element instanceof AssignmentTreeItem)) {
      return [];
    }

    // An expanded row can outlive a refresh. Never show the old receipt or route a
    // check through a stale assignment after a submission or session change.
    const expanded = element.assignment;
    const assignment = this.assignments.find(item => item.id === expanded.id);
    if (!assignment) return [];
    if (element.assignment !== assignment) element = new AssignmentTreeItem(assignment);
    const details: DetailTreeItem[] = [];
    if (assignment.receiptCheck) {
      const notice = receiptNotice[assignment.receiptCheck];
      if (assignment.receiptCheck === "uncertain") {
        const check = new DetailTreeItem(checkReceiptLabel, "답안을 다시 보내지 않고 조회", "search");
        check.command = {command: "autograde.viewLatestResult", title: checkReceiptLabel, arguments: [element]};
        details.push(check);
      } else {
        details.push(new DetailTreeItem(notice.title, "접수 응답 대기", "loading~spin"));
      }
    }
    if (isBundleAssignment(assignment)) {
      const openItem = new DetailTreeItem("기존 과제 이어서 열기", "다운로드한 폴더 선택 · 코드 보존", "folder-opened");
      openItem.command = { command: "autograde.openAssignment", title: "기존 과제 이어서 열기", arguments: [element] };
      details.push(openItem);
      const status = this.documents.summary(assignment);
      const documentItem = new DetailTreeItem("과제 설명", `v${status.revision}${status.unread ? " · 새 설명 있음" : " · 읽기 전용"}`, status.unread ? "bell-dot" : "book");
      documentItem.command = {command: "autograde.viewAssignmentDocument", title: "과제 설명 보기", arguments: [element]};
      details.push(documentItem);
      const historyItem = new DetailTreeItem("제출 이력 · 코드 복원", undefined, "history");
      historyItem.command = { command: "autograde.submissionHistory", title: "제출 기록", arguments: [element] };
      details.push(historyItem);
    }
    if (isAssignmentDownloadable(assignment)) {
      const downloadItem = new DetailTreeItem(
        "과제 파일 다운로드",
        "클릭하여 현재 수업 폴더에 받기",
        "cloud-download",
      );
      downloadItem.command = {
        command: "autograde.cloneAssignment",
        title: "과제 파일 다운로드",
        arguments: [element],
      };
      details.push(downloadItem);
    }
    if (assignment.courseLabel) {
      details.push(new DetailTreeItem("수업", assignment.courseLabel, "book"));
    }
    if (assignment.dueAt) {
      details.push(new DetailTreeItem("마감", formatDate(assignment.dueAt), "clock"));
    }
    if (assignment.repository?.fullName) {
      details.push(new DetailTreeItem("Repository", assignment.repository.fullName, "repo"));
    } else if (isBundleAssignment(assignment)) {
      details.push(new DetailTreeItem("배포 방식", "서버 starter bundle", "cloud-download"));
    }
    if (!assignment.receiptCheck && assignment.latestSubmission) {
      const submission = assignment.latestSubmission;
      const score = publicSubmissionScore(submission);
      const label = submissionLabel(submission.state, submission.gradingInterrupted);
      details.push(new DetailTreeItem("이번 공식 제출", score ? `${label} · ${score}` : label, "history"));
      details.push(new DetailTreeItem("접수번호", submission.id, "symbol-key"));
      if (submission.receivedAt) details.push(new DetailTreeItem("접수 시각", submissionTime(submission.receivedAt), "clock"));
      const bestScore = previousBestScore(submission);
      if (bestScore) details.push(new DetailTreeItem("이전 제출 중 최고점", bestScore, "history"));
      const resultItem = new DetailTreeItem("채점 결과 보기", undefined, "output");
      resultItem.command = {
        command: "autograde.viewLatestResult",
        title: "View Latest Result",
        arguments: [element],
      };
      details.push(resultItem);
    }
    for (const detail of details) detail.assignmentId = assignment.id;
    return details;
  }
}

function describeAssignment(assignment: Assignment): string | undefined {
  const submission = assignment.latestSubmission;
  if (submission) {
    return publicSubmissionScore(submission) ?? submissionLabel(submission.state, submission.gradingInterrupted);
  }
  return "공식 제출 전";
}

function buildTooltip(assignment: Assignment): vscode.MarkdownString {
  const lines = [`**${assignment.title}**`];
  if (assignment.receiptCheck) lines.push(receiptNotice[assignment.receiptCheck].detail);
  if (assignment.courseLabel) {
    lines.push(`수업: ${assignment.courseLabel}`);
  }
  if (assignment.dueAt) {
    lines.push(`마감: ${formatDate(assignment.dueAt)}`);
  }
  if (assignment.repository?.fullName) {
    lines.push(`Repository: ${assignment.repository.fullName}`);
  } else if (isBundleAssignment(assignment)) {
    lines.push("배포: 서버 starter bundle");
  }
  return new vscode.MarkdownString(lines.join("  \n"));
}

function formatDate(value: string): string {
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString();
}

function iconForStatus(status?: string): string {
  switch (status?.toLowerCase()) {
    case "published":
      return "pass-filled";
    case "graded":
    case "result_pending":
      return "clock";
    case "running":
    case "queued":
    case "accepted":
    case "pinning":
    case "verifying":
    case "received":
      return "loading~spin";
    case "rejected":
    case "infra_failed":
    case "assessment_failed":
      return "error";
    default:
      return "notebook";
  }
}
