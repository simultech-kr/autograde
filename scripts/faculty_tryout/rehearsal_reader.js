// Shares the faculty editor's six-member ZIP, code and scoring checks.
// Read only the selected file. Never run the imported code or write page state.
async function readLesson(file) {
  "use strict";
  if (!(file instanceof Blob) || !file.size || file.size > 25 * 1024 * 1024) {
    throw new Error("25 MiB 이하의 교수자용 Python 과제 ZIP을 선택하세요.");
  }
  let raw;
  try {
    raw = new Uint8Array(await file.arrayBuffer());
  } catch {
    throw new Error("과제 파일을 읽지 못했습니다. 파일이 있는지 확인한 후 다시 선택하세요.");
  }
  const draft = await readAssignmentArchive(raw);
  const lf = text => text.replace(/\r\n?/g, "\n");
  // Only text edited in a textarea is normalized. Keep test input and expected
  // output exact, including empty lines and a missing final line break.
  if (/[\r\n]/.test(draft.title) || draft.tests.some(t =>
      /[\r\n]/.test(t.title) || /\r/.test(t.input) || /\r/.test(t.output))) {
    throw new Error("제목은 한 줄로, 입력과 예상 출력의 줄바꿈은 LF로 저장해 주세요.");
  }
  for (const name of ["task", "starter", "solution", "negative"]) draft[name] = lf(draft[name]);
  checkProblem(draft);
  if ([draft.starter, draft.solution, draft.negative].some(code => utf8.encode(code).length > 32768)) {
    throw new Error("시작 코드, 정답, 예시 오답은 각각 UTF-8 기준 32 KiB까지 실행할 수 있습니다.");
  }
  draft.tests = draft.tests.map(t => ({
    title: t.title, input: t.input, output: t.output, weight: t.weight,
    public: t.public, practice: practice(t), hint: lf(t.hint ?? ""), evaluation: lf(t.evaluation ?? "")
  }));
  checkTests(draft);
  const { title, task: description, starter, solution, negative, tests } = draft;
  return { title, description, starter, solution, negative, tests };
}
