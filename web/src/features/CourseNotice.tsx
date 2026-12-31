import type { ReactNode } from "react";
import type { Bootstrap, Course } from "../lib/contracts/instructor";
import type { InstructorSection } from "./navigation";
import styles from "./courseNotice.module.css";

// Never use /app as a chooser. A parameterless dashboard selects its first
// class, and the task chooser itself is unavailable without an eligible class.
export function coursePicker(identity: Bootstrap | null, section: InstructorSection) {
  const path = "/instructor?task=" + section;
  return identity?.task_navigation?.some(group => group.items.some(item =>
    item.id === section && item.href === path)) ? path : "/instructor";
}

export function CourseNotice({ title, message, requestId, children, empty = false }: {
  title: string; message: string; requestId?: string; children: ReactNode; empty?: boolean;
}) {
  return <section className={styles.panel} role={empty ? "status" : "alert"}
    data-testid={empty ? "course-start" : "api-error"}>
    <h2>{title}</h2>
    <p>{message}</p>
    {requestId && <small>문의용 요청 ID: {requestId}</small>}
    <div className={styles.actions}>{children}</div>
  </section>;
}

export function CourseStart({ identity, section }: { identity: Bootstrap; section: InstructorSection }) {
  const picker = coursePicker(identity, section);
  // A results bootstrap is limited to courses using the new dashboard. The
  // server chooser can still offer other permitted classes on the classic UI.
  if (picker !== "/instructor") {
    return <CourseNotice empty title="담당 분반을 선택하세요"
      message="이 화면에서 바로 열 수 있는 분반이 없습니다. 담당 수업 목록에서 분반을 고르면 해당 수업에 설정된 화면이 열립니다.">
      <a href={picker}>담당 분반 선택</a>
    </CourseNotice>;
  }
  const admin = identity.portal_navigation?.some(group => group.items.some(item =>
    item.id === "admin" && item.href === "/instructor/admin"));
  return admin
    ? <CourseNotice empty title="교과목과 분반을 등록하세요"
        message="교과목과 첫 분반을 등록한 뒤 수강 명단을 추가하세요. 수업을 운영하기 전에 담당 교수자에게 분반을 배정할 수 있습니다.">
        <a href="/instructor/admin#course-registration">교과목·분반 등록</a>
        <a href="/instructor/admin">등록된 수업 확인</a>
      </CourseNotice>
    : <CourseNotice empty title="열 수 있는 수업이 없습니다"
        message="담당 수업 목록을 확인하세요. 배정된 수업이 보이지 않으면 기관 관리자에게 교과목과 분반을 알려 권한을 요청하세요.">
        <a href="/instructor">담당 수업 확인</a>
      </CourseNotice>;
}

const destinations = {
  home: ["", "수업 개요"],
  students: ["/students", "수강생 관리"],
  registrations: ["/registrations", "명단·본인 확인"],
  assignments: ["/assignments", "과제 관리"],
  settings: ["/settings", "수업 설정"],
} as const;
type Destination = keyof typeof destinations;

// Task menus can include a different section. Only offer a matching read page
// from this course's own authenticated menu, never an inferred write action.
export function courseHelpHref(course: Course | undefined, id: Destination): string | null {
  if (!course?.navigation || !course.course_key || course.course_key.length > 96 ||
      /[^a-z0-9_-]/.test(course.course_key) || (course.status === "archived" && id !== "home")) return null;
  const path = `/courses/${course.course_key}/instructor${destinations[id][0]}`;
  return course.navigation.some(group => group.items.some(item => item.id === id && item.href === path)) ? path : null;
}

export function CourseHelp({ title, description, course, links = [], children, testId = "course-help" }: {
  title: string; description: string; course?: Course; links?: readonly Destination[]; children?: ReactNode; testId?: string;
}) {
  const actions = links.map(id => {
    const href = courseHelpHref(course, id);
    return href ? <a key={id} href={href}>{destinations[id][1]}</a> : null;
  });
  return <div className={styles.help} data-testid={testId}>
    <div role="status" aria-atomic="true">
      <h3>{title}</h3>
      <p>{description}</p>
    </div>
    {(children || actions.some(Boolean)) && <div className={styles.actions}>{children}{actions}</div>}
  </div>;
}

// A roster row is an active enrollment. This screen has no authority to say
// whether a CSV exists, an invitation was sent or the student signed up.
export function RoomStart({course, emptyRoster, noTask, noRecipient}: {
  course: Course; emptyRoster: boolean; noTask: boolean; noRecipient: boolean;
}) {
  if (course.status === "archived") return <CourseHelp course={course} links={["home"]}
    testId="room-archived" title="보관된 수업입니다" description="수업 개요에서 보관 상태를 확인하세요. 이 분반에는 새 IDE 작업을 요청할 수 없습니다." />;
  if (course.status !== "active") return <CourseHelp course={course} links={["home", "settings"]}
    testId="room-preparation" title="수업 운영 상태를 확인하세요"
    description="수업 개요에서 분반과 수강 명단을 확인하세요. 수업 운영이 시작되면 학생과 실습을 진행할 수 있습니다." />;
  if (emptyRoster) return <CourseHelp course={course} links={["students", "home"]}
    testId="room-no-students" title="현재 참여 중인 수강생이 없습니다"
    description="명단 등록 후 학생이 이 분반에 연결됐는지 확인하세요. 수업 개요에서 수강 안내와 본인 확인 절차를 볼 수 있습니다." />;
  if (noTask) return <CourseHelp course={course} links={["assignments", "home"]}
    testId="room-no-assignments" title="공식 제출을 확인할 과제가 없습니다"
    description="과제 관리에서 공개 상태와 시작 시각을 확인하세요. 과제를 선택하기 전에도 학생별 IDE 연결과 활동을 볼 수 있습니다." />;
  if (noRecipient) return <CourseHelp course={course} links={["students", "home"]}
    testId="room-no-recipient" title="현재 수강생 중 이 과제의 제출 대상이 없습니다"
    description="분반과 과제 배정 대상을 확인하세요. 배정 대상이 아닌 학생은 미제출 인원에 포함되지 않습니다." />;
  return null;
}
