import {submissionState, type Course, type LearningHome, type Assignment, type Receipt} from "./model.ts";
import {scoreFollowUp} from "./scoreboard.ts";

export type LearningTask = {course:Course; assignment:Assignment; receipt?:Receipt; receiptOnly:boolean; category:"work"|"results"|"pending"|"closed"; label:string; action:string; destination:"course"|"scores"; priority:number; tone?:"error"|"warning"|"info"};
export function learningTasks(home: LearningHome, courses: Course[], now: number): LearningTask[] {
  const tasks: LearningTask[] = [];
  for (const entry of home.courses) {
    const course = courses.find(course => course.enrolled && course.course_key === entry.course_key);
    if (!course) continue;
    const knownAssignments = new Set(entry.overview.assignments.map(item=>item.assignment_id));
    const assignments: Assignment[] = [...entry.overview.assignments, ...entry.overview.latest
      .filter(item=>!knownAssignments.has(item.assignment_id))
      .map(row=>({assignment_id:row.assignment_id, assignment_key:row.assignment_key, title:row.title,
        title_context:row.title_context, opens_at:null, due_at:null, accepted_at:null}))];
    for (const assignment of assignments) {
      const receipt = entry.overview.latest.find(row => row.assignment_id === assignment.assignment_id), state = submissionState(receipt);
      const opens = assignment.opens_at ? Date.parse(assignment.opens_at) : -Infinity;
      const due = assignment.due_at ? Date.parse(assignment.due_at) : Infinity;
      if (!receipt && opens > now) continue;
      const item = {course, assignment, receipt, receiptOnly:!knownAssignments.has(assignment.assignment_id)};
      if (!receipt && (assignment.has_submission ?? entry.overview.latest_truncated)) tasks.push({...item,category:"results",label:"제출 기록 추가 확인 필요",action:"제출 기록 확인",destination:"scores",priority:4});
      else if (state.tone === "error") tasks.push({...item,category:"results",label:state.label,action:"처리 상태 확인",destination:"scores",priority:2,tone:"error"});
      else if (receipt && state.scored) {
        const next = scoreFollowUp(item.receiptOnly ? undefined : assignment, receipt, now);
        const scoreOnly = receipt.feedback_policy === "score_only";
        const label = next === "closed" ? scoreOnly ? "마감됨 · 총점만 공개" : "마감됨 · 결과 복습"
          : scoreOnly ? "총점만 공개" : next === "retry" ? "수정할 부분 확인"
          : next === "unavailable" ? "공개 결과 확인" : "평가 완료";
        tasks.push({...item,category:"results",label,action:"평가 결과 보기",destination:"scores",priority:next === "retry" ? 3 : 6});
      }
      else if (receipt) tasks.push({...item,category:"pending",label:state.label,action:"채점 상태 보기",destination:"scores",priority:5,tone:"info"});
      else if (due <= now) tasks.push({...item,category:"closed",label:"미제출 · 마감됨",action:"과제 상태 확인",destination:"course",priority:7});
      else {
        const dueSoon = due - now <= 86400000;
        tasks.push({...item,category:"work",label:dueSoon ? "24시간 이내 마감" : assignment.accepted_at ? "작성 중 · 공식 제출 전" : "아직 제출하지 않음",
          action:assignment.accepted_at ? "실습 이어가기" : "실습 시작하기",destination:"course",priority:dueSoon ? 0 : 1,tone:dueSoon ? "warning" : undefined});
      }
    }
  }
  return tasks.sort((a, b) => {
    if (a.priority !== b.priority) return a.priority - b.priority;
    let dateOrder = 0;
    if (a.receipt && b.receipt) dateOrder = Date.parse(b.receipt.received_at) - Date.parse(a.receipt.received_at);
    else {
      const aDue = a.assignment.due_at ? Date.parse(a.assignment.due_at) : Infinity;
      const bDue = b.assignment.due_at ? Date.parse(b.assignment.due_at) : Infinity;
      dateOrder = a.category === "closed" ? bDue - aDue : aDue - bDue;
    }
    return dateOrder || a.assignment.assignment_id.localeCompare(b.assignment.assignment_id);
  });
}
