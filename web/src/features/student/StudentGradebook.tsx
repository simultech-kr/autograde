import {timeText, type Gradebook} from "./model";
import s from "./student.module.css";

export function StudentGradebook({publication}: {publication?: Gradebook | null}) {
  return <section className={s.gradebook} aria-labelledby="instructor-gradebook-heading">
    <div className={s.sectionHeading}><div><p className={s.eyebrow}>COURSE GRADEBOOK</p><h2 id="instructor-gradebook-heading">교수자 공개 성적</h2></div>{publication && <span className={s.badge}>공개본 v{publication.version}</span>}</div>
    <p>시험·출석·실습 점수 중 교수자가 본인에게 공개한 항목만 표시합니다.</p>
    {!publication ? <div className={s.empty}><h3>아직 공개된 성적표가 없습니다</h3><p>교수자가 성적을 공개하면 여기에 표시됩니다.</p></div> : <>
      <div className={s.gradebookMeta}><h3>{publication.title}</h3><p className={s.muted}>공개 시각 {timeText(publication.published_at)} KST</p></div>
      <dl className={s.gradebookGrid}>{publication.items.map(item => <div key={item.key} data-gradebook-item={item.key}><dt>{item.label}</dt><dd data-empty={item.value === null}>{item.value === null ? "미입력" : String(item.value)}</dd></div>)}</dl>
      <p className={s.muted}>공개 시점의 성적표입니다. 재제출한 점수는 교수자가 다시 반영한 뒤에 바뀝니다. 미입력은 0점과 구분합니다. 배점과 반영 비율은 담당 교수자에게 확인하세요.</p>
    </>}
  </section>;
}
