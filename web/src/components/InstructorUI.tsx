"use client";

import { useEffect, useLayoutEffect, useRef, type ReactNode } from "react";
import type { Bootstrap, Course, NavigationGroup } from "../lib/contracts/instructor";
import { courseNavigationGroups, type AssignmentContext, type InstructorSection } from "../features/navigation";
import { courseLocationLabel } from "../lib/courseLabel.ts";
import { PortalLocation } from "./PortalLocation.tsx";
import { MaintenanceNotice } from "./MaintenanceNotice";
import styles from "./instructor-ui.module.css";

export function AppShell({ children, testId, course: selection, section, resultsEnabled = false, portalNavigation, courseLabel, identity, courseLabels, onCourseChange, assignmentContext }: {
  children: ReactNode; testId?: string; course?: Course;
  section?: InstructorSection; resultsEnabled?: boolean; assignmentContext?: AssignmentContext;
  portalNavigation?: NavigationGroup[]; courseLabel?: string;
  identity?: Bootstrap | null; courseLabels?: Map<string, string>; onCourseChange?: (key: string) => void;
}) {
  // A dashboard supplies null during authentication, history restoration and
  // revocation. Only standalone, pre-scoped previews omit identity entirely.
  const course = identity === undefined ? selection
    : identity?.courses.find(item => item.course_key === selection?.course_key);
  const selectionMatches = course === selection;
  const label = course && ((selectionMatches && courseLabel) || courseLocationLabel(course));
  const groups = courseNavigationGroups(course, section, resultsEnabled, identity?.task_navigation,
    selectionMatches ? assignmentContext : undefined);
  const links = groups.flatMap(group => group.items);
  const global = (identity === undefined ? portalNavigation : identity?.portal_navigation)?.flatMap(group => group.items);
  const primary = global?.filter(item => ["portal", "admin", "operations"].includes(item.id))
    ?? [{id: "portal", href: "/instructor", label: "담당 수업"}];
  const accounts = global?.filter(item => ["account", "accounts"].includes(item.id)) ?? [];
  const portals = global?.filter(item => ["portal-home", "student"].includes(item.id))
    ?? [{id: "portal-home", href: "/", label: "포털 홈"}, {id: "student", href: "/app/student", label: "학생 포털"}];
  const name = identity?.principal.mode === "shared" ? "공유 운영자 계정"
    : identity?.principal.caption?.trim() || identity?.principal.display_name.trim();
  const reserved = identity !== undefined && !groups.length;
  const noCourses = identity?.courses.length === 0;
  const canRegister = primary.some(item => item.id === "admin" && item.href === "/instructor/admin");
  const utility = useRef<HTMLDetailsElement>(null);
  useEffect(() => {
    const close = (event: Event) => {
      const panel = utility.current;
      if (panel?.open && !panel.contains(event.target as Node)) panel.open = false;
    };
    document.addEventListener("pointerdown", close);
    document.addEventListener("focusin", close);
    return () => {
      document.removeEventListener("pointerdown", close);
      document.removeEventListener("focusin", close);
    };
  }, []);
  const menu = useRef<HTMLDetailsElement>(null);
  const header = useRef<HTMLElement>(null);
  const main = useRef<HTMLElement>(null);
  const focusAfterSwitch = useRef<string | null>(null);
  useEffect(() => {
    const target = focusAfterSwitch.current;
    focusAfterSwitch.current = null;
    // The keyed switch form unmounts on confirmation. Resume in the newly
    // selected course only if the instructor has not moved focus elsewhere.
    if (target && target === course?.course_key && document.activeElement === document.body) {
      main.current?.focus({preventScroll: true});
    }
  }, [course?.course_key]);
  const current = links.find(link => link.current);
  useLayoutEffect(() => {
    const compact = window.matchMedia("(max-width: 1100px)");
    const panel = menu.current;
    if (!panel) return;
    const rail = panel.querySelector<HTMLElement>("nav.portal-navigation");
    // Keep the Python and Next.js rails aligned without scrolling the document
    // or moving focus on direct entry, course switch and viewport resize.
    const revealTask = () => {
      if (compact.matches || !rail) return;
      if (header.current) rail.style.setProperty("--menu-header-height", header.current.offsetHeight + "px");
      const active = rail.querySelector('a[aria-current="page"]');
      if (!active) return;
      const bounds = rail.getBoundingClientRect();
      const item = active.getBoundingClientRect();
      if (item.bottom > bounds.bottom) rail.scrollTop += Math.ceil(item.bottom - bounds.bottom) + 8;
      else if (item.top < bounds.top) rail.scrollTop -= Math.ceil(bounds.top - item.top) + 8;
    };
    const adjust = () => { panel.open = !compact.matches; revealTask(); };
    adjust(); compact.addEventListener("change", adjust);
    const resize = window.ResizeObserver && new window.ResizeObserver(revealTask);
    if (rail) resize?.observe(rail);
    if (header.current) resize?.observe(header.current);
    return () => { compact.removeEventListener("change", adjust); resize?.disconnect(); };
  }, [Boolean(groups.length), current?.id, course?.course_key]);
  return (
    <div className={styles.shell} data-testid={testId} data-portal="instructor">
      <header ref={header} className="instructor-header ag-faculty" data-testid="portal-navigation">
        <a className="instructor-brand" href="/instructor">
          <span className="instructor-brand-mark" aria-hidden="true">A</span>
          <span><span className="ag-title">Autograde 교수자 포털</span>
            {name && name !== "Autograde 교수자 포털" ? <small title={name}>{name}</small>
              : <small aria-hidden="true">&nbsp;</small>}
          </span>
        </a>
        <nav className="ag-primary" aria-label="교수자 포털 메뉴">
          {primary.map(item => <a key={item.id} href={item.href}>{item.label}</a>)}
        </nav>
        {identity === null && onCourseChange &&
          <div className={`course-switch ${styles.switchSlot}`} aria-hidden="true">교과목·분반 전환</div>}
        {noCourses && onCourseChange &&
          <div className={`course-switch ${styles.switchSlot} ${styles.emptySwitch}`} data-testid="empty-switch">
            {groups.length ? "선택한 분반 없음" : "연결된 분반 없음"}
          </div>}
        {identity && !noCourses && onCourseChange && <form className="course-switch" key={identity.principal.id + "/" + (course?.course_key || "")}
          onSubmit={event => {
            event.preventDefault();
            const key = event.currentTarget.querySelector("select")?.value;
            if (key && key !== course?.course_key && identity.courses.some(item => item.course_key === key)) {
              focusAfterSwitch.current = key;
              onCourseChange(key);
            }
          }}>
          <label htmlFor="course-select">교과목·분반 전환</label>
          <div className="actions">
            <select id="course-select" data-testid="course-select" name="course_key" defaultValue={course?.course_key || ""}
              required>
              {!course && <option value="" disabled>수업 선택</option>}
              {identity.courses.map(item => <option key={item.course_key} value={item.course_key}>
                {(selectionMatches && courseLabels?.get(item.course_key)) || courseLocationLabel(item)}
              </option>)}
            </select>
            <button type="submit" data-testid="course-switch">이동</button>
          </div>
        </form>}
        <details key={identity?.principal.id} ref={utility} className="ag-utility" onKeyDown={event => {
          if (event.key === "Escape" && utility.current?.open) {
            event.preventDefault();
            utility.current.open = false;
            utility.current.querySelector("summary")?.focus();
          }
        }}>
          <summary>{accounts.length ? "계정·포털" : "포털 이동"}</summary>
          <nav aria-label="포털 이동">
            {accounts.length > 0 && <div role="group" aria-label="계정">
              {accounts.map(item => <a key={item.id} href={item.href}>{item.label}</a>)}
              {identity?.session_scope && <form method="post" action="/instructor/logout" className="ag-logout">
                <input type="hidden" name="csrf" value={identity.csrf} />
                <button type="submit" data-faculty-logout="">로그아웃</button>
              </form>}
            </div>}
            {portals.length > 0 && <div role="group" aria-label="다른 포털">
              {portals.map(item => <a key={item.id} href={item.href}>{item.label}</a>)}
            </div>}
          </nav>
        </details>
      </header>
      <div className={styles.workspace} data-navigation-visible={groups.length > 0 || reserved}>
      {reserved && noCourses && <aside className={`${styles.courseBar} ${styles.emptyMenu}`}
        data-testid="empty-course-menu" aria-label="수업 메뉴 안내">
        <strong>수업 메뉴</strong>
        <p>{canRegister ? "분반을 등록하면 수업별 메뉴가 여기에 표시됩니다."
          : "담당 분반이 배정되면 이용할 수 있는 메뉴가 여기에 표시됩니다."}</p>
      </aside>}
      {reserved && !noCourses && <div className={`${styles.courseBar} ${styles.menuSlot}`} aria-hidden="true">
        수업 메뉴
      </div>}
      {groups.length > 0 && <aside className={styles.courseBar} data-testid="course-navigation">
        <details className="ag-task-menu" ref={menu} open onKeyDown={event => {
          if (event.key === "Escape" && menu.current?.open && window.matchMedia("(max-width: 1100px)").matches) {
            event.preventDefault();
            menu.current.open = false;
            menu.current.querySelector("summary")?.focus();
          }
        }}>
        <summary><span>수업 메뉴</span><strong>{current?.label || "수업 선택"}</strong></summary>
        <nav className="portal-navigation" aria-label="수업 메뉴">
          {groups.map((group, index) => <div className="portal-nav-group" key={group.label}
            role="group" aria-labelledby={`portal-nav-${index}`}>
            <h2 id={`portal-nav-${index}`} className="portal-nav-label">{group.label}</h2>
            <div className="portal-nav-links">{group.items.map(link =>
              <a key={link.id} data-task={link.id} href={link.href} aria-current={link.current ? "page" : undefined}><NavigationIcon name={link.id}/><span>{link.label}</span>{link.otherCourse && <small>다른 수업</small>}{link.current && <span className={styles.currentMarker} aria-hidden="true">현재</span>}</a>)}</div>
          </div>)}
        </nav>
        </details>
      </aside>}
      <main id="main" tabIndex={-1} className={styles.main} ref={main}
        aria-label={label}>
        <PortalLocation ancestors={course && label
          ? [{href: `/courses/${course.course_key}/instructor`, label}]
          : [{href: "/instructor", label: "교수자 포털"}]}
          current={current?.label || (section === "classroom" ? "실습 교실" : "제출·채점 현황")}
          backLabel={course ? "수업 개요로 돌아가기" : "교수자 포털로 돌아가기"} />
        <MaintenanceNotice audience="instructor" />
        {children}
      </main>
      </div>
    </div>
  );
}

function NavigationIcon({name}: {name: string}) {
  const paths: Record<string, string> = {
    home: "M3 10 12 3l9 7M5 9v12h5v-7h4v7h5V9",
    classroom: "M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z",
    students: "M16 21v-2a4 4 0 0 0-4-4H6a4 4 0 0 0-4 4v2M9 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8M17 4a4 4 0 0 1 0 7M22 21v-2a4 4 0 0 0-3-4",
    registrations: "M12 3 3 7v5c0 5 9 9 9 9s9-4 9-9V7zM8 12l3 3 5-6",
    environments: "M3 4h18v14H3zM8 22h8M12 18v4M6 8l3 3-3 3M12 14h5",
    assignments: "M14 2H5v20h14V7zM14 2v6h5M8 12h8M8 16h8",
    reports: "M5 3h10l4 4v14H5zM14 3v5h5M9 12h6M9 16h4",
    gradebook: "M4 3h16v18H4zM4 9h16M10 3v18M4 15h16",
    results: "M4 3v18h18M8 17v-5M13 17V7M18 17v-8",
    "semester-results": "M3 3h18v18H3zM3 9h18M9 9v12M12 15l2 2 4-5",
    rubrics: "M4 3h16v18H4zM8 8l2 2 4-4M8 15h8",
    content: "M3 6h7l2 3h9v11H3z",
    materials: "M3 6h7l2 3h9v11H3z",
    "exam-papers": "M14 2H5v20h14V7zM14 2v6h5M8 12h8M8 16h8",
    extensions: "M12 2 3 7v10l9 5 9-5V7zM3 7l9 5 9-5M12 12v10",
    account: "M12 3a4 4 0 1 0 0 8 4 4 0 0 0 0-8M4 21v-2a8 8 0 0 1 16 0v2",
    operations: "M3 4h18v14H3zM8 22h8M12 18v4",
    settings: "M4 7h16M4 17h16M8 4v6M16 14v6",
  };
  return <svg className={styles.navIcon} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false"><path d={paths[name] || paths.home}/></svg>;
}

export function PageHeading({
  eyebrow,
  title,
  description,
  label,
}: {
  eyebrow?: string;
  title: string;
  description: string;
  label?: string;
}) {
  return (
    <div className={styles.heading}>
      <div className={styles.headingCopy}>
        {eyebrow && <p className={styles.eyebrow}>{eyebrow}</p>}
        <h1>{title}</h1>
        <p className={styles.description}>{description}</p>
      </div>
      {label && <span className={styles.label}>{label}</span>}
    </div>
  );
}

export function MetricCard({
  label,
  value,
  unit,
  description,
}: {
  label: string;
  value: number;
  unit: string;
  description: string;
}) {
  return (
    <div className={styles.metric}>
      <span className={styles.metricLabel}>{label}</span>
      <strong className={styles.metricValue}>
        {value.toLocaleString("ko-KR")}<small>{unit}</small>
      </strong>
      <span className={styles.metricDescription}>{description}</span>
    </div>
  );
}

export type StatusTone = "neutral" | "info" | "success" | "warning" | "error";

export function StatusBadge({
  children,
  tone = "neutral",
}: {
  children: ReactNode;
  tone?: StatusTone;
}) {
  return <span className={`${styles.badge} ${styles[tone]}`} data-tone={tone}>{children}</span>;
}
