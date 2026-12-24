"""Optional facilitator record for one synthetic exercise. No monitoring or autosave."""
from __future__ import annotations

from io import BytesIO
import json

if __package__:
    from .trial_import import find_import
    from .trial_receipts import ReceiptPairs
else:
    from trial_import import find_import
    from trial_receipts import ReceiptPairs


# Each stage separates a check on the disposable class from a human observation.
TASKS = (
    ("restore", "문제 이어서 만들기", "지난 수업에서 고친 덧셈 문제를 이번 수업에서 이어서 준비해 주세요.",
     "설명을 바꾼 덧셈 과제가 비공개 초안으로 복원됐는지 확인합니다.",
     "교수자가 직접 설명을 바꾸고 ZIP을 보관한 뒤 앱을 다시 열어 가져왔나요?"),
    ("publish", "학생에게 과제 열기", "문제를 검증하고 학생이 웹에서 풀고 제출할 수 있도록 준비해 주세요.",
     "가져온 과제의 공개와 웹 실습·제출 권한 두 가지를 확인합니다.",
     "교수자가 실습과 제출을 구분하고 해당 과제를 학생 화면에서 열었나요?"),
    ("retry", "피드백으로 답안 개선하기", "예제는 통과했지만 감점된 답안을 고쳐 다시 제출해 주세요.",
     "같은 과제에서 코드를 고쳐 직전 제출보다 높은 점수를 받았는지 확인합니다.",
     "교수자가 평가 항목의 힌트에서 원인을 찾아 코드를 수정했나요?"),
    ("semester", "성적표와 코드 대조하기", "이 과제의 성적표에 반영한 답안과 내려받은 코드를 비교해 주세요.",
     "전체 학생 CSV와 제출물 ZIP에 같은 기준으로 개선한 답안이 포함됐는지 확인합니다.",
     "교수자가 최신 제출과 최고점 중 선택한 기준을 설명하고 실제 코드를 대조했나요?"),
)
CHOICES = ("alone", "helped", "incomplete")
ACTIONS = ("start", "prev", "next", "check", "recheck", "save", *CHOICES)


def improved(overview, key):
    """Compare consecutive versions, so a previous perfect score cannot lock out a later retry."""
    row = next((r for r in overview["latest"] if r["assignment_id"] == key), None)
    if not row or type(row.get("version")) is not int or row["version"] < 2:
        return None
    prior = next((r for r in overview["history"] if r["assignment_id"] == key
                  and r["version"] == row["version"] - 1), None)
    if not prior or any(r["state"] != "published" or not r.get("published_at") or r.get("grading_interrupted")
                        or not r.get("submission_id") or not r.get("code_version") for r in (prior, row)):
        return None
    if row["submission_id"] == prior["submission_id"] or row["code_version"] == prior["code_version"]:
        return None
    scores = prior.get("score"), row.get("score"), row.get("max_score")
    if (all(type(n) in (int, float) for n in scores) and scores[2] == prior.get("max_score")
            and 0 <= scores[0] < scores[1] <= scores[2]):
        return row["submission_id"]
    return None


class FacultyReview:
    def __init__(self):
        self.index = 0
        self.verified = [False] * len(TASKS)
        self.outcomes = [None] * len(TASKS)
        self.notice = ""
        self.dirty = False
        self.draft = self.assignment = self.receipt = None
        self.student = self.receipt_version = None
        self.pairs = ReceiptPairs()
        self.policies = ()

    @property
    def can_recheck(self):
        return self.index == 2 and self.verified[2] and not self.verified[3]

    def view(self):
        _, title, prompt, evidence, observed = TASKS[self.index]
        return dict(index=self.index, title=title, prompt=prompt, evidence=evidence, observed=observed,
                    verified=self.verified[self.index], canRecheck=self.can_recheck, outcomes=self.outcomes.copy(),
                    dirty=self.dirty, notice=self.notice)

    def record(self):
        # Never serialize room, display strings, raw results, file paths or assessor input.
        tasks = [dict(task=task[0], label=task[1], verified_at_check=flag, observation=choice)
                 for task, flag, choice in zip(TASKS, self.verified, self.outcomes)]
        return dict(schema="autograde.faculty-rehearsal.v1", synthetic_class=True, production_approved=False,
                    tasks=tasks, settlement_policies=list(self.policies),
                    counts={x: self.outcomes.count(x) for x in CHOICES} | {"unanswered": self.outcomes.count(None)})

    def check(self, ui, student, *, recheck=False):
        if recheck and not self.can_recheck:
            return "재제출 확인 후 정산 대조를 마치기 전까지만 3단계에서 다시 확인할 수 있습니다."
        if not recheck and self.verified[self.index]:
            return "이 단계의 결과를 이미 확인했습니다. 당시 관찰한 내용을 기록하세요."
        if self.index and not self.verified[self.index - 1]:
            return "먼저 앞 단계의 실제 결과를 확인하세요. 진행이 어렵다면 미완료로 기록할 수 있습니다."
        if not student or (self.student is not None and student != self.student):
            return "처음 확인한 모의 학생의 화면을 다시 열어 주세요."
        cookies, _ = ui.faculty_context()
        if not cookies:
            return "교수자 화면을 열어 이 수업에 연결한 뒤 다시 확인하세요."
        scoped = ui.shelf._access(cookies)
        match = find_import(ui.room, scoped, self.draft)
        if not match:
            return ("설명을 바꾼 덧셈 ZIP을 한 번만 가져오고, 편집하거나 공개하기 전에 확인하세요."
                    if self.index == 0 else "처음 가져온 덧셈 문제와 실습 자료가 그대로 있는지 확인하세요.")
        draft, key = match
        if self.index == 0:
            if key or any(d == draft and dirty for d, _, dirty in ui.shelf.visible.values()):
                return "편집하거나 공개하기 전의 비공개 초안이 필요합니다."
            self.draft = draft
            return ""
        if not key or key == ui.picker.sample_id or key != ui.picker.selected_id or (
                self.assignment is not None and key != self.assignment):
            return "가져온 문제를 공개한 뒤 안내 창의 과제 목록에서 같은 문제를 선택하세요."
        overview, now = ui.catalog(reconnect=False)
        task = next((a for a in overview["assignments"] if a["assignment_id"] == key), None)
        if not task or task.get("environment_package") != "python-3.12":
            return "이 과제가 모의 학생에게 보이는지 확인하세요."
        if self.index == 1:
            if not (task.get("practice_zip") and task.get("web_submission_revision")) or (
                    task.get("due_at") and task["due_at"] <= now):
                return "브라우저 실습 설정의 두 권한과 과제 마감 시각을 확인하세요."
            self.assignment = key
        elif self.index == 2:
            attempt = improved(overview, key)
            if not attempt:
                return "두 답안의 채점이 끝나고 수정한 코드의 점수가 직전보다 올라야 합니다."
            version = next(row["version"] for row in overview["latest"] if row["assignment_id"] == key)
            if recheck:
                if attempt == self.receipt or version <= self.receipt_version:
                    return "새로 확인할 제출이 없습니다. 기존 확인 결과와 기록을 유지합니다."
                # Only a successful, explicit change of receipt starts a fresh export pair.
                # Keep the original draft, publication and any files already on disk.
                self.pairs = ReceiptPairs()
                self.outcomes[2:] = [None, None]
            self.receipt, self.receipt_version, self.student = attempt, version, student
        else:
            policies = self.pairs.matched(ui.room, cookies, key, student, self.receipt)
            if not policies:
                latest = improved(overview, key)
                if latest and latest != self.receipt:
                    return "더 최근에 개선한 답안이 있습니다. ‘이전 단계’에서 ‘재제출 다시 확인’을 누르고 정산 파일 두 개를 새로 받으세요."
                return "정산 화면에서 개선한 답안을 포함해 같은 기준의 전체 학생 CSV와 제출물 ZIP을 모두 받으세요."
            self.policies = policies
        return ""

    def run(self, verb, ui, student, export):
        if verb in ("prev", "next"):
            self.index = min(len(TASKS) - 1, max(0, self.index + (1 if verb == "next" else -1)))
            self.notice = ""
        elif verb in ("check", "recheck"):
            try:
                failure = self.check(ui, student, recheck=verb == "recheck")
            except Exception:
                self.notice = "확인하지 못했습니다. 교수자 화면과 학생 목록을 다시 열고 재시도하세요."
                return
            if failure:
                self.notice = failure
                return
            self.verified[self.index] = True
            self.dirty = True
            if verb == "recheck":
                self.notice = "새 답안을 확인했습니다. 수행 방식을 다시 기록하고 정산 화면에서 CSV와 ZIP을 모두 새로 받으세요."
                return
            policy = " · ".join("최신 제출" if p == "latest" else "최고점" for p in self.policies)
            self.notice = ("정산 파일 일치 · " + policy if policy else "실제 결과를 확인했습니다.") + " 진행자가 수행 방식을 선택하세요."
        elif verb in CHOICES:
            if verb != "incomplete" and not self.verified[self.index]:
                self.notice = "실제 결과를 먼저 확인하세요."
                return
            self.dirty |= self.outcomes[self.index] != verb
            self.outcomes[self.index] = verb
            self.notice = "기록했습니다. 종료 전에 점검 기록을 저장하세요." if self.dirty else "이미 저장한 기록입니다."
        elif verb == "save":
            data = (json.dumps(self.record(), ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            try:
                path = export("Python-시연-점검.json", ui.downloads, lambda: BytesIO(data))
            except Exception:
                self.notice = "기록을 저장하지 못했습니다. 다운로드 폴더 권한과 여유 공간을 확인하고 다시 저장하세요."
                return
            self.dirty = False
            self.notice = f"기록 저장 완료 · 다운로드 → {ui.downloads.name} → {path.name}"
