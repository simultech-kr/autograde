(function setupClassroom() {
  const $ = id => document.getElementById(id);
  const text = (id, value) => { $(id).textContent = value; };
  function el(tag, value = "", cls = "") {
    const item = document.createElement(tag);
    if (value !== "") item.textContent = value;
    if (cls) item.className = cls;
    return item;
  }
  function button(label, action, id, cls) {
    const item = el("button", label, cls);
    if (id) item.id = id;
    item.onclick = action;
    return item;
  }
  const pressed = (id, on) => $(id).setAttribute("aria-pressed", String(on));
  const show = (id, on) => { $(id).hidden = !on; };
  const announce = message => text("announce", message);
  const focus = id => {
    const node = $(id);
    node.focus({preventScroll:true});
    node.scrollIntoView({block:"nearest"});
  };
  function warn(message) {
    text("alert-text", message);
    $("alert").showModal();
  }
  let room, job, role, tab, current, drafts, pending, waiting, target;
  const selected = () => drafts[current - 1];
  const topic = n => n + "번 · " + bike.tests[n - 1].title;
  const persons = () => room.ids.map(id => room.student(id));
  const followed = () => persons().filter(s => s.note);
  function guide(step, instruction, detail, label, action) {
    text("step", "0" + step);
    text("instruction", instruction);
    text("detail", detail);
    show("next", Boolean(action));
    text("next", label || "");
    $("next").onclick = action || null;
  }
  function teacherGuide() {
    const seats = followed();
    if (tab === "follow" && !seats.length) {
      guide(1, "먼저 학생에게 힌트를 보내세요",
        "오답 지도에서 평가 항목을 고르고 대상과 내용을 확인한 뒤 공개하세요.",
        "오답 지도 열기", () => switchRole("teacher","teach"));
      return;
    }
    if (tab === "teach") {
      const first = !seats.length && current === 3 && persons().every(s => s.latest.number === 1);
      const count = selected().ids.size;
      const available = room.eligible(current).length;
      if (first && !count) {
        guide(1, "학생 A와 B를 선택하고 힌트를 미리 보세요",
          "세 학생 모두 31분 요금을 0원으로 계산했습니다. 두 명에게만 힌트를 보내고 학생 C 화면과 비교해 보세요.",
          "학생 선택하기", () => focus("seat-A"));
      } else if (count) {
        guide(1, count + "명에게 보낼 힌트를 확인하세요",
          "미리보기에서 각 학생의 제출 차수와 내용을 확인한 뒤 공개할 수 있습니다.");
      } else if (available) {
        guide(1, "힌트를 받을 학생을 선택하세요",
          topic(current) + " 항목에서 막힌 학생에게 다음에 시도할 방법을 알려 주세요.");
      } else {
        guide(1, "이 항목에서 새로 지도할 답안이 없습니다",
          "다른 평가 항목을 선택하거나 공개한 피드백의 확인 여부를 살펴보세요.");
      }
      return;
    }
    const next = seats.find(s => s.id === target && s.note.number === s.latest.number)
      || seats.find(s => s.note.number === s.latest.number);
    const retry = seats.find(s => s.latest.number > s.note.number);
    if (waiting && !next) {
      guide(3, "피드백을 받은 학생이 모두 다시 제출했습니다",
        "필터를 해제하면 최신 답안과 피드백을 보낸 답안의 차이를 확인할 수 있습니다.",
        "전체 보기", () => { waiting = false; follow(); });
    } else if (!waiting && retry) {
      guide(3, "수정한 코드와 점수 변화를 비교하세요",
        "학생 " + retry.id + "의 피드백 전후 코드를 확인하세요. 다시 제출하지 않은 학생도 따로 볼 수 있습니다.",
        "학생 " + retry.id + " 코드 비교", () => compare(retry.id));
    } else {
      guide(2, "학생 " + next.id + (next.note.acknowledged ? "가 확인한 힌트로 답안을 수정해 보세요" : " 화면에서 힌트를 확인해 보세요"),
        "힌트를 읽고 코드를 수정한 뒤 다시 제출하면 테스트별 변화가 여기에 표시됩니다.",
        "학생 " + next.id + "로 전환", () => switchRole(next.id));
    }
  }

  // Each test has its own unsent message and target set. Never silently move
  // a selection to a different version, even if it failed the same test.
  function deselect(id) {
    for (const item of drafts) item.ids.delete(id);
  }
  function selection() {
    const {ids, message} = selected();
    const count = ids.size, size = Array.from(message.trim()).length;
    text("selection", count + "명 선택");
    text("chars", size.toLocaleString("ko-KR") + " / 1,000자");
    const tooLong = size > 1000;
    $("chars").classList.toggle("error", tooLong);
    $("message").setAttribute("aria-invalid", String(tooLong));
    $("preview").disabled = !count || !size || tooLong;
    text("preview", count ? count + "명에게 보낼 피드백 미리보기" : "미리보기");
    $("suggest").disabled = message === bike.tests[current-1].hint;
    teacherGuide();
  }
  function teach() {
    const students = persons(), test = bike.tests[current - 1];
    const allowed = room.eligible(current);
    $("tests").replaceChildren();
    bike.tests.forEach((example, i) => {
      const n = i + 1;
      const count = students.filter(s => !s.latest.results[i].match).length;
      const choose = button("", () => {
        current = n;
        teach();
        focus("test-" + n);
      }, "test-" + n, "test");
      choose.append(el("span", n, "num"), el("span", example.title),
        el("span", count ? count + "명 실패" : "전원 통과", "status " + (count ? "bad" : "ok")));
      $("tests").append(choose);
      pressed(choose.id, current === n);
    });
    text("case-title", topic(current));
    text("evaluation", test.evaluation);
    $("examples").replaceChildren();
    if (test.public) {
      $("examples").append(el("span","입력 " + test.input.trim() + "분"),
        el("span","기대값 " + test.output.trim() + "원","ok"));
      const failed = students.filter(s => !s.latest.results[current - 1].match);
      const values = failed.map(s => s.latest.results[current - 1].stdout);
      if (failed.length && new Set(values).size === 1 && /^\d{1,6}\n$/.test(values[0])
          && failed.every(s => !s.latest.results[current - 1].error)) {
        $("examples").append(el("span","오답 " + values[0].trim() + "원","bad"));
      }
    } else {
      text("examples","비공개 테스트 · 입력과 출력은 학생 화면에 표시하지 않습니다.");
    }
    $("seats").replaceChildren();
    for (const {id,latest} of students) {
      const box = el("label","","seat"), input = el("input");
      input.type = "checkbox";
      input.id = "seat-" + id;
      input.disabled = !allowed.includes(id);
      input.checked = selected().ids.has(id);
      input.onchange = () => {
        if (input.checked) selected().ids.add(id);
        else selected().ids.delete(id);
        selection();
      };
      const status = latest.results[current - 1].match ? "통과" : latest.note ? "이미 지도함" : latest.points + "점";
      box.append(input, "학생 " + id, el("small", latest.number + "차 · " + status));
      $("seats").append(box);
    }
    text("availability", allowed.length
      ? "선택한 항목에서 실패한 최신 답안에 한 번씩만 보낼 수 있습니다."
      : "이 항목을 통과했거나 최신 답안에 이미 피드백을 받았습니다.");
    $("message").value = selected().message;
    selection();
  }
  $("message").oninput = () => {
    selected().message = $("message").value;
    selection();
  };
  $("suggest").onclick = () => {
    if (selected().message.trim()) $("suggest-dialog").showModal();
    else suggest();
  };
  function suggest() {
    selected().message = $("message").value = bike.tests[current-1].hint;
    selection();
    focus("message");
  }
  $("confirm-suggestion").onclick = () => {
    $("suggest-dialog").close();
    suggest();
  };
  function cancelPreview() {
    pending = null;
    for (const key of ["preview-seats","preview-test","preview-message","publish"]) text(key, "");
  }
  $("preview").onclick = () => {
    try {
      const draft = selected();
      pending = room.preview(current, Array.from(draft.ids), draft.message);
    } catch (error) { warn(error.message); return; }
    text("preview-test", topic(pending.test));
    $("preview-seats").replaceChildren(...pending.ids.map(id =>
      el("span", "학생 " + id + " · " + pending.numbers[id] + "차", "label")));
    text("preview-message", pending.message);
    text("publish", pending.ids.length + "명에게 공개");
    $("confirm-note").showModal();
  };
  $("correct").onclick = () => $("confirm-note").close();
  $("confirm-note").onclose = () => { if (!$("confirm-note").open) cancelPreview(); };
  $("publish").onclick = () => {
    if (!$("confirm-note").open || !pending) return;
    const check = pending;
    $("confirm-note").close();
    cancelPreview();
    try {
      room.publish(check);
    } catch (error) { warn(error.message); return; }
    for (const id of check.ids) deselect(id);
    target = check.ids[0];
    selected().message = bike.tests[current - 1].hint;
    waiting = false;
    switchRole("teacher", "follow");
    announce("학생 " + check.ids.join(", ") + "에게 피드백을 공개했습니다.");
  };

  function deltaLabel(change) {
    if (change === null) return "재제출 대기";
    if (!change) return "점수 유지";
    return Math.abs(change) + "점 " + (change > 0 ? "상승" : "하락");
  }
  function testsChanged(f) {
    const parts = [];
    if (f.improved.length) parts.push(f.improved.join("·") + "번 새로 통과");
    if (f.regressed.length) parts.push(f.regressed.join("·") + "번 다시 실패");
    if (f.repeated.length) parts.push(f.repeated.join("·") + "번 계속 실패");
    return parts.join(" / ");
  }
  const grade = version => version.number + "차 " + version.points + "점";
  function compare(id) {
    const f = room.followup(id);
    if (!f?.retried) return;
    text("compare-title", "학생 " + id + " · 코드 비교");
    text("change", grade(f.baseline) + " → " + grade(f.latest) + " · " + deltaLabel(f.delta));
    $("change-tests").replaceChildren(el("strong",testsChanged(f)),el("p",topic(f.note.test),"muted"),
      el("p",f.note.message,"quote"));
    const lines = el("div");
    for (const line of f.diff.lines) {
      const marker = line.kind === "add" ? "+" : line.kind === "remove" ? "−" : " ";
      const row = el("pre", "", line.kind);
      row.append(el("span", [line.oldLine,line.newLine].map(n => String(n ?? "").padStart(3)).join(" ") + " " + marker + " "), line.text);
      lines.append(row);
    }
    $("diff").replaceChildren(lines);
    if (f.diff.truncated) $("diff").prepend(el("p","변경 위치 주변 최대 160줄씩만 비교합니다.","muted"));
    if (f.baseline.code === f.latest.code) $("diff").prepend(el("p","같은 코드를 다시 제출했습니다.","muted"));
    $("comparison").showModal();
    $("diff").scrollTop = 0;
    const first = lines.querySelector(".add,.remove");
    $("diff").scrollLeft = 0;
    if (first) $("diff").scrollTop = Math.max(0, first.getBoundingClientRect().top - $("diff").getBoundingClientRect().top - 80);
  }
  function follow() {
    const list = followed().map(s => room.followup(s.id));
    const stats = [["피드백 받은 학생",list.length],["확인 완료",list.filter(f => f.note.acknowledged).length],
      ["재제출 완료",list.filter(f => f.retried).length]];
    $("stats").replaceChildren(...stats.map(([label,count]) => {
      const cell = el("div");
      cell.append(el("small",label), el("strong",count + "명"));
      return cell;
    }));
    pressed("waiting", waiting);
    $("waiting").disabled = !list.length;
    const rows = $("follow-rows");
    rows.replaceChildren();
    for (const f of list) {
      if (waiting && f.retried) continue;
      const item = el("div","","follow-row"), who = el("div"), score = el("div"), change = el("div");
      item.id = "row-" + f.id;
      who.append(el("h3","학생 " + f.id), f.note.acknowledged
        ? el("span","확인 완료","status ok") : el("span","미확인","status bad"));
      score.append(el("strong",grade(f.baseline) + (f.retried ? " → " + grade(f.latest) : ""),"score"),
        el("small", f.previousBest && f.retried ? "이전 최고점 " + grade(f.previousBest) : topic(f.note.test)));
      change.append(el("strong",deltaLabel(f.delta), f.delta > 0 ? "ok" : f.delta < 0 ? "error" : ""),
        el("small",f.retried ? testsChanged(f) : "아직 새 답안이 없습니다."));
      const action = f.retried
        ? button("코드 비교", () => compare(f.id), "compare-" + f.id)
        : button("학생 " + f.id + " 보기", () => switchRole(f.id));
      if (f.retried) action.setAttribute("aria-label","학생 " + f.id + " 코드 비교");
      item.append(who,score,change,action);
      rows.append(item);
    }
    if (!rows.childElementCount) rows.append(el("p",list.length ? "모두 재제출했습니다. 필터를 해제하면 변화를 볼 수 있습니다."
      : "아직 공개한 피드백이 없습니다. 오답 지도에서 평가 항목과 학생을 선택하세요.","empty"));
    teacherGuide();
  }
  $("waiting").onclick = () => { waiting = !waiting; follow(); };
  $("tab-teach").onclick = $("back").onclick = () => switchRole("teacher","teach");
  $("tab-follow").onclick = () => switchRole("teacher","follow");

  function studentGuide() {
    const {latest,note} = room.student(role);
    show("back-to-follow", Boolean(note && note.number < latest.number));
    if (note && note.number < latest.number) {
      guide(3, grade(latest) + " · " + latest.passed + "개 테스트 통과",
        "교수자 화면에서 힌트를 받았을 때와 지금의 코드와 점수를 비교해 보세요.",
        "피드백 이후 변화 보기", () => { waiting = false; switchRole("teacher","follow"); });
    } else if (note) {
      guide(2, note.acknowledged ? "두 입력으로 코드를 확인하고 다시 제출하세요" : "교수자가 보낸 힌트를 확인하세요",
        "‘예제로 실행’에서 40분과 41분의 요금을 비교하세요. 코드를 직접 고치거나 한 줄 수정을 적용할 수 있습니다.");
    } else {
      guide(2, "아직 받은 피드백이 없습니다",
        "내 코드와 테스트 결과를 확인하고 직접 수정해 보세요. 모의 재제출은 이 탭에만 기록됩니다.");
    }
  }
  $("back-to-follow").onclick = () => { waiting = false; switchRole("teacher","follow"); };
  function studentNote() {
    const {note} = room.student(role);
    const panel = $("student-note");
    panel.replaceChildren();
    show("student-note",Boolean(note));
    if (!note) return;
    panel.append(el("h2",note.number + "차 답안에 받은 피드백"), el("p",topic(note.test),"muted"),
      el("p",note.message,"quote"));
    if (note.acknowledged) panel.append(el("span","확인 완료","status ok"));
    else panel.append(button("확인했어요", () => {
      room.acknowledge(role,note.number);
      studentNote();
      studentGuide();
      announce("피드백을 확인했습니다. 제출 기록과 점수는 그대로입니다.");
      focus("code");
    }, "ack"));
  }
  // Keep private test streams and exceptions out of the result and history.
  // For the public examples make whitespace differences diagnosable.
  function output(value) {
    if (!value) return "(출력 없음)";
    const cut = value.slice(0,180).replace(/\r\n/g, "\n").replaceAll("\n", "↵").replaceAll(" ", "·").replaceAll("\t", "⇥");
    return cut + (value.length > 180 ? "…" : "");
  }
  function results() {
    const {latest,previousBest} = room.student(role);
    text("outcome-title", "최근 제출 · " + latest.number + "차");
    text("latest", latest.points + "점");
    text("best", previousBest ? previousBest.points + "점" : "—");
    text("passed", latest.passed + " / " + bike.tests.length);
    const failures = latest.results.findIndex(r => !r.match);
    $("outcomes").replaceChildren(...latest.results.map((r, i) => {
      const test = bike.tests[i], item = el("details"), summary = el("summary",topic(i + 1));
      summary.append(el("span", r.match ? "통과" : r.error ? "실행 오류" : "실패", r.match ? "status ok" : "status bad"));
      item.append(summary,el("p",test.evaluation + " (" + test.weight + "점)"));
      if (test.public) {
        item.append(el("p", "입력 " + test.input.trim() + "분　기대 출력 " + output(test.output)
          + (r.error ? "" : "　내 출력 " + output(r.stdout)), "accent"));
        if (r.error) item.append(el("p",(r.line ? r.line + "행 · " : "") + r.error,"error"));
        else if (!r.match) item.append(el("small","↵ 줄바꿈　· 공백　⇥ 탭"));
      } else {
        item.append(el("p","비공개 테스트 · 입력값과 실행 내용은 숨겨집니다.","muted"));
      }
      item.open = i === failures;
      return item;
    }));
  }
  $("history").onclick = () => {
    const list = room.student(role).attempts.reverse();
    $("versions").replaceChildren(...list.map((attempt,i) => {
      const row = el("details");
      row.append(el("summary", grade(attempt) + " · " + attempt.passed + "개 통과" + (i ? "" : " · 최신")));
      if (attempt.note) row.append(el("p",topic(attempt.note.test) + (attempt.note.acknowledged ? " · 확인 완료" : " · 미확인")),
        el("p",attempt.note.message,"quote"));
      row.append(el("pre",attempt.code));
      row.open = !i;
      return row;
    }));
    $("attempts").showModal();
  };

  // Practice only reads the active draft. Closing the modal cancels both
  // interpreters and invalidates late completions, even after a role change.
  const trials = workshopTrials();
  let pair = 0, trialRun;
  function trialControls() {
    const running = Boolean(trialRun);
    for (const b of $("pairs").children) b.disabled = running;
    $("run-trial").disabled = running;
    show("trial-stop",running);
  }
  function closeTrial() {
    trialRun?.abort();
    trialRun = null;
    text("trial-tally","");
    $("trial-result").replaceChildren();
    trialControls();
  }
  function selectPair(index) {
    closeTrial();
    pair = index;
    trials.forEach((_,i) => pressed("pair-" + i,i === pair));
    text("trial-prompt",trials[pair].prompt);
  }
  trials.forEach(({tests},i) => {
    const title = tests.map(t => t.input.trim()).join("·") + "분";
    $("pairs").append(button(title,() => selectPair(i),"pair-" + i));
  });
  $("trial").onclick = () => {
    if (job) return;
    selectPair(0);
    $("practice").showModal();
  };
  $("practice").onclose = () => { if (!$("practice").open) closeTrial(); };
  $("trial-stop").onclick = () => trialRun?.abort();
  $("run-trial").onclick = async () => {
    if (job || trialRun || !$("practice").open) return;
    const {tests,explanation} = trials[pair];
    const run = trialRun = new AbortController();
    trialControls();
    const panel = $("trial-result");
    panel.replaceChildren();
    text("trial-tally","Python으로 두 예제를 실행하는 중입니다.");
    try {
      const rows = await simulate(room.student(role).draft, tests, run.signal);
      if (trialRun !== run || !$("practice").open) return;
      const grade = rehearsalScore(tests,rows);
      grade.results.forEach((r,i) => {
        const line = el("div","","trial-line"), test = tests[i];
        const out = r.error ? (r.line ? r.line + "행 · " : "") + r.error : output(r.stdout);
        line.append(el("strong",test.input.trim() + "분"),
          el("span","기대 " + output(test.output)),
          el("span",r.error ? out : "내 출력 " + out),
          el("span",r.match ? "일치" : r.error ? "오류" : "다름",r.match ? "status ok" : "status bad"));
        panel.append(line);
      });
      panel.append(el("small","↵ 줄바꿈　· 공백　⇥ 탭"),el("p",explanation,"quote"));
      text("trial-tally",grade.passed + " / 2 일치");
    } catch {
      if (trialRun === run) text("trial-tally",run.signal.aborted ? "예제 실행을 중지했습니다."
        : "예제를 실행하지 못했습니다. 반복문의 종료 조건과 출력량을 확인하세요.");
    } finally {
      if (trialRun === run) {
        trialRun = null;
        trialControls();
      }
    }
  };

  function controls() {
    const {draft,latest} = room.student(role);
    const busy = Boolean(job), limit = latest.number >= 30;
    for (const item of $("roles").children) item.disabled = busy;
    $("reset").disabled = busy;
    for (const id of ["history","problem","next","back-to-follow"]) $(id).disabled = busy;
    $("trial").disabled = busy || !draft.trim();
    show("trial",!busy);
    $("code").readOnly = busy;
    show("fix",draft === bike.initial);
    $("fix").disabled = busy;
    $("discard").disabled = busy || draft === latest.code;
    $("submit").disabled = busy || !draft.trim() || limit;
    text("submit",busy ? "채점 중…" : "모의 재제출");
    show("stop",busy);
    text("draft-status",limit ? "모의 제출 30회를 사용했습니다. 처음부터 다시 시작할 수 있습니다."
      : draft === latest.code ? latest.number + "차에 제출한 코드입니다." : "수정 중 · 아직 제출하지 않은 코드입니다.");
  }
  function edit(code) {
    try {
      room.edit(role, code);
      text("execution", "");
    } catch (error) {
      code = room.student(role).draft;
      warn(error.message);
    }
    if ($("code").value !== code) $("code").value = code;
    controls();
  }
  $("code").oninput = () => edit($("code").value);
  $("fix").onclick = () => {
    if (room.student(role).draft !== bike.initial) return;
    edit(bike.revision);
    text("execution","3행을 수정했습니다. 10분을 채우지 못한 시간도 한 구간으로 계산합니다.");
    focus("submit");
  };
  $("discard").onclick = () => $("discard-dialog").showModal();
  $("confirm-discard").onclick = () => {
    $("discard-dialog").close();
    edit(room.student(role).latest.code);
    focus("code");
  };
  $("problem").onclick = () => $("problem-text").showModal();
  $("stop").onclick = () => job?.abort();
  $("submit").onclick = async () => {
    if (job || $("submit").disabled) return;
    const id = role, code = room.student(id).draft;
    const run = job = new AbortController();
    controls();
    text("execution","Python 실행 준비 중…");
    let attempt;
    try {
      const rows = await simulate(code,bike.tests,run.signal,(n,total) => {
        if (job === run) text("execution","테스트 " + n + " / " + total + " 완료");
      });
      if (job !== run || run.signal.aborted) return;
      attempt = room.submit(id, code, rehearsalScore(bike.tests,rows));
      deselect(id);
    } catch {
      if (job !== run) return;
      text("execution", (run.signal.aborted ? "실행을 중지했습니다." :
        "채점을 마치지 못했습니다. 반복문의 종료 조건과 출력량을 확인하고 다시 시도하세요.") +
        " 코드는 남아 있으며 제출 이력과 점수는 그대로입니다.");
    } finally {
      if (job === run) {
        job = null;
        controls();
      }
    }
    if (!attempt) return;
    results();
    studentGuide();
    text("execution", grade(attempt) + " · " + attempt.passed + "개 통과. 최근 제출에서 항목별 결과를 확인하세요.");
    focus("outcome-title");
  };
  function clearViews() {
    closeTrial();
    for (const id of ["versions","diff","change","compare-title","change-tests","student-note","outcomes",
        "latest","best","passed","execution","draft-status","tests","seats","follow-rows","stats","examples",
        "announce","alert-text","detail","instruction"]) text(id, "");
    $("code").value = $("message").value = "";
    cancelPreview();
  }
  function switchRole(key, section) {
    if (job) return;
    const teacher = key === "teacher";
    role = key;
    if (section) tab = section;
    clearViews();
    for (const id of ["teacher",...room.ids]) pressed("role-" + id,id === key);
    text("identity","Python 3.12　/　모의 수업　/　" + (teacher ? "교수자" : "학생 " + key));
    show("teacher",teacher);
    show("learner",!teacher);
    for (const id of ["teach","follow"]) {
      show(id, teacher && tab === id);
      pressed("tab-" + id,tab === id);
    }
    text("total",teacher ? followed().length : "");
    if (teacher) {
      if (tab === "teach") teach();
      else follow();
    } else {
      $("code").value = room.student(key).draft;
      studentNote();
      studentGuide();
      results();
      controls();
    }
    focus("heading");
  }
  for (const key of ["teacher","A","B","C"]) $("role-" + key).onclick = () => switchRole(key);
  document.querySelectorAll("[data-close]").forEach(b => { b.onclick = () => b.closest("dialog").close(); });
  $("reset").onclick = () => $("reset-dialog").showModal();

  function leave() {
    job?.abort();
    job = room = drafts = target = role = null;
    for (const dlg of document.querySelectorAll("dialog[open]")) dlg.close();
    clearViews();
    $("next").onclick = null;
    $("reset").disabled = true;
    for (const id of ["roles","workspace","teach","follow","learner","teacher","restart"]) show(id,false);
    show("loading",true);
  }
  async function start() {
    leave();
    const run = job = new AbortController();
    $("progress").value = 0;
    text("progress-message","실행 환경을 준비하는 중입니다.");
    text("loading-title","Python으로 첫 답안을 채점하고 있습니다");
    try {
      const rows = await simulate(bike.initial,bike.tests,run.signal,(n,total) => {
        if (job !== run) return;
        $("progress").value = n;
        text("progress-message","테스트 " + n + " / " + total + " 완료");
      });
      if (job !== run) return;
      const score = rehearsalScore(bike.tests,rows);
      if (score.points !== 60 || score.passed !== 3 ||
          score.results.map(r => Number(r.match)).join("") !== "11001") {
        throw new Error("첫 답안의 기준 점수와 다릅니다.");
      }
      room = createFeedbackWorkshop(bike,bike.initial,score);
    } catch {
      if (job !== run) return;
      job = null;
      text("loading-title","첫 답안을 채점할 수 없습니다");
      text("progress-message","Chrome에서 파일을 직접 열었는지 확인하세요. 사용하지 않는 탭을 닫은 뒤 다시 시도하세요.");
      show("restart",true);
      return;
    }
    job = null;
    current = 3;
    drafts = bike.tests.map(t => ({message:t.hint, ids:new Set()}));
    waiting = false;
    for (const item of $("roles").children) item.disabled = false;
    $("reset").disabled = $("next").disabled = false;
    show("loading",false);
    show("workspace",true);
    show("roles",true);
    switchRole("teacher","teach");
    announce("첫 답안 60점. 세 학생의 지도를 시작할 수 있습니다.");
  }
  $("confirm-reset").onclick = $("restart").onclick = start;
  window.addEventListener("pagehide",leave);
  window.addEventListener("pageshow",event => { if (event.persisted) start(); });
  start();
})();
