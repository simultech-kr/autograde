export function watchMaintenance({host, audience, publish}) {
  // Shared by the hash-authorized Python pages and the Next client. This is an
  // advisory clock. Only the submission service can confirm a receipt or deadline.
  const instructor = (host?.dataset.maintenance ?? audience) === "instructor";
  const clock = /^(?:[01]\d|2[0-3]):[0-5]\d$/;
  const day = 86400, kst = 9 * 3600;
  const fields = instructor && host ? Array.from(document.querySelectorAll(
    'input[type="datetime-local"][name="due_at"]'
  )) : [];
  const hints = new Map();
  let schedule = null, sampled = 0, started = 0, unavailable = false, interrupted = false;
  let disposed = false, request, tick, refresh, lastCheck = 0;

  function setCopy(heading, message, urgent) {
    if (publish) {
      publish(heading ? {heading, message, urgent} : null);
      return;
    }
    if (!heading) {
      host.hidden = true;
      host.replaceChildren();
      return;
    }
    const state = urgent ? "attention" : "routine";
    if (host.dataset.level === state && host.firstElementChild?.textContent === heading
        && host.lastElementChild?.textContent === message) return;
    const title = document.createElement("strong"), text = document.createElement("span");
    title.textContent = heading;
    text.textContent = message;
    host.dataset.level = state;
    host.replaceChildren(title, text);
    host.hidden = false;
  }

  function showConflicts() {
    for (const field of fields) {
      const form = field.closest("[data-draft-schedule]") || field.form;
      const none = form?.querySelector('[name="no_deadline"]');
      // datetime-local stores the displayed KST digits as if they were UTC.
      const wall = field.valueAsNumber / 1000;
      const distance = Math.abs((wall + day / 2 - schedule?.seconds) % day - day / 2);
      const clash = schedule && !none?.checked && !field.disabled && distance <= 1800;
      let hint = hints.get(field);
      if (!clash) {
        if (hint) {
          const ids = (field.getAttribute("aria-describedby") || "").split(/\s+/)
            .filter(id => id && id !== hint.id);
          if (ids.length) field.setAttribute("aria-describedby", ids.join(" "));
          else field.removeAttribute("aria-describedby");
          hint.remove();
          hints.delete(field);
        }
        continue;
      }
      if (!hint) {
        hint = document.createElement("span");
        hint.className = "ag-deadline-advice";
        hint.id = "ag-planned-check-" + fields.indexOf(field);
        hint.setAttribute("role", "status");
        field.after(hint);
        field.setAttribute("aria-describedby", [field.getAttribute("aria-describedby"), hint.id]
          .filter(Boolean).join(" "));
        hints.set(field, hint);
      }
      const advice = "매일 " + schedule.label + " 점검과 가깝습니다. 학생들이 제출할 수 있도록 점검 시각과 30분 넘게 간격을 두세요.";
      if (hint.textContent !== advice) hint.textContent = advice;
    }
  }

  function paint() {
    clearTimeout(tick);
    if (!schedule || disposed || document.hidden) return;
    const elapsed = Math.max(0, (performance.now() - started) / 1000);
    const now = sampled + elapsed;
    const wall = (now + kst) % day;
    const until = (schedule.seconds - wall + day) % day;
    const since = (wall - schedule.seconds + day) % day;
    const soon = until > 0 && until <= 3600;
    // Keep a warning through failed probes even when the planned time has passed.
    if (since < 900 && unavailable) interrupted = true;
    const recent = since < 900 || interrupted;
    const previousDay = schedule.seconds > wall;
    const date = recent ? (previousDay ? "어제 " : "오늘 ") : (previousDay ? "오늘 " : "내일 ");
    const time = date + schedule.label + " (한국 시간)";
    if (recent || soon) {
      const title = (recent ? "예정된 점검 시각이 지났습니다 · " : "정기 점검 예정 · ") + time;
      const message = instructor
        ? "점검 중에는 저장과 제출이 중단됩니다. 변경 사항을 저장하고 학생 접수와 채점 대기를 확인하세요."
        : "점검 중에는 제출할 수 없습니다. " + (recent ? "" : "먼저 작업을 저장하세요. ")
          + "응답이 끊겼다면 다시 제출하기 전에 접수 내역을 확인하세요.";
      setCopy(title, (unavailable ? "연결을 확인하고 있습니다. " : "") + message, true);
    } else if (fields.length || host?.dataset.showPlan !== undefined) {
      setCopy("다음 정기 점검 · " + time, "점검 중에는 저장과 제출이 중단됩니다.", false);
    } else setCopy("", "", false);
    // Sleep straight to the next boundary, not one busy timer per second.
    const seconds = recent && since < 900 ? 900 - since
      : soon ? until : until - 3600;
    tick = setTimeout(paint, Math.max(100, Math.min(300, day - wall, seconds) * 1000 + 30));
  }

  function update(daily, now) {
    if (!Number.isSafeInteger(now) || now <= 0 || now > 253402300799 ||
        !(daily === null || (typeof daily === "string" && clock.test(daily)))) return false;
    unavailable = interrupted = false;
    if (daily === null) {
      schedule = null;
      clearTimeout(tick);
      showConflicts();
      setCopy("", "", false);
      return true;
    }
    const [hh, mm] = daily.split(":").map(Number);
    const hour = (hh + 9) % 24;
    schedule = { label: String(hour).padStart(2, "0") + daily.slice(2), seconds: hour * 3600 + mm * 60 };
    sampled = now;
    started = performance.now();
    showConflicts();
    paint();
    return true;
  }

  function later() {
    clearTimeout(refresh);
    if (!disposed && !document.hidden) {
      const wait = unavailable && schedule ? 60 : 600;
      refresh = setTimeout(probe, (wait + Math.random() * 15) * 1000);
    }
  }

  async function probe() {
    if (disposed || request || document.hidden) return;
    const controller = new AbortController();
    request = controller;
    lastCheck = performance.now();
    const timer = setTimeout(() => controller.abort(), 7000);
    try {
      const response = await fetch("/student/api/v1/maintenance", {
        cache: "no-store", credentials: "omit", mode: "same-origin", redirect: "error",
        referrerPolicy: "no-referrer", signal: controller.signal,
      });
      if (!response.ok || !/^application\/json\b/i.test(response.headers.get("content-type") || "")) throw Error();
      const data = await response.json();
      if (disposed || controller !== request) return;
      if (!update(data?.daily_utc, data?.server_now)) throw Error();
    } catch {
      if (!disposed && request === controller) {
        unavailable = true;
        paint();
      }
    } finally {
      clearTimeout(timer);
      if (request === controller) { request = null; later(); }
    }
  }

  function pause() {
    clearTimeout(tick);
    clearTimeout(refresh);
    request?.abort();
    request = null;
  }
  function resume(event) {
    if (document.hidden) return pause();
    paint();
    if (!request && (!lastCheck || event.persisted || performance.now() - lastCheck > 30000)) void probe();
    else later();
  }
  const initial = host && update(host.dataset.dailyUtc, Number(host.dataset.serverNow));
  if (initial) { lastCheck = performance.now(); later(); }
  else void probe();
  if (fields.length) {
    document.addEventListener("input", showConflicts);
    document.addEventListener("change", showConflicts);
  }
  document.addEventListener("visibilitychange", resume);
  window.addEventListener("pagehide", pause);
  window.addEventListener("pageshow", resume);
  window.addEventListener("online", resume);
  return () => {
    disposed = true;
    pause();
    document.removeEventListener("input", showConflicts);
    document.removeEventListener("change", showConflicts);
    document.removeEventListener("visibilitychange", resume);
    window.removeEventListener("pagehide", pause);
    window.removeEventListener("pageshow", resume);
    window.removeEventListener("online", resume);
    schedule = null;
    showConflicts();
  };
}
