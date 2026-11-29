"use client";
import {useEffect, useRef, useState} from "react";
import {coursePath, timeText, type CourseData} from "./model";
import {maxSearchLength, useStudentListHistory} from "./useStudentListHistory";
import {studentRequest} from "./client.ts";
import {fetchMaterial, fileSize, parseMaterialSearch, type MaterialCatalog, type MaterialItem} from "./workbench.ts";
import s from "./student.module.css";
import w from "./workbench.module.css";

export function StudentMaterials({data, onRefresh, navigationScope}: {navigationScope?: string; data: CourseData; onRefresh?: () => void}) {
  const {option: format, choose: setFormat, query, search: setQuery} = useStudentListHistory(navigationScope, "materials/" + data.course.course_key, ["all", "pdf", "zip"], {csrf:data.csrf});
  const [busy, setBusy] = useState(""), [message, setMessage] = useState(""), [error, setError] = useState("");
  const controller = useRef<AbortController | null>(null), active = useRef(true), urls = useRef(new Set<string>());
  const context = `${data.student_key}:${data.csrf}:${data.course.course_key}`;
  useEffect(() => {
    active.current = true;
    setMessage(""); setError(""); setBusy("");
    const cancel = () => {if (controller.current) {controller.current.abort(); setBusy(""); setMessage("화면을 벗어나 다운로드를 중단했습니다. 필요한 파일의 다운로드를 다시 눌러 주세요.");}};
    window.addEventListener("blur", cancel);
    return () => {active.current = false; controller.current?.abort(); window.removeEventListener("blur",cancel); for (const url of urls.current) URL.revokeObjectURL(url); urls.current.clear();};
  }, [context]);
  async function download(item: MaterialItem) {
    if (controller.current || busy) return;
    const request = new AbortController(); controller.current = request; setBusy(item.id); setError(""); setMessage("");
    const timeout = setTimeout(()=>request.abort(), 120000);
    try {
      const blob = await fetchMaterial(item, data.course.course_key, data.csrf, request.signal);
      if (!active.current || request.signal.aborted || document.visibilityState !== "visible" || !document.hasFocus()) return;
      const url = URL.createObjectURL(blob); urls.current.add(url);
      const anchor = document.createElement("a"); anchor.href = url; anchor.download = item.filename!; anchor.hidden = true;
      document.body.append(anchor); anchor.click(); anchor.remove();
      setMessage(`${item.filename} 다운로드를 브라우저에 전달했습니다. 다운로드 목록에서 저장 결과를 확인하세요.`);
      setTimeout(()=>{URL.revokeObjectURL(url); urls.current.delete(url);},60000);
    } catch (failure) {
      if (active.current && !request.signal.aborted) setError(failure instanceof TypeError ? "서버에 연결하지 못했습니다. 연결을 확인하고 다시 시도하세요." : failure instanceof Error ? failure.message : "다운로드하지 못했습니다. 연결을 확인하고 다시 시도하세요.");
      else if (active.current && document.hasFocus()) setError("다운로드가 중단되었습니다. 다시 시도하세요.");
    } finally {clearTimeout(timeout); if (controller.current === request) controller.current = null; if (active.current) setBusy("");}
  }
  const catalog = data.materials;
  const [page, setPage] = useState(1), [retry, setRetry] = useState(0);
  const [response, setResponse] = useState<{key: string; result?: MaterialCatalog; error?: string} | null>(null);
  const summary = useRef<HTMLParagraphElement>(null), focusPage = useRef(false);
  const term = query.trim(), filters = Boolean(term || format !== "all");
  const remote = Boolean(catalog && (catalog.total !== undefined || catalog.truncated) && (filters || page > 1));
  const key = JSON.stringify([context, term, format, page]);
  useEffect(() => {
    if (!remote) return;
    const request = new AbortController();
    const timer = setTimeout(async () => {
      try {
        const raw = await studentRequest(coursePath(data.course.course_key) + "/materials/search",
          {csrf:data.csrf, query:term, format, page:String(page)}, request.signal);
        const result = parseMaterialSearch(raw, data.course.course_key, data.student_key);
        if (!request.signal.aborted) {
          setResponse({key, result});
          if (result.page !== page) setPage(result.page!);
        }
      } catch (failure) {
        if (!request.signal.aborted) setResponse({key, error:failure instanceof Error ? failure.message : "자료를 검색하지 못했습니다."});
      }
    }, term && page === 1 ? 200 : 0);
    return () => {clearTimeout(timer); request.abort();};
  }, [remote, key, retry, catalog, data.course.course_key, data.csrf, data.student_key, term, format, page]);
  const current = remote && response?.key === key ? response : null;
  const waiting = remote && !current;
  const visible = remote ? current?.result : catalog;
  const rows = (visible?.items || []).filter(item => remote || ((format === "all" || item.format === format) &&
    [item.title, item.filename || ""].some(name => name.toLocaleLowerCase("ko-KR").includes(term.toLocaleLowerCase("ko-KR")))));
  const total = remote ? visible?.total : filters ? rows.length : catalog?.total ?? rows.length;
  const shownPage = visible?.page || 1, pageSize = visible?.page_size || rows.length || 1;
  const pageCount = Math.max(1, Math.ceil((total || 0) / pageSize));
  function changePage(next: number) {
    focusPage.current = true;
    setPage(next);
  }
  useEffect(() => {
    if (focusPage.current && !waiting && summary.current) {
      focusPage.current = false;
      summary.current.focus();
    }
  }, [shownPage, waiting, current?.error]);
  function clearFilters() {
    setPage(1); void setQuery(""); setFormat("all");
  }
  const availability = {open:"다운로드 가능", scheduled:"배포 시작 전", closed:"배포 종료"};
  return <section aria-labelledby="student-materials-heading">
    <div className={s.sectionHeading}><div><h2 id="student-materials-heading">받을 자료</h2><p className={s.muted}>본인에게 배정된 자료와 수업 공통 자료입니다. 수령 코드 없이 바로 받을 수 있습니다.</p></div>{catalog && <span className={s.badge}>전체 {catalog.total ?? catalog.items.length}개</span>}</div>
    {!catalog ? <div className={s.empty}><h3>자료 목록을 불러오지 못했습니다</h3><p>새로고침해 주세요. 계속되면 교수자에게 서버 업데이트 상태를 확인해 주세요.</p>{onRefresh && <button className={s.secondary} onClick={onRefresh}>자료 목록 새로고침</button>}</div> : <>
      {catalog.items.length > 0 && <div className={w.filters}><label>자료 검색<input type="search" maxLength={maxSearchLength} placeholder="자료명 또는 파일명" value={query} onChange={event=>{setPage(1); void setQuery(event.target.value);}} /></label><label>파일 형식<select value={format} onChange={event=>{setPage(1); setFormat(event.target.value);}}><option value="all">모든 파일</option><option value="pdf">PDF</option><option value="zip">ZIP</option></select></label></div>}
      {error && <div className={s.error} role="alert"><p>{error}</p>{onRefresh && <button className={s.secondary} onClick={onRefresh}>자료 목록 새로고침</button>}</div>}
      {message && <p className={s.notice} role="status">{message}</p>}
      <p className={w.meta} role="status" tabIndex={-1} ref={summary}>{waiting ? "전체 자료에서 검색 중…" : current?.error ? "" : total
        ? `${filters ? "검색 결과" : "전체"} ${total}개 중 ${(shownPage - 1) * pageSize + 1}–${(shownPage - 1) * pageSize + rows.length}번째` : filters ? "검색 결과 0개" : ""}</p>
      {current?.error && <div className={s.error} role="alert"><p>{current.error}</p><button className={s.secondary} onClick={()=>{setResponse(null); setRetry(value=>value+1);}}>자료 검색 다시 시도</button></div>}
      {filters && <button className={s.quiet} onClick={clearFilters}>검색 조건 지우기</button>}
      {!waiting && !current?.error && !rows.length && <div className={s.empty}><h3>{catalog.items.length ? "검색한 자료가 없습니다" : "아직 배정된 자료가 없습니다"}</h3><p>{catalog.items.length ? "자료명이나 파일 형식을 바꿔 보세요." : "교수자가 자료를 배포하면 이곳에 표시됩니다."}</p></div>}
      <div className={w.files}>{rows.map(item=><article className={w.file} key={item.id} aria-label={`${item.title} 자료`}>
        <div className={w.fileIcon} aria-hidden="true">{item.format.toUpperCase()}</div>
        <div className={w.fileBody}><div className={w.rowHeading}><h3>{item.title}</h3><span className={s.badge} data-tone={item.availability === "open" ? "success" : "info"}>{availability[item.availability]}</span></div>
          {item.filename && <p className={w.filename}>{item.filename}</p>}
          <p className={w.meta}>{item.kind === "exam" ? "수업 공통 자료" : "내 배포 자료"} · {item.format.toUpperCase()}{item.size_bytes !== null && ` · ${fileSize(item.size_bytes)}`} · {timeText(item.updated_at)} KST 갱신 · v{item.file_revision}</p>
          <p className={w.meta}>{item.availability === "scheduled" ? `배포 시작 ${timeText(item.opens_at)} KST` : `배포 종료 ${timeText(item.closes_at)} KST`}</p>
          {(item.file_revision > 1 || item.edition > 1) && !item.requested && item.availability === "open" && <p className={w.update}>수정된 자료입니다. 이전 파일 대신 최신 파일을 받아 주세요.</p>}
          {(item.instructions || item.change_note) && <details className={w.fileNote}><summary>배포 안내{item.change_note ? " · 변경 내용" : ""}</summary>{item.instructions && <p>{item.instructions}</p>}{item.change_note && <p><strong>변경 내용</strong><br />{item.change_note}</p>}</details>}
        </div><button className={item.availability === "open" ? s.primary : s.secondary} disabled={item.availability !== "open" || !!busy} aria-label={`${item.title} ${item.format.toUpperCase()} 다운로드`} onClick={()=>void download(item)}>{busy === item.id ? "다운로드 중…" : item.availability === "open" ? "다운로드" : item.availability === "scheduled" ? "배포 예정" : "배포 종료"}</button>
      </article>)}</div>
      {total !== undefined && pageCount > 1 && <nav aria-label="자료 목록 페이지" className={s.actions}>
        <button className={s.secondary} disabled={shownPage <= 1} onClick={()=>changePage(shownPage - 1)}>이전 자료</button>
        <span className={w.meta}>{shownPage} / {pageCount}페이지</span>
        <button className={s.secondary} disabled={shownPage >= pageCount} onClick={()=>changePage(shownPage + 1)}>다음 자료</button>
      </nav>}
      <p className={w.footnote}>공용 PC에 저장한 자료는 자동으로 지워지지 않습니다. 이용 후 파일을 본인 저장 장치로 옮기고 공용 PC의 사본을 정리하세요.</p>
    </>}
  </section>;
}
