(() => {
  "use strict";
  const form = document.querySelector("#notes");
  const save = document.querySelector("#save");
  const reset = document.querySelector("#reset");
  const summary = document.querySelector("#summary");
  const notice = document.querySelector("#notice");
  const start = notice.textContent;
  const fields = [...form.querySelectorAll("fieldset")];

  function progress() {
    const count = fields.filter(row => row.querySelector(":checked")).length;
    summary.textContent = count + " / " + fields.length;
    save.disabled = count === 0;
    reset.disabled = count === 0;
    if (!count) notice.textContent = start;
    else if (count < fields.length) {
      notice.textContent = "지금 저장하면 선택하지 않은 " + (fields.length - count) + "개 항목은 ‘미시도’로 표시됩니다.";
    } else notice.textContent = "네 항목을 기록했습니다. 평가판, 관찰 항목, 결과만 저장합니다.";
  }
  function clear() {
    for (const button of form.querySelectorAll("input[type=radio]")) button.checked = false;
    progress();
  }
  form.addEventListener("change", progress);
  window.addEventListener("pageshow", clear);
  window.addEventListener("pagehide", clear);
  reset.addEventListener("click", () => {
    clear();
    form.querySelector("input").focus();
  });
  save.addEventListener("click", () => {
    progress();
    if (save.disabled) return;
    const version = document.querySelector("#version").textContent;
    const rows = [["평가판", "관찰 항목", "결과"]];
    for (const field of fields) {
      rows.push([version,field.querySelector("strong").textContent,
                 field.querySelector(":checked + span")?.textContent ?? "미시도"]);
    }
    const csv = rows.map(row => row.map(value => '"' + value.replaceAll('"','""') + '"').join(",")).join("\r\n");
    const url = URL.createObjectURL(new Blob(["\ufeff",csv,"\r\n"], {type:"text/csv;charset=utf-8"}));
    const link = document.createElement("a");
    link.href = url;
    link.download = "Autograde-" + version + "-faculty-observation.csv";
    document.body.append(link);
    link.click();
    link.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 30000);
    notice.textContent = "브라우저의 다운로드 목록에서 기록 파일을 확인하세요.";
  });
  clear();
})();
